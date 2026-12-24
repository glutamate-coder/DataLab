"""Create a deterministic DataLab source snapshot. No network or application imports."""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import stat
import tomllib
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_OUT = ROOT / ".local" / "source-releases"
MANIFEST = "SOURCE-MANIFEST.json"
MAX_BYTES = 128 * 1024 * 1024
MIT_SHA = "a98cce9b24efddf8ea26921791ee1cd21d97faa2d9365125569affdd2102c431"
# Binary inputs must match individually reviewed files, including README media.
EXAMPLES = {
    "examples/penguins.zip": "5ac778413cf1dfab9d4c4a83aadf993b908deb49c2b0ab0927f45bc3dea18577",
    "examples/flights.zip": "58b48354ef74bb988a7f35ef8d44a12cf5490d427aa9e479ad4eede486a2bee9",
}
DEMOS = {
    "docs/demo/history-tree.gif": "9730c3ee983bb9bf1ff6cfdc17dafca41b23c755de3b3cb980226a830ed03407",
    "docs/demo/editable-workflow.gif": "2c496f014f3fa08ec74f0e67c7cfc2910847f4ebe22331fd2ce02ed5069f954e",
}


def _names(directory, names, ext=""):
    return {f"{directory}/{name}{ext}" for name in names.split()}


# No directory walks, extensions, Git status, build outputs or media determine inclusion.
REQUIRED = frozenset(
    {
        ".gitignore",
        "LICENSE",
        "README.md",
        "CONTRIBUTING.md",
        "Start DataLab.cmd",
        "pyproject.toml",
        "uv.lock",
        "runtime/pyproject.toml",
        "runtime/uv.lock",
        "lab/worker.txt",
        "lab/probe_worker.txt",
        "scripts/start-release.cmd",
        "scripts/installer.nsi",
        "scripts/WindowsLauncher.cs",
        "examples/README.md",
        *EXAMPLES,
        *DEMOS,
        *_names(
            "docs",
            "guide source-release privacy windows-quickstart windows-release windows-installer preview-trial product-acceptance real-model-evaluation",
            ".md",
        ),
        *_names("scripts", "check_first_start check_release installer launch release source_release", ".py"),
        *_names(
            "lab",
            """
        __init__ adaptive agent artifacts capacity comparison context contracts dataio datasets
        desktop drafts explore history inquiry labels library operations paths previews probe project
        proposals purge recycle redraw retained retry runner sandbox script_batches sharing showcase tasks
    """,
            ".py",
        ),
        *_names(
            "ui",
            "index.html package.json package-lock.json postcss.config.cjs tailwind.config.cjs tsconfig.json vite.config.ts",
        ),
        "ui/src/i18n.ts",
        "ui/src/paths.ts",
        "ui/src/chartLayout.ts",
        "ui/src/layoutAudit.ts",
        "ui/src/layoutFixes.ts",
        "ui/src/plotReview.ts",
        "ui/src/barLabels.ts",
        "ui/src/style.css",
        *_names(
            "ui/src",
            """
        About analysis common DataPreview Drafts Exploration GettingStarted HistoryActions HistoryTree InputReview jobs LayoutStatus main PathCompare
        PathView PlanEditor ProjectFacts SaveDataset Showcase UsageNotice workspace
    """,
            ".tsx",
        ),
        *_names(
            "tests",
            """
        __init__ bundle_examples live_exploration live_real live_smoke native_smoke path_fixtures scenarios
        test_acceptance test_adaptive test_ai_contracts test_artifacts test_branching test_chart_repair test_comparison
        test_context test_dataio test_drafts test_exports test_history_labels test_input_budget
        test_input_privacy test_inquiries test_installer test_interactions test_language test_lineage test_local_probe test_migration
        test_model_only test_operations test_parallel test_paths test_probe_session test_proposals test_provider_settings test_publication
        test_purge test_recycle test_release_bundle test_result_contracts test_retained test_sandbox test_save_dataset
        test_script_batches test_script_retry test_selection test_showcase test_showcase_values test_source_release
        test_user_journeys test_workflow ui_adaptive ui_chart_layout ui_data ui_drafts ui_exploration ui_history ui_install ui_language ui_input_review ui_journeys ui_layout_repair
        ui_long_history ui_paths ui_provider ui_redraw_drafts ui_responsive ui_showcase ui_smoke ui_startup
    """,
            ".py",
        ),
    }
)
ALLOWED = REQUIRED

