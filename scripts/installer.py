"""Build a per-user DataLab installer from one verified two-example release ZIP."""

from __future__ import annotations

import argparse
import io
import os
import re
import shutil
import subprocess
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path, PureWindowsPath

if __package__:
    from . import release
else:
    import release

ROOT = Path(__file__).resolve().parents[1]
NSIS_URL = "https://downloads.sourceforge.net/project/nsis/NSIS%203/3.13/nsis-3.13.zip"
NSIS_SHA = "ba63dffc4410ee89193e1cb5a41989991bd77c61068da17e3156d136b7b0b3d8"


def compiler(cache: Path, work: Path, offline: bool) -> Path:
    """Only run the pinned portable compiler, extracted afresh into this build."""
    cache.mkdir(parents=True, exist_ok=True)
    path = cache / "nsis-3.13.zip"
    if path.exists():
        data = release.checked_file(cache, path.name)
    else:
        if offline:
            raise FileNotFoundError("缺少 NSIS 3.13 缓存，请先联网构建一次。")
        with urllib.request.urlopen(NSIS_URL, timeout=60) as response:
            data = response.read(4_000_000)
    if release.digest(data) != NSIS_SHA:
        raise ValueError("NSIS 3.13 编译器校验失败")
    if not path.exists():
        with path.open("xb") as stream:
            stream.write(data)
    with zipfile.ZipFile(io.BytesIO(data)) as bundle:
        bundle.extractall(work)
    return work / "nsis-3.13" / "Bin" / "makensis.exe"


def icon(path: Path):
    """Use the same three-bar mark as the desktop header at Windows icon sizes."""
    from PIL import Image, ImageDraw

    scale = 16
    image = Image.new("RGBA", (32 * scale, 32 * scale))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle((0, 0, image.width - 1, image.height - 1), 8.5 * scale, "#456b91")
    for x, top in [(8, 15), (16, 8), (24, 12)]:
        draw.rounded_rectangle(
            ((x - 1.7) * scale, (top - 1.7) * scale, (x + 1.7) * scale, 22.7 * scale),
            1.7 * scale,
            "white",
        )
    draw.ellipse((5.9 * scale, 6.9 * scale, 10.1 * scale, 11.1 * scale), "#ecf1f6")
    image.save(path, sizes=[(n, n) for n in (16, 24, 32, 48, 64, 128, 256)], bitmap_format="bmp")


def payload_names(manifest: dict) -> list[str]:
    files = manifest["files"]
    if manifest["examples"] != "cc0" or {
        name for name in files if name.startswith("examples/") and name.endswith(".zip")
    } != {"examples/penguins.zip", "examples/flights.zip"}:
        raise ValueError("安装包仅允许企鹅和航班两个公开示例。")
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", manifest["version"]):
        raise ValueError("发布版本号无效")
    if "LICENSE" not in files:
        raise ValueError("缺少 MIT LICENSE")
    # Never interpolate untrusted compiler commands, paths or wildcard patterns.
    names = sorted([*files, "manifest.json"])
    for name in names:
        parts = name.split("/")
        if any(
            not re.fullmatch(r"[\w.-][\w. -]*", part, re.ASCII)
            or part.endswith((".", " "))
            or PureWindowsPath(part).is_reserved()
            for part in parts
        ):
            raise ValueError("无效的安装器文件名")
    return names


def stage(work: Path, archive: Path, manifest: dict) -> dict:
    names = payload_names(manifest)
    version = manifest["version"]
    folder = release.install_directory(version, "cc0")
    payload = work / "payload"
    commands = []
    remove = []
    dirs = set()
    hashes = {}
    size = 0
    with zipfile.ZipFile(archive) as bundle:
        for name in names:
            data = bundle.read(f"{folder}/{name}")
            hashes[name] = release.digest(data)
            if name == "LICENSE":
                license_text = release.checked_file(ROOT, "LICENSE")
                if data.replace(b"\r\n", b"\n") != license_text.replace(b"\r\n", b"\n"):
                    raise ValueError("请核对安装包 MIT 许可证")
            target = payload / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            size += len(data)
            item = PureWindowsPath(name)
            dirs.update(parent for parent in item.parents if parent.parts)
            dest = "$INSTDIR" + (f"\\{item.parent}" if item.parent.parts else "")
            commands.extend([f'SetOutPath "{dest}"', f'File "payload\\{item}"'])
            remove.append(f'Delete "$INSTDIR\\{item}"')
    directories = [
        f'RMDir "$INSTDIR\\{d}"' for d in sorted(dirs, key=lambda d: (-len(d.parts), str(d)))
    ]
    for filename, lines in [
        ("metadata", [f"!define VERSION {version}", f"!define PAYLOAD_KB {(size + 1023) // 1024}"]),
        ("install", commands),
        ("remove", remove),
        ("directories", directories),
    ]:
        (work / f"{filename}.nsh").write_text("\n".join(lines) + "\n", "ascii")
    return hashes


