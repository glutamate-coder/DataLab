"""Exercise release gates without downloading third-party software or reading user projects."""

import json
import os
import subprocess
import sys
import tomllib
import zipfile
from pathlib import Path

import pytest

from scripts import check_first_start, release


@pytest.fixture
def files(monkeypatch):
    payload = {name: b"" for name in release.FIXED - release.excluded("cc0")}
    payload.update(
        {
            "pyproject.toml": b'[project]\nversion="0.2.0"',
            "ui/dist/index.html": b'<script src="./assets/app.js"></script><link href="./assets/app.css">',
            "ui/dist/assets/app.js": b"ready()",
            "ui/dist/assets/app.css": b"body{}",
        }
    )
    monkeypatch.setattr(release, "UV_EXE_SHA", release.digest(b""))
    monkeypatch.setattr(release, "CASES", {name: release.digest(b"") for name in release.CASES})
    return payload


def test_release_roster_matches_only_reviewed_sources():
    app = release.source_files(release.ROOT)
    assert release.DEFAULT_PROFILE == "cc0"
    assert not release.excluded("cc0").intersection(app)
    assert not {".env", ".local", "tests", "__pycache__", "settings.json", "node_modules"} & {
        part for name in app for part in Path(name).parts
    }
    for case in release.PROFILES["cc0"]:
        assert release.digest(app[f"examples/{case}.zip"]) == release.CASES[case]
    assert all(not name.startswith("ui/") for name in app)
    assert app["Start DataLab.cmd"].isascii()
    assert "lab/drafts.py" in app
    assert "lab/examples.py" not in app


def test_removed_demo_module_requires_a_known_legacy_archive(files):
    files["DataLab.exe"] = b"MZ"
    files["pyproject.toml"] = b'[project]\nversion="0.2.5"'
    files["lab/examples.py"] = b""
    legacy_sha = "b5da4f3187c1fc5355714f83ce2b07505059c29fa6bb2c3912142cfcc75f357a"
    release.validate(files, archive_sha=legacy_sha)
    with pytest.raises(ValueError, match=r"未授权文件 lab/examples\.py"):
        release.validate(files, archive_sha="0" * 64)
    files["pyproject.toml"] = b'[project]\nversion="0.2.6"'
    with pytest.raises(ValueError, match=r"未授权文件 lab/examples\.py"):
        release.validate(files)


@pytest.mark.skipif(os.name != "nt", reason="Windows release CLI")
def test_cli_build_defaults_to_public_examples_and_separates_internal_outputs(monkeypatch):
    calls = []

    def record(root, out, offline, profile):
        calls.append((out, profile))
        return out / "stub.zip", "test"

    monkeypatch.setattr(release, "build", record)
    for flags in ([], ["--examples", "all"]):
        monkeypatch.setattr(sys, "argv", ["release.py", *flags])
        release.main()
    assert calls == [(release.DEFAULT_OUT, "cc0"), (release.INTERNAL_OUT, "all")]
    assert release.DEFAULT_OUT != release.INTERNAL_OUT


@pytest.mark.skipif(
    any(not (release.ROOT / file).is_file() for file in release.excluded("cc0")),
    reason="Internal-only assessment bundles are absent from the public source archive",
)
def test_internal_all_roster_requires_explicit_opt_in():
    app = release.source_files(release.ROOT, "all")
    assert "仅限内部验收" in app["Readme.txt"].decode()
    version = release.check_versions(release.ROOT, app)
    assert release.install_directory(version, "all") in app["Readme.txt"].decode()
    for case, sha in release.CASES.items():
        assert release.digest(app[f"examples/{case}.zip"]) == sha


def test_accepted_mit_license_is_preserved_and_verified(tmp_path, files):
    license_file = release.ROOT / "LICENSE"
    if license_file.exists():
        assert release.source_files(release.ROOT)["LICENSE"] == license_file.read_bytes()
    files["LICENSE"] = b"MIT License\n\nCopyright (c) Test"
    archive = tmp_path / "licensed.zip"
    release.make_zip(files, "0.2.0", archive)
    m = release.verify(archive, release.digest(archive.read_bytes()))
    assert m["examples"] == "cc0"
    assert m["files"]["LICENSE"] == release.digest(files["LICENSE"])
    with pytest.raises(ValueError, match="LICENSE"):
        release.validate({**files, "LICENSE": b"unreviewed"})


