import pandas as pd

from sitio.mapillary_api import sample_per_cell


def _points(counts: dict[str, int]) -> pd.DataFrame:
    rows = [
        {"id": f"{cell}-{i}", "h3_index": cell, "captured_at": 1_700_000_000_000 + i}
        for cell, n in counts.items()
        for i in range(n)
    ]
    return pd.DataFrame(rows)


def test_sample_takes_most_recent_per_cell():
    s = sample_per_cell(_points({"a": 5, "b": 2}), per_cell=3, max_total=100)
    assert s.groupby("h3_index").size().to_dict() == {"a": 3, "b": 2}
    assert sorted(s[s.h3_index == "a"]["id"]) == ["a-2", "a-3", "a-4"]


def test_sample_respects_total_cap_without_dropping_cells():
    s = sample_per_cell(_points({"a": 50, "b": 50, "c": 1}), per_cell=10, max_total=12)
    assert len(s) <= 12
    assert set(s["h3_index"]) == {"a", "b", "c"}


def test_sample_empty():
    assert sample_per_cell(pd.DataFrame(), per_cell=3, max_total=10).empty


def test_shares_from_labels():
    np = __import__("pytest").importorskip("numpy")
    from sitio.segment import CITYSCAPES, shares_from_labels

    labels = np.array([[1, 1], [8, 10]])  # 2 banqueta, 1 vegetación, 1 cielo
    s = shares_from_labels(labels)
    assert s["sidewalk"] == 0.5 and s["vegetation"] == 0.25 and s["sky"] == 0.25
    assert set(s) == set(CITYSCAPES) and abs(sum(s.values()) - 1) < 1e-9