def exercise(setup: Path, version: str, hashes: dict) -> None:
    """Exercise this exact EXE. Test mode redirects shortcuts and skips HKCU changes."""
    from win32com.client import Dispatch

    with tempfile.TemporaryDirectory(prefix="DataLab 测试 ") as temp:
        base = Path(temp).resolve()
        (base / "DataLab-installer.check").touch()
        home = base / "Programs" / "DataLab" / version
        link = base / "Start Menu" / f"DataLab {version}.lnk"
        env = dict(os.environ, TEMP=str(base), TMP=str(base), DATALAB_INSTALLER_CHECK="1")
        system = Path(os.environ["SystemRoot"]) / "System32"

        def run(*args, check=True):
            return subprocess.run(
                args, check=check, cwd=base, timeout=90, env=env,
                creationflags=subprocess.CREATE_NO_WINDOW,
            )

        def install():
            run(setup, "/S")
            if not link.is_file() or not (home / "Uninstall.exe").is_file():
                raise RuntimeError("未生成快捷方式或卸载程序")
            if home.resolve() != home or not home.is_relative_to(base):
                raise RuntimeError("安装路径异常")
            shortcut = Dispatch("WScript.Shell").CreateShortcut(str(link))
            if (
                Path(shortcut.TargetPath).resolve() != home / "Start DataLab.cmd"
                or Path(shortcut.WorkingDirectory).resolve() != home
                or shortcut.Arguments
            ):
                raise RuntimeError("开始菜单快捷方式未指向正确的启动器")
            installed = {
                p.relative_to(home).as_posix(): release.digest(p.read_bytes())
                for p in home.rglob("*")
                if p.is_file() and p != home / "Uninstall.exe"
            }
            if installed != hashes:
                raise RuntimeError("安装文件与发布 ZIP 不一致")

        def uninstall():
            run(home / "Uninstall.exe", "/S")
            # NSIS runs the uninstaller from a temporary copy.
            for _ in range(200):
                if not (home / "Uninstall.exe").exists() and not link.exists():
                    return
                time.sleep(0.1)
            raise RuntimeError("卸载未完成")

        install()
        subprocess.run(
            [system / "cmd.exe", "/d", "/c", "call", "Start DataLab.cmd", "--verify"],
            check=True, cwd=home, timeout=90, env=env, creationflags=subprocess.CREATE_NO_WINDOW,
        )
        uninstall()
        home.mkdir(exist_ok=True)
        install()
        personal = home / "personal.txt"
        personal.write_text("keep", "ascii")
        venv = home / ".venv" / "pyvenv.cfg"
        venv.parent.mkdir()
        venv.write_text("untouched", "ascii")
        uninstall()
        if run(setup, "/S", check=False).returncode == 0:
            raise RuntimeError("未阻止向非空目录写入")
        if (
            personal.read_text("ascii") != "keep"
            or venv.read_text("ascii") != "untouched"
            or any((home / name).exists() for name in hashes)
        ):
            raise RuntimeError("卸载未保留个人文件或未清理安装文件")
        saved = base / "retained"
        if home.resolve() != home or saved.resolve().parent != base:
            raise RuntimeError("临时测试目录已改变")
        home.rename(saved)
        install()
        uninstall()


def build(archive: Path, expected: str, output: Path, offline: bool = False):
    if os.name != "nt":
        raise OSError("请在 Windows x64 上构建")
    with tempfile.TemporaryDirectory(prefix="DataLab-setup-") as tmp:
        work = Path(tmp).resolve()
        # Verify a private copy to prevent changes to the input between verification and use.
        bundle = work / "input.zip"
        shutil.copyfile(archive, bundle)
        manifest = release.verify(bundle, expected, "cc0")
        version = manifest["version"]
        hashes = stage(work, bundle, manifest)
        icon(work / "DataLab.ico")
        (work / "installer.nsi").write_bytes(release.checked_file(ROOT, "scripts/installer.nsi"))
        exe = compiler(ROOT / ".local/release-cache", work, offline)
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("NSIS")}
        subprocess.run(
            [exe, "/V2", "/WX", "/NOCONFIG", "/INPUTCHARSET", "UTF8", "installer.nsi"],
            cwd=work, env=env, timeout=180, check=True,
        )
        setup = work / f"DataLab-{version}-Setup-win-x64.exe"
        sha = release.digest(setup.read_bytes())
        exercise(setup, version, hashes)
        print(f"OK  {len(hashes)} files + shortcut, launcher, reinstall, removal, preserved data")
        output.mkdir(parents=True, exist_ok=True)
        target = output / setup.name
        if not target.exists():
            with target.open("xb") as dest, setup.open("rb") as src:
                shutil.copyfileobj(src, dest)
        if release.digest(release.checked_file(output, target.name)) != sha:
            raise ValueError("同名安装包内容不同，请指定新的输出目录。")
        check = target.with_suffix(".exe.sha256")
        if not check.exists():
            with check.open("x", encoding="ascii", newline="\n") as stream:
                stream.write(f"{sha}  {target.name}\n")
        if check.read_text("ascii").split() != [sha, target.name]:
            raise ValueError("安装包校验文件内容不匹配")
        return target, sha


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="trusted DataLab two-example release ZIP")
    parser.add_argument("--sha256", required=True, help="expected SHA-256 of the ZIP")
    parser.add_argument("--output", type=Path)
    parser.add_argument("--offline", action="store_true", help="require local NSIS cache")
    args = parser.parse_args()
    path, sha = build(args.archive, args.sha256, args.output or args.archive.parent, args.offline)
    print(path)
    print("SHA-256", sha)