def test_missing_license_still_permits_warned_local_preview(monkeypatch):
    original = os.path.lexists
    monkeypatch.setattr(
        release.os.path,
        "lexists",
        lambda path: False if path == release.ROOT / "LICENSE" else original(path),
    )
    with pytest.warns(UserWarning, match="未附项目 LICENSE"):
        preview = release.source_files(release.ROOT)
    assert "LICENSE" not in preview
    assert "本机预览未附项目 LICENSE" in preview["Readme.txt"].decode()


def test_desktop_and_ui_advance_without_changing_analysis_environment(tmp_path):
    app = release.source_files(release.ROOT)
    version = release.check_versions(release.ROOT, app)
    assert version == "0.2.7"
    runtime = tomllib.loads(app["runtime/pyproject.toml"].decode())["project"]
    assert (runtime["name"], runtime["version"]) == ("datalab-analysis", "0.1.0")
    ui = tmp_path / "ui"
    ui.mkdir()
    (ui / "package.json").write_text('{"name":"datalab-ui","version":"0.1.0"}', encoding="utf8")
    (ui / "package-lock.json").write_bytes((release.ROOT / "ui/package-lock.json").read_bytes())
    with pytest.raises(ValueError, match="前端"):
        release.check_versions(tmp_path, app)
    app["uv.lock"] = app["uv.lock"].replace(f'version = "{version}"'.encode(), b'version = "0.1.0"')
    with pytest.raises(ValueError, match="uv.lock"):
        release.check_versions(release.ROOT, app)


def test_install_roots_do_not_share_venvs_or_extra_examples(tmp_path, files):
    old = tmp_path / "DataLab"
    (old / ".venv").mkdir(parents=True)
    marker = old / ".venv/pyvenv.cfg"
    marker.write_bytes(b"keep prior installation")
    assert release.install_directory("0.1.0", "all") == old.name
    for profile in ("all", "cc0"):
        new = {**files, **{f"examples/{case}.zip": b"" for case in release.PROFILES[profile]}}
        archive = tmp_path / f"{profile}.zip"
        release.make_zip(new, "0.2.0", archive, profile)
        release.verify(archive, release.digest(archive.read_bytes()), profile)
        with zipfile.ZipFile(archive) as bundle:
            bundle.extractall(tmp_path)
        root = tmp_path / f"DataLab-0.2.0-{profile}"
        assert (root / "manifest.json").is_file()
        assert not (root / ".venv").exists()
        (root / ".venv").mkdir()
    assert not (old / "manifest.json").exists()
    assert marker.read_bytes() == b"keep prior installation"
    assert (tmp_path / "DataLab-0.2.0-all/examples/bearing.zip").exists()
    assert not (tmp_path / "DataLab-0.2.0-cc0/examples/bearing.zip").exists()


def test_declines_renamed_or_mixed_roots(tmp_path, files):
    original = tmp_path / "original.zip"
    release.make_zip(files, "0.2.0", original)
    for mixed in (True, False):
        modified = tmp_path / f"renamed-{mixed}.zip"
        with zipfile.ZipFile(original) as src, zipfile.ZipFile(modified, "w") as dest:
            for info in src.infolist():
                data = src.read(info)
                if not mixed or info.filename.endswith("/manifest.json"):
                    info.filename = info.filename.replace("DataLab-0.2.0-cc0/", "DataLab/")
                dest.writestr(info, data)
        with pytest.raises(ValueError, match="路径|安装目录"):
            release.verify(modified, release.digest(modified.read_bytes()))


def test_prior_interpreters_cannot_leak_into_install_profile(tmp_path, monkeypatch):
    monkeypatch.setenv("SystemRoot", str(tmp_path / "Windows"))
    for key in (
        "PATH",
        "VIRTUAL_ENV",
        "UV_CACHE_DIR",
        "UV_PYTHON_INSTALL_DIR",
        "OPENAI_API_KEY",
        "PYTHONHOME",
        "USERPROFILE",
    ):
        monkeypatch.setenv(key, "private-value")
    env = check_first_start.clean_env(tmp_path)
    assert "private-value" not in env.values()
    for key in ("LOCALAPPDATA", "APPDATA", "USERPROFILE", "TEMP", "TMP"):
        assert Path(env[key]).is_relative_to(tmp_path)
    assert env["PATH"] == str(tmp_path / "Windows/System32")


def test_current_archive_must_always_include_drafts(tmp_path, files):
    del files["lab/drafts.py"]
    with pytest.raises(ValueError, match="lab/drafts.py"):
        release.make_zip(files, "0.2.0", tmp_path / "missing.zip")


