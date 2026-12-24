"""Build a Windows preview or verify it independently using Python 3.12's standard library."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import tomllib
import urllib.request
import warnings
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / ".local" / "releases"
INTERNAL_OUT = ROOT / ".local" / "internal-releases"
UV_URL = (
    "https://files.pythonhosted.org/packages/cb/27/"
    "c3da5b9136925ea2bc9209f7cabbfae12fd191f778456ead0f2d6de446a7/"
    "uv-0.12.0-py3-none-win_amd64.whl"
)
UV_WHEEL_SHA = "ffdfed09a23e67ef6facf1d4db978a3cd73a886674644131a11a933fd746904a"
UV_EXE_SHA = "268cd62b99395eb53825795518e067e4b27ec4b445175df343824689f307c807"
ROSLYN_URL = (
    "https://api.nuget.org/v3-flatcontainer/microsoft.net.compilers.toolset/"
    "4.14.0/microsoft.net.compilers.toolset.4.14.0.nupkg"
)
ROSLYN_SHA = "941a9cf3ea618d88d01a3dd6b1a45a06bcf07716a9f81ce4031caa3edd24a845"
# These exact four bundles contain public data, recorded scripts and intermediate tables.
# Never substitute the current user's project directory or blindly collect examples/*.zip.
CASES = {
    "penguins": "5ac778413cf1dfab9d4c4a83aadf993b908deb49c2b0ab0927f45bc3dea18577",
    "flights": "58b48354ef74bb988a7f35ef8d44a12cf5490d427aa9e479ad4eede486a2bee9",
    "grunfeld": "450eee1a0b2c1bfd2a08520705d3cfe43ca6f886241ff32aceb43f27e4d44667",
    "bearing": "8dd090b9e84a420043e5fe08686aad67633e8daac97163ae7811482c8529f4b3",
}
PROFILES = {"all": tuple(CASES), "cc0": ("penguins", "flights")}
DEFAULT_PROFILE = "cc0"
# Match the complete archive, not the version string. These local previews were
# built before lab/drafts.py existed and are retained for upgrade/rollback QA.
PRE_DRAFT_ARCHIVES = {
    "7f17c01dc979fc10d39341c02f1c0869b78469ffa5d3d2fa964fce89214eb348",
    "8b460561546ebf0716527c5730e94d6459d27c4ab92fb15b7a6783efb72b4374",
    "6b070c529bcc719e932356161c5a820b60eee52e2ebe5c1c98c60f456d7e0b08",
    "c19c4b8d4b3b7d224035f68fa2509f410a80845e47e4f8726c526a86ce286f0f",
}
# Only previously verified, byte-identical archives may omit these new modules.
PRE_020_ARCHIVES = PRE_DRAFT_ARCHIVES | {
    "14ecc662d85186af0698314d956be0f67a88b8bc89bb837a405497d15aa59faf",
    "dffac6c96b32c5a5f6eb372887faebc1706493a518b0619de01db9a840b0f5a5",
    "8dcb4146a41aa8c5bbcd4cd06e71a272e2dce6b4c96b813665e5c0ee63e47047",
    "ed294f4d14446294f8246100157d9709bded6292684cd910138503be015b41d3",
}
# Only verified historical Windows ZIPs through 0.2.5 included lab/examples.py.
PRE_026_ARCHIVES = PRE_020_ARCHIVES | {
    "deb42fc0c9cad4b234c41185d6e5337a1137b86417d46d2fe1562fdb2dfd9419",
    "e43d8ef770d602351e5fab3a8e10adbe264f4efb8dcc303cd1d42db866eef94f",
    "cf0697ce6c9f560ec81d984fc42eca0087b0380baa69c6fdab685a18a20fa5aa",
    "1382141d56e0428c2b016e798e683306461c632ca313a52d23178afee9570309",
    "2834c22f02526557d9f827a4a5ff88aad214b1233bdcf0afd64e18707c51ee3d",
    "b5da4f3187c1fc5355714f83ce2b07505059c29fa6bb2c3912142cfcc75f357a",
}
MODULES = [
    "__init__",
    "adaptive",
    "agent",
    "artifacts",
    "capacity",
    "comparison",
    "context",
    "contracts",
    "dataio",
    "datasets",
    "desktop",
    "drafts",
    "explore",
    "history",
    "labels",
    "library",
    "operations",
    "paths",
    "inquiry",
    "previews",
    "probe",
    "retained",
    "script_batches",
    "sharing",
    "project",
    "proposals",
    "purge",
    "recycle",
    "redraw",
    "retry",
    "runner",
    "sandbox",
    "showcase",
    "tasks",
]
APP_FILES = {
    "pyproject.toml",
    "uv.lock",
    "runtime/pyproject.toml",
    "runtime/uv.lock",
    "lab/worker.txt",
    "lab/probe_worker.txt",
    "examples/README.md",
    *(f"lab/{name}.py" for name in MODULES),
    *(f"examples/{case}.zip" for case in CASES),
}
FIXED = {
    *APP_FILES,
    "DataLab.pyw",
    "Start DataLab.cmd",
    "Readme.txt",
    "tools/uv.exe",
    "notices/uv-LICENSE-APACHE",
    "notices/uv-LICENSE-MIT",
    "notices/uv.cyclonedx.json",
    "notices/frontend.txt",
    "ui/dist/index.html",
}
ASSET = re.compile(r"ui/dist/assets/[\w.-]+\.(?:js|css|woff2?|ttf)")
SENSITIVE = re.compile(
    rb"(?i)(?:[a-z]:[\\/]+users[\\/]|sk-[a-z\d_-]{24,}|-----BEGIN [A-Z ]*PRIVATE KEY-----|"
    rb"""(?:openai_api_key|api[_-]?key|access[_-]?token)["']?\s*[:=]\s*["'][a-z\d_.-]{20,}|"""
    rb"""(?:^|\n)\s*(?:openai_api_key|api[_-]?key|access[_-]?token)\s*=\s*[a-z\d_.-]{20,})"""
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def checked_file(root, relative):
    path = root / relative
    if (
        not path.is_file()
        or path.resolve() != root.resolve() / relative
        or not path.resolve().is_relative_to(root.resolve())
        or path.is_symlink()
        or path.stat().st_nlink > 1
    ):
        raise ValueError(f"文件缺失或不是普通文件 {relative}")
    return path.read_bytes()


def excluded(profile):
    if profile not in PROFILES:
        raise ValueError("未知示例配置")
    return {f"examples/{case}.zip" for case in CASES if case not in PROFILES[profile]}


def install_directory(version, profile):
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or profile not in PROFILES:
        raise ValueError("发布目录包含未知版本或示例配置")
    # Original previews were all rooted at DataLab/. Keep them readable for rollback.
    if version == "0.1.0":
        return "DataLab"
    return f"DataLab-{version}-{profile}"


def check_versions(root, files):
    desktop = tomllib.loads(files["pyproject.toml"].decode())["project"]
    version = desktop["version"]
    app = json.loads(checked_file(root, "ui/package.json"))
    locked = json.loads(checked_file(root, "ui/package-lock.json"))
    if any(
        item.get("name") != "datalab-ui" or item.get("version") != version
        for item in (app, locked, locked["packages"][""])
    ):
        raise ValueError("前端项目、前端锁和桌面版本不一致")
    if any(item.get("license") != "MIT" for item in (desktop, app, locked["packages"][""])):
        raise ValueError("请核对应用及前端的 MIT 许可元数据")
    for base in ("", "runtime/"):
        project = tomllib.loads(files[base + "pyproject.toml"].decode())["project"]
        packages = tomllib.loads(files[base + "uv.lock"].decode())["package"]
        virtual = [(p["name"], p["version"]) for p in packages if p["source"] == {"virtual": "."}]
        if virtual != [(project["name"], project["version"])]:
            raise ValueError(f"{base}uv.lock 与对应项目版本不一致")
    return version


def source_files(root, profile=DEFAULT_PROFILE):
    extras = {p.stem for p in (root / "lab").glob("*.py")} - set(MODULES)
    if extras:
        raise ValueError(f"未审核的应用模块，请核对发布清单 {sorted(extras)}")
    files = {name: checked_file(root, name) for name in sorted(APP_FILES - excluded(profile))}
    version = check_versions(root, files)
    for name in ("uv.lock", "runtime/uv.lock"):
        for package in tomllib.loads(files[name].decode())["package"]:
            if package["source"] not in ({"virtual": "."}, {"registry": "https://pypi.org/simple"}):
                raise ValueError(f"锁文件含非公开源 {name}")
            for entry in [*package.get("wheels", []), package.get("sdist")]:
                if entry and (
                    not entry["url"].startswith("https://files.pythonhosted.org/")
                    or not re.fullmatch("sha256:[a-f0-9]{64}", entry.get("hash", ""))
                ):
                    raise ValueError(f"依赖未固定到公开来源和哈希 {name}")
    files["DataLab.pyw"] = checked_file(root, "scripts/launch.py")
    files["Start DataLab.cmd"] = (
        checked_file(root, "scripts/start-release.cmd")
        .replace(b"\r\n", b"\n")
        .replace(b"\n", b"\r\n")
    )
    guide = checked_file(root, "docs/windows-quickstart.md").decode("utf8")
    if not guide.startswith(f"# DataLab {version} "):
        raise ValueError("使用说明与当前桌面版本不一致")
    if profile == "cc0":
        guide = "".join(
            line
            for line in guide.splitlines(keepends=True)
            if not line.startswith(("- Grunfeld", "- CWRU", "- 内部版"))
        )
    else:
        guide = "仅限内部验收，含尚待核对再分发许可的数据。请勿外发。\n\n" + guide
        guide = guide.replace(f"DataLab-{version}-cc0", f"DataLab-{version}-all")
    if os.path.lexists(root / "LICENSE"):
        files["LICENSE"] = checked_file(root, "LICENSE")
    else:
        notice = "本机预览未附项目 LICENSE，请在对外分发前恢复仓库许可证并重新构建。"
        warnings.warn(notice, UserWarning, stacklevel=2)
        guide = notice + "\n\n" + guide
    files["Readme.txt"] = guide.encode("utf8")
    # Match the public source archive on Windows checkouts with mixed Git line endings.
    for name, data in files.items():
        if name.endswith((".py", ".pyw", ".md", ".txt")):
            files[name] = data.replace(b"\r\n", b"\n")
    return files


def uv_files(cache, offline):
    filename = UV_URL.rsplit("/", 1)[-1]
    path = cache / filename
    if path.exists():
        data = checked_file(cache, filename)
    else:
        if offline:
            raise ValueError(f"缺少已校验的构建缓存 {filename}")
        with urllib.request.urlopen(UV_URL, timeout=90) as response:
            data = response.read(25_000_000)
    if digest(data) != UV_WHEEL_SHA:
        raise ValueError("uv 下载或缓存校验失败")
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    with zipfile.ZipFile(io.BytesIO(data)) as wheel:
        base = "uv-0.12.0.dist-info"
        return {
            "tools/uv.exe": wheel.read("uv-0.12.0.data/scripts/uv.exe"),
            "notices/uv-LICENSE-APACHE": wheel.read(base + "/licenses/LICENSE-APACHE"),
            "notices/uv-LICENSE-MIT": wheel.read(base + "/licenses/LICENSE-MIT"),
            "notices/uv.cyclonedx.json": wheel.read(base + "/sboms/uv.cyclonedx.json"),
        }


def download_budget(root, uv):
    """Approximate cold-download bytes for the large transfers uv reports on stderr."""
    tree = subprocess.run(
        [str(uv), "tree", "--locked", "--offline", "--no-config", "--no-dev",
         "--python-platform", "windows", "--python-version", "3.12", "--format", "json"],
        cwd=root, stdout=subprocess.PIPE, check=True, timeout=90,
    )
    # Both Windows hosts use CPython 3.12 x64. Count one wheel per runtime package.
    wheel = re.compile(r"-(?:cp3(?:[7-9]|1[012])|(?:py2\.)?py3)-(?:cp312|abi3|none)-(?:win_amd64|any)\.whl$")
    total = 0
    for package in json.loads(tree.stdout)["resolution"].values():
        sizes = [w["size"] for w in package.get("wheels", []) if wheel.search(w["filename"])]
        if sizes and max(sizes) >= 1024 ** 2:
            total += max(sizes)
    return total


def windows_launcher(root, cache, work, offline):
    """The pinned compiler is a build dependency only. Never ship its install tree."""
    if __package__:
        from .installer import icon
    else:
        from installer import icon

    filename = ROSLYN_URL.rsplit("/", 1)[-1]
    path = cache / filename
    if path.exists():
        data = checked_file(cache, filename)
    else:
        if offline:
            raise ValueError("缺少 Roslyn 4.14.0 构建缓存")
        with urllib.request.urlopen(ROSLYN_URL, timeout=120) as response:
            data = response.read(32_000_000)
    if digest(data) != ROSLYN_SHA:
        raise ValueError("Roslyn 编译器校验失败")
    if not path.exists():
        cache.mkdir(parents=True, exist_ok=True)
        with path.open("xb") as stream:
            stream.write(data)
    compiler = work / "roslyn"
    compiler.mkdir()
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        for member in package.namelist():
            if re.fullmatch(r"tasks/net472/[\w.]+", member):
                (compiler / Path(member).name).write_bytes(package.read(member))
    source = checked_file(root, "scripts/WindowsLauncher.cs")
    (work / "WindowsLauncher.cs").write_bytes(source.replace(b"\r\n", b"\n"))
    (work / "download-bytes").write_text(str(download_budget(root, work / "uv.exe")), "ascii")
    icon(work / "DataLab.ico")
    subprocess.run(
        [str(compiler / "csc.exe"), "/nologo", "/noconfig", "/deterministic+", "/optimize+",
         "/target:winexe", "/platform:anycpu", "/codepage:65001", "/win32icon:DataLab.ico",
         "/r:System.dll,System.Core.dll,System.Drawing.dll,System.Windows.Forms.dll",
         "/r:System.Runtime.Serialization.dll,System.Xml.dll",
         "/resource:download-bytes,download-bytes",
         "/out:DataLab.exe", "WindowsLauncher.cs"],
        cwd=work, timeout=90, check=True,
    )
    return checked_file(work, "DataLab.exe")


def frontend(root, work, offline):
    # A separate clean checkout of frontend inputs prevents developer .env, public/,
    # sourcemaps, stale dist/ files and VITE_* environment variables from entering a build.
    src = root / "ui"
    for name in (
        "index.html",
        "package.json",
        "package-lock.json",
        "vite.config.ts",
        "postcss.config.cjs",
        "tailwind.config.cjs",
        "tsconfig.json",
    ):
        (work / name).write_bytes(checked_file(src, name))
    for item in sorted((src / "src").rglob("*")):
        if item.suffix in (".tsx", ".ts", ".css") and item.is_file():
            name = item.relative_to(src)
            (work / name).parent.mkdir(parents=True, exist_ok=True)
            (work / name).write_bytes(checked_file(src, name))
    packages = json.loads((work / "package-lock.json").read_bytes())["packages"]
    for key, package in packages.items():
        if key and (
            not package.get("resolved", "").startswith("https://registry.npmjs.org/")
            or not package.get("integrity", "").startswith("sha512-")
        ):
            raise ValueError(f"前端依赖未固定为公开来源及完整性摘要 {key}")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.upper().startswith(("VITE_", "NPM_CONFIG_", "NODE_OPTIONS", "NODE_PATH"))
    }
    env.update(NPM_CONFIG_USERCONFIG=os.devnull, NODE_ENV="production")
    npm, node = shutil.which("npm"), shutil.which("node")
    if not (npm and node):
        raise ValueError("构建需要 Node.js 和 npm")
    options = ["--ignore-scripts", "--no-audit", "--no-fund", "--include=dev"]
    if offline:
        options.append("--offline")
    for args in [
        [npm, "ci", *options],
        [node, "node_modules/typescript/bin/tsc", "--noEmit"],
        [node, "node_modules/vite/bin/vite.js", "build"],
    ]:
        subprocess.run(args, cwd=work, env=env, check=True, timeout=360)
    notices = []
    for key, pkg in sorted(packages.items()):
        if not key or pkg.get("dev"):
            continue
        folder = work / key
        licenses = sorted(
            p
            for p in folder.iterdir()
            if p.is_file() and p.name.lower().startswith(("licen", "copyright"))
        )
        if not licenses:
            raise ValueError(f"请核对前端许可文件 {key}")
        notices.append(
            f"{key.removeprefix('node_modules/')} {pkg['version']} ({pkg.get('license', '')})"
        )
        notices.extend(p.read_text("utf8").strip() for p in licenses)
    files = {"notices/frontend.txt": "\n\n".join(notices).encode("utf8")}
    for path in (work / "dist").rglob("*"):
        if path.is_file():
            name = path.relative_to(work)
            files["ui/" + name.as_posix()] = checked_file(work, name)
    return files


