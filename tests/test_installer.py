"""Installer input, script generation and non-destructive uninstall contract."""

import os
import shutil
import subprocess
import zipfile
from pathlib import Path

import pytest

from scripts import installer, release


@pytest.fixture(scope="module")
def environment_helper(tmp_path_factory):
    """Exercise the launcher's ownership rules without installing Python or touching a profile."""
    if os.name != "nt":
        pytest.skip("Windows environment ownership requires .NET Framework")
    work = tmp_path_factory.mktemp("venv-test")
    harness = work / "EnvTest.cs"
    harness.write_text("""
using System;
using System.IO;
class EnvTest {
    static void Main(string[] args) {
        string root = args[1];
        if (args[0] == "create" || args[0] == "partial") {
            string owner = DesktopEnvironment.Begin(root);
            if (owner == null) throw new Exception("Fresh installation was not recognised");
            string env = Path.Combine(root, ".venv");
            Directory.CreateDirectory(Path.Combine(env, "Scripts"));
            File.WriteAllText(Path.Combine(env, "pyvenv.cfg"), "config");
            File.WriteAllText(Path.Combine(env, "Scripts", "python.exe"), "python");
            DesktopEnvironment.Record(root, owner, args[0] != "partial");
        } else if (args[0] == "retry") {
            string owner = DesktopEnvironment.Begin(root);
            if (owner == null) throw new Exception("Retry lost ownership");
            File.WriteAllText(Path.Combine(root, ".venv", "new-package"), "downloaded");
            DesktopEnvironment.Record(root, owner);
        } else if (args[0] == "reuse") {
            if (DesktopEnvironment.Begin(root) != null) throw new Exception("Adopted existing environment");
        } else {
            DesktopEnvironment.Remove(root);
        }
    }
}
""", "utf8")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
    exe = work / "env-test.exe"
    subprocess.run(
        [compiler, "/nologo", "/codepage:65001", "/main:EnvTest", "/r:System.Runtime.Serialization.dll",
         "/out:env-test.exe", installer.ROOT / "scripts/WindowsLauncher.cs", harness],
        cwd=work, check=True, timeout=30,
    )

    def run(action, root):
        assert root.resolve().is_relative_to(work.parent) and not root.is_junction()
        subprocess.run([exe, action, root], cwd=work, check=True, timeout=45)

    return run


def test_clean_only_owned_desktop_files(tmp_path, environment_helper):
    root = tmp_path / "安装 测试"
    root.mkdir()
    (root / "Uninstall.exe").touch()
    project = root / "my-project/.workbench/runtime/.venv"
    project.mkdir(parents=True)
    (project / "notes").write_text("project")
    env = root / ".venv"
    environment_helper("create", root)
    environment_helper("reuse", root)
    environment_helper("remove", root)
    assert not env.exists()
    assert (project / "notes").read_text() == "project"

    environment_helper("create", root)
    (env / "personal.txt").write_text("keep")
    (env / "Scripts/python.exe").write_text("edited")
    environment_helper("reuse", root)
    environment_helper("remove", root)
    assert not (env / "pyvenv.cfg").exists()
    assert (env / "personal.txt").read_text() == "keep"
    assert (env / "Scripts/python.exe").read_text() == "edited"


def test_never_adopt_or_follow_replaced_environment(tmp_path, environment_helper):
    import _winapi

    root = tmp_path / "app"
    root.mkdir()
    (root / "Uninstall.exe").touch()
    env = root / ".venv"
    environment_helper("create", root)
    moved = tmp_path / "other"
    env.rename(moved)
    shutil.copytree(moved, env)
    environment_helper("remove", root)
    assert (env / "pyvenv.cfg").read_text() == "config"
    env.rename(tmp_path / "copy")
    _winapi.CreateJunction(str(moved), str(env))
    try:
        environment_helper("remove", root)
        assert env.is_junction() and (moved / "pyvenv.cfg").read_text() == "config"
    finally:
        if env.is_junction():
            env.rmdir()
    moved.rename(env)
    external = tmp_path / "external"
    (env / "Scripts").rename(external)
    _winapi.CreateJunction(str(external), str(env / "Scripts"))
    try:
        environment_helper("remove", root)
        assert (external / "python.exe").read_text() == "python"
        assert (env / "Scripts").is_junction()
    finally:
        if (env / "Scripts").is_junction():
            (env / "Scripts").rmdir()


def test_untracked_or_invalid_environment_is_preserved(tmp_path, environment_helper):
    # Portable builds have no uninstaller, so the launcher must not claim a directory.
    environment_helper("reuse", tmp_path)
    assert not (tmp_path / ".venv").exists()
    (tmp_path / "Uninstall.exe").touch()
    env = tmp_path / ".venv"
    env.mkdir()
    (env / "pyvenv.cfg").write_text("other")
    environment_helper("reuse", tmp_path)
    environment_helper("remove", tmp_path)
    assert (env / "pyvenv.cfg").read_text() == "other"
    env.rename(tmp_path / "existing")
    environment_helper("create", tmp_path)
    receipt = env / ".datalab-files-v1"
    receipt.write_bytes(receipt.read_bytes()[:-8])
    environment_helper("remove", tmp_path)
    assert (env / "pyvenv.cfg").read_text() == "config"
    assert (env / "Scripts/python.exe").read_text() == "python"


