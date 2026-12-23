"""User-directed, non-overwriting copies of complete step outputs."""

import shutil
import uuid

from . import artifacts, runner
from . import dataio as io


def save_dataset(project, ref, target, format):
    if format not in ("parquet", "csv", "xlsx"):
        raise ValueError("请选择 Parquet、CSV 或 Excel")
    target = target.with_suffix("." + format)
    if target.exists() or target.is_symlink():
        raise ValueError("文件已存在，请选择新的文件名")
    if any(d.is_symlink() or d.is_junction() for d in target.parents):
        raise ValueError("请使用普通文件夹")
    inside = target.resolve().is_relative_to(project.root)
    if inside:
        target = io.guard(project.root, target)
        rel = target.relative_to(project.root)
        if any(s.startswith(".") or s.lower() in {x.lower() for x in io.SKIP} for s in rel.parts):
            raise ValueError("请选择项目的数据目录，不能写入内部档案")
    tmp = target.with_name("." + uuid.uuid4().hex + "." + format)
    meta = artifacts.port(project, ref)
    try:
        if format == "parquet":
            shutil.copyfile(artifacts.file_for(project, ref), tmp)
            if io.sha(tmp) != meta["sha"]:
                raise ValueError("输出文件校验失败")
        else:
            df = runner.safe_csv(artifacts.frame(project, ref))
            if format == "xlsx":
                if len(df) >= 1048576 or len(df.columns) > 16384:
                    raise ValueError("超出 Excel 容量，建议使用 Parquet")
                df.to_excel(tmp, index=False)
            else:
                df.to_csv(tmp, index=False, encoding="utf-8-sig")
        # On Windows rename fails if the destination appears while writing.
        sha = io.sha(tmp)
        tmp.rename(target)
    finally:
        tmp.unlink(missing_ok=True)
    saved = dict(
        path=rel.as_posix() if inside else str(target),
        ref=ref,
        sha=sha,
        lossless=format == "parquet",
        rows=meta["rows"],
        columns=meta["columns"],
        inside=inside,
    )
    if inside:
        with project.lock:
            project.info["paths"]["saved"][saved["path"]] = saved
            project.info["known"][saved["path"]] = sha
            project.refresh()
            project.persist()
    return saved