def validate(files, profile=DEFAULT_PROFILE, *, archive_sha=None):
    required = FIXED - excluded(profile)
    if "pyproject.toml" in files:
        version = tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]
        if tuple(map(int, version.split("."))) >= (0, 2, 2):
            required.add("DataLab.exe")
    if archive_sha in PRE_026_ARCHIVES:
        required.add("lab/examples.py")
    if archive_sha in PRE_020_ARCHIVES:
        required -= {
            "examples/README.md", "lab/inquiry.py", "lab/previews.py",
            "lab/retained.py", "lab/script_batches.py", "lab/sharing.py",
        }
    if archive_sha in PRE_DRAFT_ARCHIVES:
        required.remove("lab/drafts.py")
    missing = required - files.keys()
    if missing:
        raise ValueError(f"缺少发布文件 {sorted(missing)}")
    for name, data in files.items():
        if name == "LICENSE":
            if not data.decode("utf-8-sig").strip().startswith("MIT License") or SENSITIVE.search(
                data
            ):
                raise ValueError("请核对项目 LICENSE 内容")
            continue
        if name not in required and not ASSET.fullmatch(name):
            raise ValueError(f"发布目录含未授权文件 {name}")
        if name.startswith("examples/") and name.endswith(".zip"):
            if digest(data) != CASES[Path(name).stem]:
                raise ValueError(f"示例内容与审核版本不一致 {name}")
        elif name == "DataLab.exe":
            if not data.startswith(b"MZ"):
                raise ValueError("DataLab.exe 启动器无效")
        elif name == "tools/uv.exe":
            if digest(data) != UV_EXE_SHA:
                raise ValueError("uv 可执行文件校验失败")
        elif name.endswith(
            (".py", ".pyw", ".txt", ".md", ".js", ".css", ".html", ".toml", ".lock", ".cmd")
        ):
            if SENSITIVE.search(data):
                raise ValueError(f"检测到疑似凭据或开发者路径，请本地核实 {name}")
            if name.endswith((".py", ".pyw")):
                compile(data, name, "exec")
    index = files["ui/dist/index.html"].decode("utf8")
    assets = re.findall(r'(?:src|href)="\./(assets/[^"]+)"', index)
    if not any(n.endswith(".js") for n in assets) or not any(n.endswith(".css") for n in assets):
        raise ValueError("缺少打包后的应用入口")
    for asset in assets:
        if "ui/dist/" + asset not in files:
            raise ValueError(f"前端资源缺失 {asset}")


