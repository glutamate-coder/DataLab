"""Local input catalogue, safe reader adapters and read-only previews."""

from __future__ import annotations

import hashlib
import json
import math
import os
from pathlib import Path

import numpy as np
import pandas as pd

GROUPS = {
    "表格": "csv tsv xlsx xls xlsm parquet sav zsav dta feather",
    "记录": "json jsonl ndjson log",
    "数组": "mat h5 hdf hdf5 npy npz nc",
    "文本": "txt md docx pptx pdf",
    "图像": "png jpg jpeg bmp tif tiff webp",
    "音频": "wav mp3 flac ogg",
    "视频": "mp4 avi mov mkv webm",
    "空间": "geojson shp gpx",
    "网络": "graphml gml edges edgelist",
}
KINDS = {"." + x: k for k, s in GROUPS.items() for x in s.split()}
SKIP = {"node_modules", "分析结果", "__pycache__", "dist", "venv", "env", "$RECYCLE.BIN"}


def guard(root, name):
    p = root / name
    if not p.resolve().is_relative_to(root.resolve()) or any(
        v.is_symlink() or v.is_junction() for v in (p, *p.parents) if v.is_relative_to(root)
    ):
        raise ValueError("路径必须位于项目目录，不能使用链接")
    return p


def sha(p):
    with p.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def catalog(root):
    items = []
    for folder, dirs, names in os.walk(root):
        dirs[:] = sorted(
            d
            for d in dirs
            if d not in SKIP
            and not d.startswith(".")
            and not (Path(folder) / d).is_junction()
            and not (Path(folder) / d).is_symlink()
        )
        for name in sorted(names):
            p = Path(folder) / name
            kind = KINDS.get(p.suffix.lower())
            if not kind or name.startswith(("~$", ".")) or p.is_symlink():
                continue
            stat = p.stat()
            items.append(
                dict(
                    path=p.relative_to(root).as_posix(),
                    kind=kind,
                    size=stat.st_size,
                    mtime=stat.st_mtime_ns // 1000000,
                )
            )
    return sorted(items, key=lambda x: x["kind"] == "文本")


def decoded(p, limit=None):
    import codecs

    with p.open("rb") as f:
        raw = f.read(limit)
    partial = limit is not None and p.stat().st_size > len(raw)
    if raw.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return codecs.getincrementaldecoder("utf-16")(errors="replace").decode(raw)
    for enc in ("utf-8-sig", "gb18030", "utf-16"):
        try:
            return codecs.getincrementaldecoder(enc)().decode(raw, final=not partial)
        except UnicodeError:
            pass
    from charset_normalizer import from_bytes

    return str(from_bytes(raw).best() or "")


def document(p):
    if p.suffix.lower() == ".pptx":
        from .library import slides

        return "\n".join(
            f"{label}\n{body}" + ("\n[包含图片]" if pics else "") for label, body, pics in slides(p)
        )
    if p.suffix.lower() == ".docx":
        from docx import Document

        doc = Document(p)
        return "\n".join(
            [t.text for t in doc.paragraphs]
            + ["\t".join(c.text for c in r.cells) for table in doc.tables for r in table.rows]
        )
    if p.suffix.lower() == ".pdf":
        from pypdf import PdfReader

        txt = "\n".join(x.extract_text() or "" for x in PdfReader(p).pages)
        if not txt.strip():
            raise ValueError("PDF 未找到文字层，请手动粘贴研究说明")
        return txt
    return decoded(p)


def hdf(p):
    import h5py

    return h5py.is_hdf5(p)


def members(p):
    ext = p.suffix.lower()
    if ext in (".xls", ".xlsx", ".xlsm"):
        with pd.ExcelFile(p) as book:
            return book.sheet_names
    if ext == ".npz":
        with np.load(p, allow_pickle=False) as z:
            return z.files
    if ext == ".mat" and not hdf(p):
        from scipy.io import whosmat

        return [n for n, shape, t in whosmat(p)]
    if ext in (".mat", ".hdf", ".hdf5", ".h5", ".nc"):
        if not hdf(p) and ext == ".nc":
            from scipy.io import netcdf_file

            with netcdf_file(p, mmap=True) as f:
                return list(f.variables)
        import h5py

        keys = []
        with h5py.File(p, "r") as f:
            f.visititems(
                lambda name, obj: (
                    keys.append(name)
                    if isinstance(obj, h5py.Dataset) and not name.startswith("#")
                    else None
                )
            )
        return keys
    return [""]


