import pytest

from lab.paths import (
    OperationSpec,
    common_prefix,
    operation_key,
    root_key,
    validate_groups,
)


def test_ordered_prefix():
    assert common_prefix([["correct", "mean", "t"], ["correct", "median", "t"]]) == ["correct"]
    assert common_prefix([["a"], ["a", "b"]]) == ["a"]
    assert common_prefix([]) == []
    files = [{"path": "a", "key": "A"}, {"path": "b", "key": "B"}]
    root = root_key("Q1", files)
    assert root != root_key("Q1", files[::-1])

    def key(val, title="one", parent=root):
        return operation_key(parent, OperationSpec(kind="eq", params={"test": val}, title=title))

    assert key(1) == key(1, "two")
    assert len({key(1), key(True), key("1"), key(["a", "b"]), key(["b", "a"]), key(1, parent="b")}) == 6
    with pytest.raises(ValueError):
        key(float("nan"))
    with pytest.raises(ValueError):
        validate_groups(["a", "b"], [["b", "a"]])
    with pytest.raises(ValueError):
        validate_groups(["a", "a"], [["a"], ["a"]])
    with pytest.raises(ValueError):
        validate_groups(["a", "b"], [["a", "b"]], {"a"})