def make_zip(files, version, path, profile=DEFAULT_PROFILE):
    folder = install_directory(version, profile)
    validate(files, profile)
    hashes = {k: digest(v) for k, v in files.items()}
    manifest = json.dumps(
        {"version": version, "files": hashes, "examples": profile}, sort_keys=True, indent=2
    ).encode()
    with zipfile.ZipFile(path, "x") as bundle:
        for name, data in sorted({**files, "manifest.json": manifest}.items()):
            entry = zipfile.ZipInfo(f"{folder}/{name}", date_time=(2020, 1, 1, 0, 0, 0))
            entry.create_system = 3
            entry.external_attr = (stat.S_IFREG | 0o644) << 16
            method = zipfile.ZIP_STORED if name.endswith(".zip") else zipfile.ZIP_DEFLATED
            bundle.writestr(entry, data, compress_type=method, compresslevel=6)


def verify(path, expected, profile=None):
    with path.open("rb") as stream:
        actual = hashlib.file_digest(stream, "sha256").hexdigest()
    if actual != expected.lower():
        raise ValueError("发布包 SHA-256 校验失败")
    files = {}
    folder = None
    with zipfile.ZipFile(path) as bundle:
        names = set()
        if (
            len(bundle.infolist()) > 1000
            or sum(e.file_size for e in bundle.infolist()) > 200_000_000
        ):
            raise ValueError("发布包内容超出允许范围")
        for entry in bundle.infolist():
            name = entry.filename
            directory, sep, relative = name.partition("/")
            if folder is None:
                folder = directory
            if (
                not sep
                or directory != folder
                or name.casefold() in names
                or not stat.S_ISREG(entry.external_attr >> 16)
            ):
                raise ValueError("存在非法或重复路径")
            names.add(name.casefold())
            files[relative] = bundle.read(entry)
    try:
        manifest = json.loads(files.pop("manifest.json"))
    except (KeyError, UnicodeError, json.JSONDecodeError) as exc:
        raise ValueError("发布清单缺失或损坏") from exc
    if (
        not isinstance(manifest, dict)
        or manifest.keys() != {"version", "files", "examples"}
        or not isinstance(manifest["examples"], str)
        or not isinstance(manifest["files"], dict)
        or not isinstance(manifest["version"], str)
    ):
        raise ValueError("发布清单格式错误")
    if manifest["examples"] not in PROFILES or (profile and manifest["examples"] != profile):
        raise ValueError("清单的示例配置与预期不一致")
    if folder != install_directory(manifest["version"], manifest["examples"]):
        raise ValueError("安装目录与发布清单不一致")
    validate(files, manifest["examples"], archive_sha=actual)
    if manifest["files"] != {k: digest(v) for k, v in files.items()}:
        raise ValueError("清单与发布内容不一致")
    if manifest["version"] != tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]:
        raise ValueError("版本不一致")
    return manifest