# Bound local previews separately from the original files supplied to analysis scripts.
ARRAY_ELEMENTS = 4_000_000
ARRAY_BYTES = 32 * 1024 * 1024
PREVIEW_ROWS = 250_000
PREVIEW_COLUMNS = 512
PREVIEW_CELLS = 1_000_000


def npz_header(p, key):
    """Read the selected NPY header without decompressing the array."""
    from zipfile import ZipFile

    with ZipFile(p) as archive, archive.open(key + ".npy") as stream:
        version = np.lib.format.read_magic(stream)
        if version == (1, 0):
            return np.lib.format.read_array_header_1_0(stream)
        if version == (2, 0):
            return np.lib.format.read_array_header_2_0(stream)
        # Unicode structured arrays use v3, for which NumPy has no public header reader.
        return None


def array_meta(p, key):
    """Read structural metadata. Never expand tensor values into the prompt."""
    ext = p.suffix.lower()
    variables = []
    meta = {"container": ext[1:], "preview_only": True}
    if ext in (".mat", ".hdf", ".hdf5", ".h5", ".nc") and hdf(p):
        import h5py

        meta["container"] = "MAT/HDF5" if ext == ".mat" else "HDF5"
        meta["axes"] = "h5py 存储顺序，MATLAB 逻辑轴顺序需核实"
        with h5py.File(p, "r") as file:

            def describe(name, obj):
                if isinstance(obj, h5py.Dataset) and not name.startswith("#"):
                    variables.append(
                        dict(name=name, shape=list(obj.shape or ()), dtype=str(obj.dtype))
                    )

            file.visititems(describe)
            ds = file[key]
            if (
                ds.is_virtual
                or ds.external
                or ds.dtype.hasobject
                and not h5py.check_string_dtype(ds.dtype)
            ):
                meta["skip_preview"] = "引用、虚拟或外部数据集仅展示结构，需核对实际数据集。"
            elif ds.nbytes > ARRAY_BYTES or (ds.dtype.hasobject and p.stat().st_size > ARRAY_BYTES):
                meta["skip_preview"] = "大数组仅展示结构，分析时请在本地分块读取。"
    elif ext == ".mat":
        from scipy.io import whosmat

        meta["container"] = "MAT/scipy"
        for name, shape, dtype in whosmat(p):
            variables.append(dict(name=name, shape=list(shape), dtype=dtype))
            if name == key and (
                math.prod(shape) > ARRAY_ELEMENTS
                or (dtype in ("cell", "struct") and p.stat().st_size > ARRAY_BYTES)
            ):
                meta["skip_preview"] = "大变量仅展示结构，经典 MAT 加载单个变量需要足够内存。"
    elif ext in (".npy", ".npz", ".nc"):
        if ext == ".npz":
            header = npz_header(p, key)
            if header is None:
                meta["skip_preview"] = "此版本的 NPZ 仅显示变量名称，请在本地读取原数组。"
                return meta
            shape, _, dtype = header
        elif ext == ".npy":
            a = np.load(p, mmap_mode="r", allow_pickle=False)
            shape, dtype = a.shape, a.dtype
        else:
            from scipy.io import netcdf_file

            with netcdf_file(p, mmap=True) as f:
                shape, dtype = f.variables[key].shape, f.variables[key].data.dtype
        if dtype.hasobject:
            raise ValueError("不支持需要反序列化 Python 对象的数组。")
        meta.update(shape=list(shape), dtype=str(dtype))
        if math.prod(shape) * dtype.itemsize > ARRAY_BYTES:
            meta["skip_preview"] = "大数组仅展示结构，分析时请在本地读取原数组。"
    if variables:
        variables.sort(key=lambda v: v["name"] != key)
        meta.update(
            variables=variables[:32],
            variable_count=len(variables),
            shape=variables[0]["shape"],
            dtype=variables[0]["dtype"],
        )
        if len(variables) > 32:
            meta["catalog_note"] = "仅列出所选变量和部分其他变量，文件中还有更多变量。"
    if math.prod(meta.get("shape", ())) > ARRAY_ELEMENTS:
        meta.setdefault("skip_preview", "大数组仅展示结构，分析时请在本地读取原数组。")
    return meta


