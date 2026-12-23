import json

import h5py
import numpy as np
import pandas as pd
import pyreadstat
import pytest
import soundfile
from docx import Document
from PIL import Image
from scipy.io import savemat

from lab import dataio as io, previews


def test_scientific_formats(tmp_path):
    x = np.arange(60).reshape(4, 5, 3)
    np.save(tmp_path / "field.npy", x)
    np.savez(tmp_path / "field.npz", foo=x, v=x * 2)
    savemat(tmp_path / "field.mat", {"foo": x})
    with h5py.File(tmp_path / "field.h5", "w") as f:
        f.create_dataset("inner/foo", data=x)
    for path in tmp_path.iterdir():
        df, meta = io.read(path, io.members(path)[0])
        assert df.shape == (4, 15)
        assert meta["shape"] == [4, 5, 3]
        assert df.iat[-1, -1] == 59
        assert io.profile(df, meta)["columns"][0]["mean"] == 22.5
    np.save(tmp_path / "unsafe.npy", np.array([{}], dtype=object))
    with pytest.raises(ValueError):
        io.read(tmp_path / "unsafe.npy")


def test_large_arrays_inspect_headers_only(tmp_path, monkeypatch):
    from scipy.io import netcdf_file

    shape = (io.ARRAY_ELEMENTS + 1, 1)
    original = np.zeros(shape, dtype=np.uint8)
    source = tmp_path / "source"
    np.save(source.with_suffix(".npy"), original)
    np.savez_compressed(source.with_suffix(".npz"), signal=original)
    savemat(source.with_suffix(".mat"), {"signal": original}, do_compression=True)
    with h5py.File(source.with_suffix(".h5"), "w") as f:
        f.create_dataset("signal", shape, dtype="u1")
    with netcdf_file(source.with_suffix(".nc"), "w") as f:
        f.createDimension("n", shape[0])
        f.createDimension("axis", 1)
        f.createVariable("signal", "b", ("n", "axis"))[:] = original

    def forbid_load(*args):
        pytest.fail("Large arrays must not be materialized to generate context")

    monkeypatch.setattr(io, "array", forbid_load)
    for path in tmp_path.iterdir():
        frame, meta = io.read(path, io.members(path)[0])
        assert frame.empty and meta["shape"] == list(shape)
        assert "仅展示结构" in meta["note"] and meta["preview_only"]
        assert previews.inspect(path)["preview"] == {"kind": "structure"}


def test_local_slice_preserves_axes_and_missing_values(tmp_path):
    from .path_fixtures import project

    data = np.arange(120.0).reshape(2, 3, 4, 5)
    data[1, 2, 3, 4] = np.nan
    np.save(tmp_path / "scan.npy", data)
    np.savez(tmp_path / "scan.npz", volume=data)
    savemat(tmp_path / "scan.mat", {"volume": data})
    with h5py.File(tmp_path / "scan.h5", "w") as f:
        f.create_dataset("nested/volume", data=data)
    p = project(tmp_path)
    for ext in ("mat", "npy", "npz", "h5"):
        selected = dict(path="scan." + ext)
        info = p.inspect(selected, indices=[1, 2])
        assert info["meta"]["shape"] == [2, 3, 4, 5]
        view = info["preview"]
        assert view["kind"] == "matrix" and view["indices"] == [1, 2]
        assert view["values"][0] == [100, 101, 102, 103, 104]
        assert view["values"][-1][-1] is None
        json.dumps(info, allow_nan=False)
        with pytest.raises(ValueError):
            p.inspect(selected, indices=[0, -1])
    assert not p.cache


def test_local_waveform_and_text_are_bounded(tmp_path):
    samples = np.zeros(100_000)
    samples[257] = 42
    np.save(tmp_path / "wave.npy", samples)
    signal = previews.inspect(tmp_path / "wave.npy")["preview"]
    assert signal["kind"] == "signal" and signal["count"] == len(samples)
    assert len(signal["waves"][0]) <= 640
    assert max(peak for _, peak in signal["waves"][0]) == 42
    log = tmp_path / "device.log"
    log.write_text("工作正常\n" * 50_000, "utf8")
    text = previews.inspect(log)["preview"]
    assert text["partial"] and text["text"].startswith("工作正常") and len(text["text"]) == 40_000