def build(root, out, offline=False, profile=DEFAULT_PROFILE):
    files = source_files(root, profile)
    version = tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        raise ValueError("请核对发布版本")
    files.update(uv_files(root / ".local/release-cache", offline))
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        work = Path(tmp)
        (work / "uv.exe").write_bytes(files["tools/uv.exe"])
        files["DataLab.exe"] = windows_launcher(root, root / ".local/release-cache", work, offline)
        for folder in (root, root / "runtime"):
            subprocess.run(
                [str(work / "uv.exe"), "lock", "--check", "--offline", "--no-config"],
                cwd=folder,
                check=True,
                timeout=90,
            )
        files.update(frontend(root, work, offline))
        artifact = work / "release.zip"
        make_zip(files, version, artifact, profile)
        sha = digest(artifact.read_bytes())
        verify(artifact, sha, profile)
        target = out / f"DataLab-{version}-preview-{profile}-win-x64-arm64-{sha[:12]}.zip"
        if not target.exists():
            with target.open("xb") as dest, artifact.open("rb") as src:
                shutil.copyfileobj(src, dest)
        verify(target, sha, profile)
        sidecar = target.with_suffix(".zip.sha256")
        if not sidecar.exists():
            with sidecar.open("x", encoding="ascii", newline="\n") as f:
                f.write(f"{sha}  {target.name}\n")
        if sidecar.read_text("ascii").split() != [sha, target.name]:
            raise ValueError("校验文件内容不匹配")
    return target, sha


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--output", type=Path)
    cli.add_argument("--offline", action="store_true", help="use existing npm and uv caches")
    cli.add_argument(
        "--examples",
        choices=tuple(PROFILES),
        help="cc0 includes the two CC0 datasets (default). all is for internal review only",
    )
    cli.add_argument("--verify", type=Path, metavar="ZIP")
    cli.add_argument("--sha256", help="an independently received SHA-256")
    args = cli.parse_args()
    if args.verify:
        expected = (
            args.sha256 or args.verify.with_suffix(".zip.sha256").read_text("ascii").split()[0]
        )
        m = verify(args.verify, expected, args.examples)
        print(f"OK  DataLab {m['version']}  {m['examples']}  {len(m['files'])} files  {expected}")
    else:
        if os.name != "nt":
            cli.error("Windows x64 build required")
        profile = args.examples or DEFAULT_PROFILE
        if profile == "all":
            print("仅限内部验收。四示例版包含再分发权限待核对的数据，请勿外发。")
        out = args.output or (INTERNAL_OUT if profile == "all" else DEFAULT_OUT)
        path, sha = build(ROOT, out, args.offline, profile)
        print(path)
        print("SHA-256", sha)


if __name__ == "__main__":
    main()