def test_cold_start_checks_interpreter_origin(monkeypatch, tmp_path):
    root = tmp_path / "DataLab"
    env = {"LOCALAPPDATA": str(tmp_path / "local")}
    executable = root / ".venv/Scripts/python.exe"
    system = ["3.12.7", str(executable), str(tmp_path / "system-python")]
    monkeypatch.setattr(check_first_start, "python", lambda *_: system)
    with pytest.raises(RuntimeError, match="复用了外部"):
        check_first_start.interpreter(root, env)
    assert check_first_start.interpreter(root, env, managed=False) == system
    system[2] = str(tmp_path / "local/DataLab/python/cpython-3.12")
    assert check_first_start.interpreter(root, env) == system


def test_cold_test_never_falls_through_to_open_app(tmp_path):
    with pytest.raises(ValueError, match="自检模式"):
        check_first_start.launch(tmp_path, {}, "")


def test_dual_archives_require_the_graphical_launcher(files, tmp_path):
    files["pyproject.toml"] = b'[project]\nversion="0.2.6"'
    files.pop("DataLab.exe", None)
    with pytest.raises(ValueError, match="DataLab.exe"):
        release.make_zip(files, "0.2.6", tmp_path / "missing-launcher.zip")


@pytest.mark.skipif(os.name != "nt", reason="Windows .NET Framework")
def test_launcher_platform_matrix_and_webview_detection(tmp_path):
    # Compile the production policy and a caller in one assembly. No downloads,
    # registry writes, UI or simulated processor environment variables.
    source = release.ROOT / "scripts/WindowsLauncher.cs"
    assert source.is_file()
    harness = tmp_path / "PolicyTest.cs"
    harness.write_text("""
using System;
class PolicyTest {
    static int Main() {
        if (StartupPolicy.Host(0x8664, 19045) != "x64") return 1;
        if (StartupPolicy.Host(0xAA64, 22000) != "ARM64") return 2;
        if (StartupPolicy.Host(0xAA64, 19045) != null) return 3;
        if (StartupPolicy.Host(0x14c, 22631) != null) return 4;
        if (StartupPolicy.Host(0x200, 22631) != null) return 5;
        if (StartupPolicy.WebViewVersion("0.0.0.0", null) != null) return 6;
        if (StartupPolicy.WebViewVersion(null, "144.0.1.2") != "144.0.1.2") return 7;
        if (StartupPolicy.WebViewVersion("142.1.0.1", "") != "142.1.0.1") return 8;
        if (StartupPolicy.WebViewVersion("bad", "140.1.0.2") != "140.1.0.2") return 9;
        return 0;
    }
}
""", encoding="utf8")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
    subprocess.run([compiler, "/nologo", "/codepage:65001", "/main:PolicyTest", "/r:System.Runtime.Serialization.dll",
                    "/out:policy.exe", source, harness], cwd=tmp_path, check=True, timeout=30)
    subprocess.run([tmp_path / "policy.exe"], check=True, timeout=20)


def test_reject_incompatible_python_before_loading_dependencies(monkeypatch):
    import sysconfig
    from scripts import launch

    for platform in ("win32", "win-arm64"):
        monkeypatch.setattr(sysconfig, "get_platform", lambda: platform)
        with pytest.raises(RuntimeError, match="x64"):
            launch.require_x64_python()
    monkeypatch.setattr(sysconfig, "get_platform", lambda: "win-amd64")
    launch.require_x64_python()


