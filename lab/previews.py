"""Bounded previews for the Data tab. Never add these payloads to model context."""

from __future__ import annotations

import base64
from io import BytesIO
from zipfile import ZipFile

import numpy as np

from . import dataio as io
from .library import sections

DOCUMENT_BYTES = 32 * 1024 * 1024


def inspect(path, key=None, indices=None):
    ext = path.suffix.lower()
    kind = io.KINDS[ext]
    if kind == "数组":
        members = io.members(path)
        if not members:
            raise ValueError("文件中没有可读取的数据集")
        key = key or members[0]
        if key not in members:
            raise ValueError("数据集发生变化，请重新选择")
        meta = io.array_meta(path, key)
        preview = _tensor(path, key, meta, indices)
        return dict(key=key, members=members, meta=meta, preview=preview)
    if kind == "文本" or ext == ".log":
        preview = _text(path, ext)
    elif kind == "图像":
        from PIL import Image

        with Image.open(path, formats=("PNG", "JPEG", "BMP", "TIFF", "WEBP")) as image:
            preview = dict(kind="image", width=image.width, height=image.height, mode=image.mode)
            if image.width * image.height <= 32_000_000:
                preview["url"] = _thumbnail(image)
    elif kind == "音频":
        import soundfile

        with soundfile.SoundFile(path) as stream:
            rate, channels = stream.samplerate, stream.channels
            count = min(rate * 30, io.PREVIEW_CELLS // channels)
            data = stream.read(count, dtype="float32", always_2d=True)
            preview = dict(
                kind="audio",
                rate=rate,
                channels=channels,
                frames=len(stream),
                count=len(data),
                waves=[_wave(values) for values in data[:, :8].T],
            )
    elif kind == "视频":
        preview = _video(path)
    else:
        return None  # Preserve pagination and field statistics for tabular data.
    return dict(key="", members=[""], meta={}, preview=preview)


def _text(path, ext):
    limit = 40_000
    if ext in (".md", ".log", ".txt"):
        body = io.decoded(path, limit * 4)
        partial = path.stat().st_size > limit * 4 or len(body) > limit
        return dict(kind="text", text=body[:limit], partial=partial)
    if path.stat().st_size > DOCUMENT_BYTES:
        return dict(kind="text", limited=True)
    if ext in (".docx", ".pptx"):
        with ZipFile(path) as archive:
            if sum(item.file_size for item in archive.infolist()) > 2 * DOCUMENT_BYTES:
                return dict(kind="text", limited=True)
    parts = []
    for index, (label, text, _) in enumerate(sections(path)):
        if index >= 500 or limit <= 0:
            return dict(kind="text", text="\n\n".join(parts), partial=True)
        if text.strip():
            body = text if ext == ".docx" else f"{label}\n{text}"
            parts.append(body[:limit])
            limit -= len(body) + 2
    return dict(kind="text", text="\n\n".join(parts), partial=limit < 0)


def _thumbnail(image):
    from PIL import ImageOps

    image.thumbnail((800, 520))
    out = BytesIO()
    ImageOps.exif_transpose(image).convert("RGBA").save(out, "PNG")
    return "data:image/png;base64," + base64.b64encode(out.getvalue()).decode("ascii")


def _video(path):
    import av

    options = {
        "protocol_whitelist": "file",
        "format_whitelist": "avi,mov,mp4,m4a,3gp,3g2,mj2,matroska,webm",
    }
    with av.open(str(path), options=options) as file:
        if not file.streams.video:
            raise ValueError("文件不包含可读取的视频画面，请检查文件或改用音频输入。")
        stream = file.streams.video[0]
        codec = stream.codec_context
        preview = dict(
            kind="video",
            width=codec.width,
            height=codec.height,
            codec=codec.name,
            fps=float(stream.average_rate or 0),
            seconds=(file.duration or 0) / av.time_base,
        )
        if 0 < codec.width * codec.height <= 12_000_000:
            try:
                first = next(file.decode(stream), None)
                if first is not None:
                    preview["url"] = _thumbnail(first.to_image())
            except av.FFmpegError:
                pass  # Keep the stream metadata when no frame can be decoded.
        return preview


def _wave(values):
    """Min/max for each consecutive interval, preserving brief spikes and gaps."""
    if not values.size:
        return []
    values = np.asarray(values, dtype=float)
    # Intervals start at floor(i * count / bins), also used by the cursor readout.
    bins = min(len(values), 640)
    indices = np.arange(bins, dtype=np.int64) * len(values) // bins
    valid = np.isfinite(values)
    low = np.minimum.reduceat(np.where(valid, values, np.inf), indices)
    high = np.maximum.reduceat(np.where(valid, values, -np.inf), indices)
    return [[a, b] if np.isfinite(a) else None for a, b in zip(low.tolist(), high.tolist())]


def _tensor(path, key, meta, indices):
    if meta.get("skip_preview"):
        return dict(kind="structure")
    source = io.array(path, key)
    if isinstance(source, dict) or (
        isinstance(source, list) and source and isinstance(source[0], dict)
    ):
        first = source if isinstance(source, dict) else source[0]
        return dict(kind="structure", fields=list(first)[:64])
    from scipy.sparse import issparse

    sparse = issparse(source)
    if sparse:
        source = source.tocsr()
    else:
        try:
            source = np.asarray(source)
        except ValueError:
            return dict(kind="structure")
    if source.dtype.names:
        return dict(kind="structure", fields=list(source.dtype.names)[:64])
    if source.dtype.kind not in "biufc":
        return dict(kind="values", values=[str(v)[:256] for v in source.flat[:40]])
    if np.iscomplexobj(source):
        meta["dtype"] = str(source.dtype)
        if meta.get("variables"):
            meta["variables"][0]["dtype"] = meta["dtype"]
    if 0 in source.shape:
        return dict(kind="empty")
    if source.ndim == 0 or all(n == 1 for n in source.shape):
        return dict(kind="scalar", value=str(source[0, 0] if sparse else source.item()))
    # Slice on the leading axes only. Keep the last two axes in their original order.
    axes = source.shape[:-2]
    if indices is None:
        indices = [0] * len(axes)
    if (
        not isinstance(indices, list)
        or len(indices) != len(axes)
        or any(type(i) is not int or not 0 <= i < n for i, n in zip(indices, axes))
    ):
        raise ValueError("数据集发生变化，请重新选择")
    plane = source[tuple(indices)] if indices else source
    view = dict(indices=indices, magnitude=np.iscomplexobj(source))
    if plane.ndim == 1 or 1 in plane.shape:
        vector = (plane.toarray() if sparse else plane).reshape(-1)
        return dict(
            **view,
            kind="signal",
            count=vector.size,
            waves=[_wave(abs(vector) if view["magnitude"] else vector)],
        )
    height, width = plane.shape
    rows = np.linspace(0, height - 1, min(height, 96), dtype=int)
    cols = np.linspace(0, width - 1, min(width, 128), dtype=int)
    block = plane[np.ix_(rows, cols)]
    if sparse:
        block = block.toarray()
    block = np.asarray(abs(block) if view["magnitude"] else block, dtype=float)
    return dict(
        **view,
        kind="matrix",
        rows=rows.tolist(),
        cols=cols.tolist(),
        values=np.where(np.isfinite(block), block, None).tolist(),
    )
