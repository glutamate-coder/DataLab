import pytest

from lab import artifacts, datasets

from .test_artifacts import case


def test_user_selected_folder(tmp_path, monkeypatch):
    p, n, ref = case(tmp_path, monkeypatch)
    dest = tmp_path / "我的分析"
    dest.mkdir()
    target = dest / "样本.parquet"
    info = datasets.save_dataset(p, ref, target, "parquet")
    assert info["path"] == "我的分析/样本.parquet" and info["lossless"]
    with pytest.raises(ValueError):
        datasets.save_dataset(p, ref, target, "parquet")
    assert artifacts.evict(p, 0) > 0
    assert artifacts.file_for(p, ref) == target
    for path in [p.base / "x.csv", p.folder(n) / "a.csv", p.file(n["inputs"][0]["path"])]:
        with pytest.raises(ValueError):
            datasets.save_dataset(p, ref, path, "csv")
    copy = datasets.save_dataset(p, ref, dest / "样本.xlsx", "xlsx")
    assert not copy["lossless"]