@pytest.mark.skipif(os.name != "nt", reason="Windows .NET Framework")
def test_startup_progress_tracks_completed_work_and_waits_for_window(tmp_path):
    harness = tmp_path / "ProgressTest.cs"
    harness.write_text("""
using System;
class ProgressTest {
    static int Main() {
        var p = new StartupProgress(true, 100);
        if (p.Step != 1 || p.Percent != 0 || !p.Estimate(0).Contains("分钟")) return 1;
        p.Move(2, "verify");
        p.Move(3, "python");
        p.Observe("Downloading cpython-3.12.13-windows-x86_64-none (23.0MiB)", 2);
        if (p.Step != 3) return 2;
        p.Observe("Resolved 58 packages in 1ms", 8);
        int start = p.Percent;
        p.Observe("Downloading pandas (20.0MiB)", 10);
        p.Observe("Downloading numpy (30.0MiB)", 11);
        p.Observe("Downloaded unknown", 12);
        if (p.Step != 4 || p.Percent != start) return 3;
        p.Observe("  Downloaded numpy", 23);
        int half = p.Percent;
        p.Observe("Downloaded numpy", 24);
        if (half <= start || p.Percent != half || !p.Detail.Contains("pandas")) return 4;
        p.Observe("  Downloaded pandas", 30);
        if (p.Percent <= half || p.Percent >= 90 || !p.Estimate(30).Contains("1 分钟")) return 5;
        if (p.Estimate(120).Contains("秒")) return 6; // stalled, no stale countdown
        p.Observe("Prepared 42 packages in 50s", 130);
        int prepared = p.Percent;
        p.Observe(" Downloading retry (1.0MiB)", 131);
        if (p.Percent < prepared) return 7;
        p.Move(5, "desktop");
        if (p.Step != 5 || p.Percent >= 100) return 8;
        p.Ready();
        if (p.Percent != 100) return 9;
        var warm = new StartupProgress(false, 100);
        warm.Move(3, "check");
        warm.Observe("Checked 42 packages in 4ms", 1);
        if (warm.Step != 4 || warm.Percent < 80 || warm.Percent >= 100) return 10;
        string url = "https://files.pythonhosted.org/packages/aa/test.whl";
        string original = "url = " + url + ", hash = sha256:0123456789";
        if (Startup.MirrorLock(original) !=
            "url = https://mirrors.tuna.tsinghua.edu.cn/pypi/web/packages/aa/test.whl, hash = sha256:0123456789") return 11;
        var retry = new StartupProgress(true, 100);
        retry.Observe("Downloading scipy (35.0MiB)", 2);
        retry.Observe("Downloaded scipy", 20);
        int before = retry.Percent;
        retry.SyncSource("官方源");
        retry.Observe("Downloading scipy (35.0MiB)", 25);
        retry.Observe("Downloaded scipy", 40);
        if (retry.Percent != before || retry.Source != "官方源") return 12;
        return 0;
    }
}
""", encoding="utf8")
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
    subprocess.run(
        [compiler, "/nologo", "/codepage:65001", "/main:ProgressTest", "/r:System.Runtime.Serialization.dll",
         "/out:progress.exe", release.ROOT / "scripts/WindowsLauncher.cs", harness],
        cwd=tmp_path, check=True, timeout=30,
    )
    subprocess.run([tmp_path / "progress.exe"], check=True, timeout=20)


def test_cc0_source_roster():
    app = release.source_files(release.ROOT, "cc0")
    assert {name for name in app if name.startswith("examples/")} == {
        "examples/README.md",
        "examples/penguins.zip",
        "examples/flights.zip",
    }
    assert b"Grunfeld" not in app["Readme.txt"]
    assert b"CWRU" not in app["Readme.txt"]


def test_cc0_rejects_extra_or_missing_bundles(files, tmp_path):
    path = tmp_path / "demo.zip"
    with pytest.raises(ValueError, match="未授权"):
        release.make_zip({**files, "examples/bearing.zip": b""}, "0.2.0", path, "cc0")
    release.make_zip(files, "0.2.0", path, "cc0")
    sha = release.digest(path.read_bytes())
    assert release.verify(path, sha, "cc0")["examples"] == "cc0"
    with pytest.raises(ValueError, match="配置"):
        release.verify(path, sha, "all")
    del files["examples/flights.zip"]
    with pytest.raises(ValueError, match="缺少"):
        release.validate(files, "cc0")


def test_reproducible_and_verified(tmp_path, files):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    release.make_zip(files, "0.2.0", a)
    release.make_zip(dict(reversed(list(files.items()))), "0.2.0", b)
    assert a.read_bytes() == b.read_bytes()
    assert release.verify(a, release.digest(b.read_bytes()))["version"] == "0.2.0"
    with pytest.raises(ValueError, match="SHA-256"):
        release.verify(a, "0" * 64)


@pytest.mark.parametrize(
    "name",
    [
        ".env",
        "settings.json",
        "lab/bad.py",
        "../settings.json",
        "ui/dist/assets/temp.js.map",
        "examples/private.zip",
        "runtime/.venv/config.py",
        "ui/dist/../assets/tool.js",
    ],
)
def test_excludes_unknown_paths(files, name):
    with pytest.raises(ValueError, match="未授权"):
        release.validate({**files, name: b"private"})


@pytest.mark.parametrize(
    "payload",
    [
        b"\\".join((b"C:", b"Users", b"example", b"derived.csv")),
        b"sk-" + b"A" * 36,
        b'{"apiKey": "' + b"A" * 36 + b'"}',
        b"OPENAI_API_KEY=" + b"A" * 36,
    ],
)
def test_rejects_machine_paths_and_secrets(files, payload):
    with pytest.raises(ValueError, match="疑似凭据") as error:
        release.validate({**files, "ui/dist/assets/app.js": payload})
    assert payload.decode() not in str(error.value)