# Report only the reviewed relative path. Never echo text matched by these heuristics.
SENSITIVE = re.compile(
    r"""(?ix)
    (?:[a-z]:[\\/]+users[\\/]+|(?<![a-z0-9.])/(?:users|home)/[^/\s]+/)
    | [a-z]:[\\/]+[^\s"'<>]{0,100}[\\/]+AppData[\\/]+
    | -----BEGIN\s+(?:[A-Z0-9]+\s+)*PRIVATE\s+KEY-----
    | (?<![a-z\d_-])(?:sk-[a-z\d_-]{18,}|gh[pousr]_[a-z\d_]{24,}|github_pat_[a-z\d_]{20,}
        | AKIA[A-Z\d]{16}|AIza[A-Za-z\d_-]{35}|xox[baprs]-[A-Za-z\d-]{18,})
    | (?:api[_-]?key|access[_-]?token|client[_-]?secret|password|private[_-]?key|auth[_-]?token)
        ["']?\s*[:=]\s*["']?[\w.+/=-]{16,}
    | (?:authorization["']?\s*[:=]\s*["']?|^)\s*Bearer\s+[a-z\d_~+/=.-]{15,}
    | https?://[^/\s"'<>:@]+:[^/\s"'<>@]+@
    """,
    re.MULTILINE,
)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def read_input(root, name):
    if name not in ALLOWED:
        raise ValueError("未授权的源码文件")
    path = root / name
    if not path.is_file():
        if name == "LICENSE":
            raise ValueError("缺少 LICENSE，项目许可待确认。请恢复已审核的 MIT 许可。")
        raise ValueError(f"源码清单缺少文件 {name}")
    info = path.stat()
    if (
        not stat.S_ISREG(info.st_mode)
        or info.st_nlink != 1
        or path.resolve() != path
        or any(
            part.is_symlink() or part.is_junction()
            for part in (path, *path.parents)
            if part.is_relative_to(root)
        )
    ):
        raise ValueError(f"禁止包含链接、重解析点或非普通文件 {name}")
    if info.st_size > MAX_BYTES:
        raise ValueError(f"源码文件异常过大 {name}")
    data = path.read_bytes()
    if name not in EXAMPLES and name not in DEMOS:
        # The same Git checkout must reproduce the same bytes under either autocrlf policy.
        data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        if name.endswith(".cmd"):
            data = data.replace(b"\n", b"\r\n")
        text = data.decode("utf-8-sig", errors="replace").replace("\\", "/").casefold()
        if root.as_posix().casefold() in text:
            raise ValueError(f"源码包含本机工作路径 {name}")
    return data


def collect(root=ROOT):
    root = Path(root).resolve(strict=True)
    names = REQUIRED
    for directory, extensions in (
        ("lab", {".py", ".txt"}),
        ("ui/src", {".ts", ".tsx", ".css", ".js", ".jsx"}),
    ):
        for item in (root / directory).iterdir():
            if item.suffix in extensions and item.relative_to(root).as_posix() not in names:
                raise ValueError(f"{directory} 有未审核的新源码，请核对清单")
    files = {name: read_input(root, name) for name in sorted(names)}
    validate(files)
    return files


