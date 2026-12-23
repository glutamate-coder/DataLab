"""Installer input, script generation and non-destructive uninstall contract."""

import zipfile

import pytest

from scripts import installer, release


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