def test_rejects_missing_assets_changed_sample_and_tools(files):
    for name, reason in [("examples/flights.zip", "审核版本"), ("tools/uv.exe", "可执行文件")]:
        with pytest.raises(ValueError, match=reason):
            release.validate({**files, name: b"modified"})
    del files["ui/dist/assets/app.js"]
    with pytest.raises(ValueError, match="资源缺失"):
        release.validate(files)


@pytest.mark.parametrize(
    "manifest",
    [
        None,
        b"invalid",
        b"[]",
        b'{"version":"0.2.0","examples":[],"files":{}}',
        json.dumps({"version": "0.2.0", "files": {}, "examples": "all"}).encode(),
    ],
)
def test_rejects_zip_with_false_manifest(files, tmp_path, manifest):
    a, b = tmp_path / "a.zip", tmp_path / "b.zip"
    release.make_zip(files, "0.2.0", a)
    with zipfile.ZipFile(a) as src, zipfile.ZipFile(b, "w") as dest:
        for info in src.infolist():
            data = src.read(info)
            if info.filename.endswith("/manifest.json"):
                if manifest is None:
                    continue
                data = manifest
            dest.writestr(info, data)
    with pytest.raises(ValueError, match="清单"):
        release.verify(b, release.digest(b.read_bytes()))


def test_rejects_linked_inputs(tmp_path):
    source = tmp_path / "source.txt"
    source.write_bytes(b"secret")
    (tmp_path / "link.txt").hardlink_to(source)
    with pytest.raises(ValueError, match="普通文件"):
        release.checked_file(tmp_path, "link.txt")


@pytest.mark.skipif(os.name != "nt", reason="Windows launcher")
@pytest.mark.parametrize("folder,missing_shell", [("安装 目录", False), ("我的电脑 [张三] & 研究", False), ("中文", True)])
def test_launcher_verifies_before_install_and_rejects_mixed_profiles(tmp_path, files, folder, missing_shell):
    archive = tmp_path / "synthetic.zip"
    files["Start DataLab.cmd"] = release.source_files(release.ROOT)["Start DataLab.cmd"]
    compiler = Path(os.environ["SystemRoot"]) / "Microsoft.NET/Framework/v4.0.30319/csc.exe"
    subprocess.run(
        [compiler, "/nologo", "/codepage:65001", "/target:winexe", "/out:DataLab.exe",
         "/r:System.Runtime.Serialization.dll", release.ROOT / "scripts/WindowsLauncher.cs"],
        cwd=tmp_path, check=True, timeout=30,
    )
    files["DataLab.exe"] = (tmp_path / "DataLab.exe").read_bytes()
    files["pyproject.toml"] = b'[project]\nversion="0.2.6"'
    release.make_zip(files, "0.2.6", archive, "cc0")
    with zipfile.ZipFile(archive) as bundle:
        bundle.extractall(tmp_path / folder)
    root = tmp_path / folder / "DataLab-0.2.6-cc0"
    env = check_first_start.clean_env(tmp_path)
    if missing_shell:
        # Simulate an unavailable %SystemRoot%\...\WindowsPowerShell directory
        # in this disposable process only. The real cmd.exe is addressed directly.
        env["SYSTEMROOT"] = str(tmp_path / "absent")

    def run():
        result = subprocess.run(
            [
                str(Path(os.environ["SystemRoot"]) / "System32/cmd.exe"),
                "/d",
                "/c",
                "call",
                "Start DataLab.cmd",
                "--verify",
            ],
            cwd=root,
            env=env,
            capture_output=True,
            check=False,
            timeout=30,
        )
        return result.returncode, (result.stdout + result.stderr).decode("utf8", "replace")

    code, output = run()
    assert code == 0 and "DataLab 0.2.6" in output, output
    extra = root / "examples/bearing.zip"
    extra.write_bytes(b"unlisted")
    code, output = run()
    assert code != 0 and "bearing.zip" in output, output
    extra.unlink()
    (root / "lab/desktop.py").write_bytes(b"modified")
    code, output = run()
    assert code != 0 and "desktop.py" in output, output
    (root / "tools/uv.exe").unlink()
    (root / "lab/desktop.py").write_bytes(files["lab/desktop.py"])
    code, output = run()
    assert code != 0 and "uv.exe" in output, output
    assert not (root / ".venv").exists()