def _version(files):
    projects = {}
    for base in ("", "runtime/"):
        project = tomllib.loads(files[base + "pyproject.toml"].decode())["project"]
        projects[base] = project
        packages = tomllib.loads(files[base + "uv.lock"].decode())["package"]
        local = []
        for pkg in packages:
            if pkg["source"] == {"virtual": "."}:
                local.append((pkg["name"], pkg["version"]))
                continue
            if pkg["source"] != {"registry": "https://pypi.org/simple"}:
                raise ValueError(f"{base}uv.lock 包含未审核的源")
            for item in [pkg.get("sdist"), *pkg.get("wheels", [])]:
                if item and (
                    not item["url"].startswith("https://files.pythonhosted.org/")
                    or not re.fullmatch(r"sha256:[0-9a-f]{64}", item["hash"])
                ):
                    raise ValueError(f"{base}uv.lock 缺少公开来源或固定摘要")
        if local != [(project["name"], project["version"])]:
            raise ValueError(f"{base}uv.lock 版本不一致")
    version = projects[""]["version"]
    if not re.fullmatch(r"\d+\.\d+\.\d+", version, re.ASCII):
        raise ValueError("桌面版本号无效")
    if projects[""].get("license") != "MIT":
        raise ValueError("pyproject.toml 项目许可与 MIT 不一致")
    npm = json.loads(files["ui/package.json"])
    lock = json.loads(files["ui/package-lock.json"])
    if any(
        v.get("name") != "datalab-ui" or v.get("version") != version
        for v in (npm, lock, lock["packages"][""])
    ):
        raise ValueError("前端或锁文件版本与桌面项目不一致")
    for key, pkg in lock["packages"].items():
        if key and (
            not pkg.get("resolved", "").startswith("https://registry.npmjs.org/")
            or not re.fullmatch(r"sha512-[A-Za-z0-9+/]{86}==", pkg.get("integrity", ""))
        ):
            raise ValueError("前端锁文件缺少公开来源或固定摘要")
    return version


def validate(files):
    if files.keys() - ALLOWED:
        raise ValueError("包含未经审核的文件")
    missing = REQUIRED - files.keys()
    if missing:
        raise ValueError(f"缺少源码清单文件 {sorted(missing)}")
    if sum(map(len, files.values())) > MAX_BYTES:
        raise ValueError("源码包超出审核范围")
    for name, data in files.items():
        if name in EXAMPLES:
            if digest(data) != EXAMPLES[name]:
                raise ValueError(f"示例与已审核的 CC0 文件不符 {name}")
            continue
        if name in DEMOS:
            if digest(data) != DEMOS[name]:
                raise ValueError(f"动图与已审核的演示不符 {name}")
            continue
        try:
            text = data.decode("utf-8-sig")
        except UnicodeError:
            raise ValueError(f"源码不是 UTF-8 文本 {name}") from None
        if "\0" in text or any(ord(c) < 32 and c not in "\t\r\n" for c in text):
            raise ValueError(f"源码含非文本内容 {name}")
        if SENSITIVE.search(text):
            raise ValueError(f"疑似本机用户路径或凭据，请在本机检查 {name}")
        if name.endswith(".py"):
            try:
                compile(text, name, "exec")
            except SyntaxError:
                raise ValueError(f"Python 语法错误 {name}") from None
    if digest(files["LICENSE"]) != MIT_SHA:
        raise ValueError("LICENSE 与已审核的 MIT 许可不一致")
    try:
        return _version(files)
    except (
        KeyError,
        AttributeError,
        TypeError,
        UnicodeError,
        json.JSONDecodeError,
        tomllib.TOMLDecodeError,
    ):
        raise ValueError("项目配置或依赖锁格式无效") from None


def archive(files):
    version = validate(files)
    folder = f"DataLab-{version}-source"
    summary = {
        "format": 1,
        "version": version,
        "license": "MIT",
        "examples": "cc0",
        "files": {name: digest(data) for name, data in files.items()},
    }
    manifest = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode()
    result = io.BytesIO()
    with zipfile.ZipFile(result, "w", allowZip64=False) as bundle:
        for name, data in sorted({**files, MANIFEST: manifest}.items()):
            item = zipfile.ZipInfo(f"{folder}/{name}", date_time=(2020, 1, 1, 0, 0, 0))
            item.create_system = 3
            item.external_attr = (stat.S_IFREG | 0o644) << 16
            # Store bytes verbatim to avoid differences between zlib versions.
            bundle.writestr(item, data, compress_type=zipfile.ZIP_STORED)
    return folder, result.getvalue()