def test_retry_after_incomplete_download_does_not_claim_user_files(tmp_path, environment_helper):
    (tmp_path / "Uninstall.exe").touch()
    env = tmp_path / ".venv"
    environment_helper("partial", tmp_path)
    environment_helper("retry", tmp_path)
    environment_helper("remove", tmp_path)
    assert not env.exists()
    environment_helper("partial", tmp_path)
    (env / "notes").write_text("personal")
    environment_helper("reuse", tmp_path)
    environment_helper("remove", tmp_path)
    assert (env / "notes").read_text() == "personal"
    assert not (env / "pyvenv.cfg").exists()


def manifest():
    return {
        "version": "0.2.0",
        "examples": "cc0",
        "files": {
            "LICENSE": "",
            "examples/README.md": "",
            "examples/penguins.zip": "",
            "examples/flights.zip": "",
            "Start DataLab.cmd": "",
            "ui/dist/assets/font.woff2": "",
        },
    }


@pytest.mark.parametrize("invalid", ["../a", "tools/$x", "x/*", "NUL.txt", "a\\b", 'a"b', "a:1"])
def test_no_nsis_interpolation_or_unsafe_paths(invalid):
    m = manifest()
    m["files"][invalid] = ""
    with pytest.raises(ValueError):
        installer.payload_names(m)


def test_accept_only_public_pair_and_license():
    m = manifest()
    assert "manifest.json" in installer.payload_names(m)
    with pytest.raises(ValueError):
        installer.payload_names({**m, "examples": "all"})
    with pytest.raises(ValueError):
        installer.payload_names({**m, "version": "0.2.0\n!error"})
    m["files"]["examples/unapproved.zip"] = ""
    with pytest.raises(ValueError):
        installer.payload_names(m)
    del m["files"]["examples/unapproved.zip"]
    del m["files"]["LICENSE"]
    with pytest.raises(ValueError, match="MIT"):
        installer.payload_names(m)


def test_stage_and_uninstall_have_same_explicit_file_list(tmp_path):
    m = manifest()
    path = tmp_path / "trusted.zip"
    data = {name: name.encode() for name in installer.payload_names(m)}
    data["LICENSE"] = (installer.ROOT / "LICENSE").read_bytes()
    with zipfile.ZipFile(path, "x") as bundle:
        for name, content in data.items():
            bundle.writestr("DataLab-0.2.0-cc0/" + name, content)
    hashes = installer.stage(tmp_path, path, m)
    assert hashes == {name: release.digest(content) for name, content in data.items()}
    remove = (tmp_path / "remove.nsh").read_text("ascii").splitlines()
    assert remove == ['Delete "$INSTDIR\\' + name.replace("/", "\\") + '"' for name in sorted(data)]
    directories = (tmp_path / "directories.nsh").read_text("ascii")
    assert directories.index('ui\\dist\\assets"') < directories.index('ui\\dist"')
    script = (installer.ROOT / "scripts/installer.nsi").read_text("utf-8")
    assert "RequestExecutionLevel user" in script
    assert "WriteRegStr HKCU " in script and "HKLM" not in script
    assert "MUI_FINISHPAGE_RUN" not in script and "ExecShell" not in script
    assert "rmdir /r" not in (script + directories).lower()


def test_compiler_cache_fails_closed(tmp_path):
    with pytest.raises(FileNotFoundError):
        installer.compiler(tmp_path, tmp_path, offline=True)
    (tmp_path / "nsis-3.13.zip").write_bytes(b"modified")
    with pytest.raises(ValueError, match="NSIS"):
        installer.compiler(tmp_path, tmp_path, offline=True)


def test_nsis_silent_directory_must_be_last_and_unquoted():
    setup = Path(r"C:\本地 发布\DataLab Setup.exe")
    home = Path(r"C:\自选 目录\数据工作台")
    assert installer._install_command(setup) == f'"{setup}" /S'
    assert installer._install_command(setup, desktop=False) == f'"{setup}" /S /NoDesktop'
    assert installer._install_command(setup, directory=home) == f'"{setup}" /S /D={home}'
    assert installer._install_command(setup, directory=home, desktop=False) == (
        f'"{setup}" /S /NoDesktop /D={home}'
    )


def test_installer_location_and_shortcut_options():
    script = (installer.ROOT / "scripts/installer.nsi").read_text("utf-8")
    directory = script.index("!insertmacro MUI_PAGE_DIRECTORY")
    options = script.index("Page custom ShortcutPage ShortcutLeave")
    assert directory < options < script.index("!insertmacro MUI_PAGE_INSTFILES")
    assert "${NSD_CreateCheckbox}" in script
    assert "StrCpy $WantDesktop ${BST_CHECKED}" in script
    assert "${NSD_SetState} $DesktopCheck $WantDesktop" in script
    assert "${NSD_GetState} $DesktopCheck $WantDesktop" in script
    assert '"/NoDesktop"' in script and "StrCpy $WantDesktop ${BST_UNCHECKED}" in script
    assert r'"$TEMP\Desktop"' in script and r'"$TEMP\Start Menu"' in script
    assert r'"$TEMP\DataLab-installer.check"' in script