def test_preview_bounds_do_not_truncate_native_data(tmp_path):
    path = tmp_path / "signal.mat"
    x = np.arange(2001 * 513, dtype=np.int32).reshape(2001, 513)
    savemat(path, {"signal": x})
    df, meta = io.read(path, "signal")
    assert df.shape == (io.PREVIEW_CELLS // 512, 512)
    assert meta["shape"] == list(x.shape) and "仅预览" in meta["note"]
    assert df.iat[-1, -1] == x[len(df) - 1, 511]
    assert io.array(path, "signal")[-1, -1] == x[-1, -1]


def test_small_netcdf_and_unsafe_npz(tmp_path):
    from scipy.io import netcdf_file

    source = tmp_path / "signal.nc"
    with netcdf_file(source, "w") as f:
        f.createDimension("n", 4)
        f.createVariable("signal", "f", ("n",))[:] = np.arange(4)
    frame, meta = io.read(source, "signal")
    assert frame.shape == (4, 1) and frame.iat[-1, -1] == 3
    assert meta["shape"] == [4]
    np.savez(tmp_path / "objects.npz", data=np.array([{}], dtype=object))
    with pytest.raises(ValueError):
        io.read(tmp_path / "objects.npz", "data")


def test_table_formats(tmp_path):
    frame = pd.DataFrame(dict(a=[1, 2, 3], b=["x", "x", "y"]))
    for ext, func in [
        ("csv", frame.to_csv),
        ("xlsx", frame.to_excel),
        ("parquet", frame.to_parquet),
    ]:
        func(tmp_path / ("实验." + ext), index=False)
    frame.to_csv(tmp_path / "中文.tsv", sep="\t", encoding="gb18030", index=False)
    pyreadstat.write_sav(frame, str(tmp_path / "survey.sav"))
    frame.to_json(tmp_path / "data.json", orient="records")
    frame.to_json(tmp_path / "data.jsonl", orient="records", lines=True)
    for f in tmp_path.iterdir():
        df, m = io.read(f, io.members(f)[0])
        assert len(df) == 3 and df.b.nunique() == 2
        assert (
            io.preview(df, [{"preview": {"op": "mean", "field": "a", "group": ["b"]}}])["sample"][
                0
            ]["a"]
            == 1.5
        )
    assert len(io.catalog(tmp_path)) == 7


def test_assets(tmp_path):
    doc = Document()
    doc.add_paragraph("试次信息")
    doc.save(tmp_path / "design.docx")
    assert "试次信息" in io.document(tmp_path / "design.docx")
    Image.new("RGB", (10, 10), "red").save(tmp_path / "image.png")
    assert io.read(tmp_path / "image.png")[0].shape == (100, 3)
    assert previews.inspect(tmp_path / "image.png")["preview"]["url"].startswith("data:image/png")
    assert previews.inspect(tmp_path / "design.docx")["preview"]["text"] == "试次信息"
    soundfile.write(tmp_path / "audio.wav", np.arange(600) / 1000, 8000)
    assert io.read(tmp_path / "audio.wav")[1]["sampleRate"] == 8000
    graph = tmp_path / "graph.edges"
    graph.write_text("a b\nc a", "utf8")
    assert io.read(graph)[1]["nodes"] == 3
    geo = tmp_path / "points.geojson"
    geo.write_text(
        json.dumps(
            {"features": [{"properties": {"name": "A"}, "geometry": {"coordinates": [1, 2]}}]}
        )
    )
    assert io.read(geo)[0]["properties.name"].iloc[0] == "A"
    with pytest.raises(ValueError):
        io.guard(tmp_path, "../outside")


def test_native_inputs_send_only_structure_in_full_mode(tmp_path):
    import av

    from .path_fixtures import project

    signal = np.array([2 + 3j, 9 - 1j])
    savemat(tmp_path / "field.mat", {"spectrum": signal})
    soundfile.write(tmp_path / "stereo.wav", np.zeros((1200, 2)), 8000)
    with av.open(str(tmp_path / "clip.avi"), mode="w") as video:
        stream = video.add_stream("mpeg4", rate=25)
        stream.codec_context.width = stream.codec_context.height = 32
        frame = av.VideoFrame.from_ndarray(np.zeros((32, 32, 3), dtype=np.uint8), format="rgb24")
        video.mux(stream.encode(frame))
        video.mux(stream.encode())
    p = project(tmp_path)
    p.agent.cfg.v["scope"] = "full"
    wave = p.inspect({"path": "field.mat"})["preview"]
    assert wave["magnitude"] and wave["waves"][0][0][0] == pytest.approx(abs(signal[0]))
    assert len(p.inspect({"path": "stereo.wav"})["preview"]["waves"]) == 2
    assert p.inspect({"path": "clip.avi"})["preview"]["url"].startswith("data:image/png")
    ctx = p.context([dict(path=x) for x in ["field.mat", "stereo.wav", "clip.avi"]])
    assert ctx["record_scope"] == "summary"
    assert all(
        x["preview_only"] and "records" not in x and not x["columns"] for x in ctx["datasets"]
    )
    mat, audio, film = [x["meta"] for x in ctx["datasets"]]
    assert mat["dtype"] == mat["variables"][0]["dtype"] == "complex128"
    assert audio["channels"] == 2 and audio["sampleRate"] == 8000
    assert film["width"] == film["height"] == 32 and film["fps"] == 25
    assert "data:image" not in json.dumps(ctx) and '"waves"' not in json.dumps(ctx)


def test_nulls_and_types():
    df = io.validate_frame(pd.DataFrame({"a": [1, None, 1, 2], "t": [["a"], [], ["a"], None]}))
    p = io.profile(df, {})
    assert p["columns"][0]["missing"] == 1 and p["duplicates"] == 1


def test_uses_direct_input():
    import pandas as pd

    from lab.dataio import preview_at

    frame = pd.DataFrame({"x": [1, 2, 3], "ok": [0, 1, 1]})
    result = preview_at(
        frame,
        [
            {"preview": {"op": "eq", "field": "ok", "value": 1}},
            {"preview": {"op": "range", "field": "x", "min": 2, "max": 2}},
        ],
    )
    assert [x["x"] for x in result["before"]] == [2, 3]
    assert result["rows"] == 1