def array(p, key):
    ext = p.suffix.lower()
    if ext == ".npy":
        return np.load(p, mmap_mode="r", allow_pickle=False)
    if ext == ".npz":
        with np.load(p, allow_pickle=False) as z:
            return z[key]
    if ext == ".mat" and not hdf(p):
        from scipy.io import loadmat, whosmat

        kind = next(t for n, _, t in whosmat(p) if n == key)
        return loadmat(p, variable_names=[key], simplify_cells=kind in ("cell", "struct"))[key]
    if ext == ".nc" and not hdf(p):
        from scipy.io import netcdf_file

        with netcdf_file(p, mmap=True) as f:
            return f.variables[key].data.copy()
    import h5py

    with h5py.File(p, "r") as f:
        dataset = f[key]
        if (
            dataset.is_virtual
            or dataset.external
            or dataset.dtype.hasobject
            and not h5py.check_string_dtype(dataset.dtype)
        ):
            raise ValueError("预览不支持外部存储、虚拟数据集或对象引用，请选择数值数组。")
        if dataset.nbytes > ARRAY_BYTES:
            raise ValueError("数组较大，请在分析脚本中分块读取")
        return dataset[()]


def preview_extent(rows, columns, meta):
    width = min(columns, PREVIEW_COLUMNS)
    height = min(rows, PREVIEW_ROWS, PREVIEW_CELLS // max(1, width))
    if (height, width) != (rows, columns):
        meta["note"] = (
            meta.get("note", "")
            + f" 表格仅预览前 {height:,} 行、前 {width:,} 列。分析脚本可读取原始文件。"
        ).strip()
    return height, width


def validate_frame(df):
    if not isinstance(df, pd.DataFrame):
        raise ValueError("文件未包含可读取的二维数据")
    names, used = [], set()
    for k in df.columns:
        base = str(k) or "字段"
        name = base
        i = 2
        while name in used:
            name = f"{base}_{i}"
            i += 1
        names.append(name)
        used.add(name)
    df.columns = names
    for name in names:
        if df[name].dtype == "object":
            df[name] = df[name].map(
                lambda v: str(v) if isinstance(v, (list, dict, tuple, bytes, np.ndarray)) else v
            )
        if pd.api.types.is_complex_dtype(df[name]):
            df[name] = df[name].astype(str)
    return df


def read(p, key=""):
    from io import StringIO

    ext = p.suffix.lower()
    kind = KINDS[ext]
    meta = {}
    if kind == "文本":
        txt = document(p)
        meta["text"] = txt[:40000]
        df = pd.DataFrame({"文本": txt.splitlines()})
    elif ext in (".csv", ".tsv"):
        try:
            df = pd.read_csv(
                p, sep="\t" if ext == ".tsv" else ",", encoding="utf-8-sig", low_memory=False
            )
        except UnicodeDecodeError:
            df = pd.read_csv(StringIO(decoded(p)), sep="\t" if ext == ".tsv" else ",")
    elif ext in (".xls", ".xlsx", ".xlsm"):
        df = pd.read_excel(p, sheet_name=key or 0)
    elif ext == ".parquet":
        df = pd.read_parquet(p, engine="pyarrow")
    elif ext == ".feather":
        df = pd.read_feather(p)
    elif ext in (".sav", ".zsav"):
        df = pd.read_spss(p, convert_categoricals=False)
    elif ext == ".dta":
        df = pd.read_stata(p)
    elif ext == ".log":
        df = pd.DataFrame({"事件": decoded(p).splitlines()})
    elif ext in (".jsonl", ".ndjson"):
        df = pd.read_json(p, lines=True)
    elif ext in (".json", ".geojson"):
        obj = json.loads(decoded(p))
        if isinstance(obj, dict) and "features" in obj:
            obj = obj["features"]
        if isinstance(obj, dict) and obj and all(isinstance(v, list) for v in obj.values()):
            df = pd.DataFrame(obj)
        else:
            df = (
                pd.json_normalize(obj)
                if isinstance(obj, dict) or (obj and isinstance(obj[0], dict))
                else pd.DataFrame(obj)
            )
    elif kind == "数组":
        meta.update(array_meta(p, key))
        if meta.get("skip_preview"):
            meta["note"] = meta["skip_preview"]
            return pd.DataFrame(), meta
        a = array(p, key)
        if isinstance(a, dict) or (isinstance(a, list) and a and isinstance(a[0], dict)):
            items = [a] if isinstance(a, dict) else a
            meta["note"] = "结构体字段预览。字段内容需在本地读取。"
            # Use the first object's fields to bound normalization of arrays of structs.
            width = len(pd.json_normalize(items[0]).columns)
            height, count = preview_extent(len(items), width, meta)
            df = pd.json_normalize(items[:height]).iloc[:, :count].copy()
            meta["fields"] = list(df.columns[:32])
        else:
            from scipy.sparse import issparse

            if issparse(a):
                meta.update(shape=list(a.shape), note="稀疏矩阵仅预览局部，分析时读取原矩阵。")
                a = a[:100, :100].toarray()
            try:
                a = np.asarray(a)
            except ValueError:
                a = np.asarray(a, dtype=object)
            meta.setdefault("shape", list(a.shape))
            meta.setdefault("dtype", str(a.dtype))
            # whosmat reports the MATLAB storage class (e.g. double) even
            # for complex signals. Preserve the information once read.
            if ext == ".mat" and np.iscomplexobj(a):
                meta["dtype"] = str(a.dtype)
                meta["variables"][0]["dtype"] = str(a.dtype)
            if a.dtype.names:
                height, width = preview_extent(a.size, len(a.dtype.names), meta)
                names = list(a.dtype.names[:width])
                df = pd.DataFrame.from_records(a.ravel()[:height][names])
            else:
                n = a.shape[0] if a.ndim else 1
                width = math.prod(a.shape[1:])
                meta.setdefault("note", "沿首轴展开，后续轴按 C 顺序排列。脚本可直接读取原数组。")
                height, count = preview_extent(n, width, meta)
                b = a.reshape(n, width)[:height, :count]
                df = pd.DataFrame(b, columns=[f"x{i}" for i in range(b.shape[1])])
    elif kind == "图像":
        from PIL import Image

        with Image.open(p) as im:
            meta.update(
                shape=[im.height, im.width],
                mode=im.mode,
                note="表格显示缩略图的像素值，原文件可供脚本使用。",
            )
            im.thumbnail((160, 160))
            df = pd.DataFrame(np.asarray(im.convert("RGB")).reshape(-1, 3), columns=["R", "G", "B"])
    elif kind == "音频":
        import soundfile

        with soundfile.SoundFile(p) as f:
            meta.update(
                frames=len(f),
                sampleRate=f.samplerate,
                channels=f.channels,
                note="表格预览前 60 秒的波形。",
            )
            df = pd.DataFrame(f.read(f.samplerate * 60, always_2d=True))
    elif kind == "视频":
        import av

        with av.open(str(p), options={"protocol_whitelist": "file"}) as v:
            if not v.streams.video:
                raise ValueError("文件不包含可读取的视频画面，请检查文件或改用音频输入。")
            s = v.streams.video[0]
            df = pd.DataFrame(
                [
                    dict(
                        width=s.codec_context.width,
                        height=s.codec_context.height,
                        frames=s.frames,
                        fps=float(s.average_rate or 0),
                        duration=(v.duration or 0) / av.time_base,
                        codec=s.codec_context.name,
                    )
                ]
            )
            meta.update(
                width=s.codec_context.width,
                height=s.codec_context.height,
                fps=float(s.average_rate) if s.average_rate else None,
                note="预览媒体参数，分析时可读取视频帧。",
            )
    elif ext == ".shp":
        import shapefile

        with shapefile.Reader(str(p)) as f:
            df = pd.DataFrame(
                [
                    dict(**s.record.as_dict(), coordinates=str(s.shape.points))
                    for s in f.iterShapeRecords()
                ]
            )
    elif ext == ".gpx":
        from defusedxml import ElementTree

        df = pd.DataFrame(
            [dict(n.attrib) for n in ElementTree.parse(p).iter() if "lat" in n.attrib]
        )
    elif kind == "网络":
        import networkx as nx

        if ext == ".graphml":
            from defusedxml import ElementTree

            xml = ElementTree.parse(p)
            graph = nx.parse_graphml(ElementTree.tostring(xml.getroot()).decode())
        else:
            graph = nx.read_gml(p) if ext == ".gml" else nx.read_edgelist(p, data=False)
        meta.update(nodes=graph.number_of_nodes(), edges=graph.number_of_edges())
        df = nx.to_pandas_edgelist(graph)
    else:
        raise ValueError("暂不支持此格式")
    return validate_frame(df), meta


def records(df, n=100):
    return json.loads(
        df.head(n).to_json(
            orient="records", date_format="iso", force_ascii=False, default_handler=str
        )
    )


def profile(df, meta, offset=0, limit=100):
    cols = []
    for name in df:
        s = df[name]
        numeric = pd.api.types.is_numeric_dtype(s) and not pd.api.types.is_bool_dtype(s)
        v = s.dropna()
        stats = {}
        if numeric and len(v):
            x = v.astype(float).to_numpy()
            x = x[np.isfinite(x)]
            if len(x):
                for k, a in [
                    ("min", x.min()),
                    ("max", x.max()),
                    ("mean", x.mean()),
                    ("median", np.median(x)),
                ]:
                    if np.isfinite(a):
                        stats[k] = float(a)
                counts, edges = np.histogram(x, bins=min(12, len(x)))
                bars = [[f"{a:.4g} – {b:.4g}", int(c)] for a, b, c in zip(edges, edges[1:], counts)]
            else:
                bars = []
        else:
            bars = [[str(k)[:100], int(c)] for k, c in v.value_counts().head(10).items()]
        cols.append(
            dict(
                name=name,
                type=str(s.dtype),
                numeric=numeric,
                missing=int(s.isna().sum()),
                unique=int(s.nunique()),
                bars=bars,
                **stats,
            )
        )
    return dict(
        rows=len(df),
        columns=cols,
        duplicates=int(df.duplicated().sum()) if len(cols) else 0,
        sample=records(df.iloc[offset:], limit),
        offset=offset,
        meta=meta,
    )


def preview(df, steps):
    for step in steps:
        p = step.get("preview") or {}
        op = p.get("op")
        if op == "identity":
            continue
        if op == "eq":
            df = df[df[p["field"]].astype(str) == str(p["value"])]
        elif op == "range":
            df = df[df[p["field"]].between(p["min"], p["max"])]
        elif op == "dropna":
            df = df.dropna(subset=p.get("fields") or None)
        elif op == "pivot":
            levels = p.get("levels") or []
            agg = p.get("aggregation")
            if len(levels) != 2 or agg not in ("mean", "median"):
                return {"unavailable": True}
            wide = df.pivot_table(
                index=p["index"], columns=p["columns"], values=p["field"], aggfunc=agg
            )
            if not all(label in wide for label in levels):
                return {"unavailable": True}
            wide = wide[levels].dropna().reset_index()
            if p.get("difference"):
                wide[p["difference"]] = wide[levels[1]] - wide[levels[0]]
            if p.get("row_count"):
                wide[p["row_count"]] = len(df)
            df = wide
        elif p.get("paired"):
            return {"unavailable": True}
        elif op in ("mean", "median", "sum", "count"):
            df = df.groupby(p["group"], observed=True)[p["field"]].agg(op).reset_index()
        else:
            return {"unavailable": True}
    return {"rows": len(df), "sample": records(df, 8)}


def preview_at(df, steps):
    if not steps:
        return {"before": records(df, 8), "unavailable": True}
    before = preview(df, steps[:-1])
    if before.get("unavailable"):
        return {"before": [], "unavailable": True}
    return {"before": before["sample"], **preview(df, steps)}