def verify_bytes(data, expected):
    if not re.fullmatch("[0-9a-fA-F]{64}", expected) or digest(data) != expected.lower():
        raise ValueError("源码包 SHA-256 与指定值不符")
    files = {}
    seen = set()
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as bundle:
            members = bundle.infolist()
            if (
                len(members) > len(ALLOWED) + 1
                or sum(e.file_size for e in members) > MAX_BYTES
                or bundle.comment
            ):
                raise ValueError("源码包结构异常")
            for item in members:
                folder, _, name = item.filename.partition("/")
                if (
                    item.orig_filename != item.filename
                    or not re.fullmatch(r"DataLab-[0-9]+\.[0-9]+\.[0-9]+-source", folder)
                    or name not in ALLOWED | {MANIFEST}
                    or name in seen
                    or not stat.S_ISREG(item.external_attr >> 16)
                    or item.compress_type != zipfile.ZIP_STORED
                    or item.flag_bits & 1
                ):
                    raise ValueError("包含无效、重复或未经审核的成员")
                seen.add(name)
                if name != MANIFEST:
                    files[name] = bundle.read(item)
    except (zipfile.BadZipFile, UnicodeError, EOFError):
        raise ValueError("源码包损坏") from None
    # Exact reconstruction checks the manifest, order, all headers and any trailing data.
    folder, canonical = archive(files)
    if canonical != data:
        raise ValueError("清单、目录或 ZIP 结构不符合可重建格式")
    return folder


def verify(path, expected):
    path = Path(path)
    if path.stat().st_size > MAX_BYTES:
        raise ValueError("源码包超出审核范围")
    return verify_bytes(path.read_bytes(), expected.strip())


def build(root=ROOT, out=DEFAULT_OUT):
    folder, data = archive(collect(root))
    sha = digest(data)
    verify_bytes(data, sha)
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    path = out / (folder + ".zip")
    sidecar = out / (path.name + ".sha256")
    if os.path.lexists(sidecar) or os.path.lexists(path):
        raise ValueError("同名源码包或摘要已存在，请指定新的输出目录")
    with path.open("xb") as dest:
        dest.write(data)
    try:
        verify(path, sha)
        with sidecar.open("x", encoding="ascii", newline="\n") as dest:
            dest.write(f"{sha}  {path.name}\n")
    except (ValueError, OSError):
        path.unlink(missing_ok=True)
        raise
    return path, sha


def main():
    parser = argparse.ArgumentParser(description="本地源码包审查与构建，不上传任何文件。")
    modes = parser.add_subparsers(dest="mode", required=True)
    modes.add_parser("check", help="在内存中检查源码和可重建性")
    create = modes.add_parser("build", help="写入源码包与 SHA-256 摘要")
    create.add_argument("--out", type=Path, default=DEFAULT_OUT)
    inspect = modes.add_parser("verify", help="使用可信 SHA-256 核验本版源码包")
    inspect.add_argument("path", type=Path)
    inspect.add_argument("--sha256", required=True)
    args = parser.parse_args()
    try:
        if args.mode == "check":
            files = collect()
            folder, data = archive(files)
            verify_bytes(data, digest(data))
            print(f"{folder} 自检通过，{len(files)} 个输入文件，未写入发布包。")
        elif args.mode == "verify":
            print(verify(args.path, args.sha256) + " 校验通过")
        else:
            path, sha = build(out=args.out)
            print(f"{sha}  {path.name}")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"源码审查未通过。{exc}\n")


if __name__ == "__main__":
    main()
