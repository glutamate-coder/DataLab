"""The public source archive is an explicit, self-contained and reproducible snapshot."""

import io
import json
import os
import stat
import subprocess
import sys
import tomllib
import zipfile

import pytest

from scripts import source_release as source


@pytest.fixture(scope="module")
def files():
    return source.collect()


def test_source_checkout_rebuilds_without_git_node_modules_or_private_examples(files, tmp_path):
    root = tmp_path / "独立解压 目录"
    name, blob = source.archive(files)
    version = tomllib.loads(files["pyproject.toml"].decode())["project"]["version"]
    assert name == f"DataLab-{version}-source"
    assert source.verify_bytes(blob, source.digest(blob)) == name
    assert blob == source.archive(dict(reversed(list(files.items()))))[1]
    with zipfile.ZipFile(io.BytesIO(blob)) as bundle:
        actual = {item.filename.removeprefix(name + "/") for item in bundle.infolist()}
        assert actual == source.REQUIRED | {source.MANIFEST}
        assert {item for item in actual if item.startswith("examples/")} == {
            "examples/README.md",
            "examples/penguins.zip",
            "examples/flights.zip",
        }
        assert not any(
            item.endswith((".exe", ".dll", ".png", ".jpg", ".sqlite", ".pyc")) for item in actual
        )
        manifest = json.loads(bundle.read(f"{name}/{source.MANIFEST}"))
        assert manifest["files"] == {item: source.digest(data) for item, data in files.items()}
        assert manifest["license"] == "MIT" and manifest["version"] == version
        bundle.extractall(root)
    clean = root / name
    # Simulate a Windows checkout with unrelated private files and unreviewed media.
    for item in (
        ".env",
        ".env.local",
        ".git/config",
        ".local/settings.json",
        "projects/restricted.csv",
        ".workbench/history.sqlite",
        "ui/.env",
        "ui/dist/index.html",
        "ui/node_modules/file.js",
        "tests/private.py",
        "scripts/own.py",
        "docs/customer.png",
        "runtime/.venv/python.exe",
        "examples/grunfeld.zip",
        "examples/bearing.zip",
        "docs/demo/unreviewed.gif",
        "examples/client.zip",
        "secret.pem",
    ):
        path = clean / item
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"must not be included")
    (clean / "README.md").write_bytes(files["README.md"].replace(b"\n", b"\r\n"))
    (clean / "Start DataLab.cmd").write_bytes(files["Start DataLab.cmd"].replace(b"\r\n", b"\n"))
    out = tmp_path / "output"
    result = subprocess.run(
        [sys.executable, "-I", "-B", "scripts/source_release.py", "build", "--out", str(out)],
        cwd=clean,
        check=True,
        capture_output=True,
        timeout=45,
    )
    archive = out / (name + ".zip")
    expected = source.digest(blob)
    assert archive.read_bytes() == blob
    assert expected.encode() in result.stdout
    assert (out / (name + ".zip.sha256")).read_text("ascii") == f"{expected}  {name}.zip\n"
    assert source.verify(archive, expected.upper()) == name
    with pytest.raises(ValueError, match="已存在"):
        source.build(clean, out)
    assert archive.read_bytes() == blob
    (clean / "lab/new_feature.py").write_bytes(b"pass")
    with pytest.raises(ValueError, match="未审核"):
        source.collect(clean)


@pytest.mark.parametrize(
    "sample",
    [
        b"sk-" + b"A" * 34,
        b"api_key=" + b"b" * 29,
        b"ghp_" + b"z" * 34,
        b"Authorization: Bearer " + b"q" * 23,
        b"-----BEGIN " + b"PRIVATE KEY-----",
        b"C:" + b"\\Users\\private-user\\workspace",
        b"C:" + b"\\\\Users\\\\private-user\\\\workspace",
        b"/" + b"home/private-user/project",
        b"https://user:pw" + b"@other.test",
        b"MZ\0\1",
    ],
)
def test_text_rejects_private_markers_without_echoing_values(files, sample):
    with pytest.raises(ValueError, match="README.md") as exc:
        source.validate({**files, "README.md": sample})
    assert sample.decode(errors="replace") not in str(exc.value)


def test_closed_members_and_versions(files):
    for invalid in (
        "../data",
        "my-secret.txt",
        "tests/test_local.py",
        "README.md:more",
        "examples/bearing.zip",
    ):
        with pytest.raises(ValueError, match="未经审核"):
            source.validate({**files, invalid: b"private"})
    with pytest.raises(ValueError, match="CC0"):
        source.validate({**files, "examples/flights.zip": files["examples/penguins.zip"]})
    for demo in source.DEMOS:
        assert f"]({demo})".encode() in files["README.md"]
        with pytest.raises(ValueError, match="动图"):
            source.validate({**files, demo: files[demo] + b"changed"})
    with pytest.raises(ValueError, match="MIT"):
        source.validate({**files, "LICENSE": b"Pending"})
    with pytest.raises(ValueError, match="LICENSE"):
        source.validate({k: v for k, v in files.items() if k != "LICENSE"})
    app = json.loads(files["ui/package.json"])
    app["version"] = "99.88.77"
    with pytest.raises(ValueError, match="版本"):
        source.validate({**files, "ui/package.json": json.dumps(app).encode()})
    with pytest.raises(ValueError, match="公开来源"):
        source.validate(
            {
                **files,
                "ui/package-lock.json": files["ui/package-lock.json"].replace(
                    b"https://registry.npmjs.org/", b"https://untrusted.test/", 1
                ),
            }
        )


def test_rejects_links_and_missing_license(tmp_path):
    with pytest.raises(ValueError, match="许可待确认"):
        source.read_input(tmp_path, "LICENSE")
    path = tmp_path / "owner.txt"
    path.write_text("unrelated data", encoding="utf8")
    os.link(path, tmp_path / "README.md")
    with pytest.raises(ValueError, match="链接"):
        source.read_input(tmp_path, "README.md")


def test_hash_metadata_and_unlisted_member_rejected(files):
    name, data = source.archive(files)
    with pytest.raises(ValueError, match="SHA-256"):
        source.verify_bytes(data, "1" * 64)
    mismatch = data.replace(b'"license": "MIT"', b'"license": "XYZ"', 1)
    assert mismatch != data
    with pytest.raises(ValueError):
        source.verify_bytes(mismatch, source.digest(mismatch))
    for member in ("../PRIVATE", r"bad\README.md", ".env", "README.md"):
        target = io.BytesIO(data)
        with zipfile.ZipFile(target, "a") as z:
            info = zipfile.ZipInfo(f"{name}/{member}")
            info.external_attr = (stat.S_IFLNK | 0o777) << 16
            if member == "README.md":
                with pytest.warns(UserWarning, match="Duplicate"):
                    z.writestr(info, b"private")
            else:
                z.writestr(info, b"private")
        invalid = target.getvalue()
        with pytest.raises(ValueError):
            source.verify_bytes(invalid, source.digest(invalid))
