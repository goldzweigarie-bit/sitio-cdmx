import pandas as pd
import pytest

from sitio.scoring import FEATURES, WEIGHTS, check_weights, normalize, percentile, score


def test_profile_weights_are_valid():
    for weights in WEIGHTS.values():
        check_weights(weights)
        assert set(weights) == set(FEATURES)


def test_check_weights_rejects_bad_input():
    with pytest.raises(ValueError, match="sumar 1"):
        check_weights({"pop_walk": 0.5})
    with pytest.raises(ValueError, match="desconocidas"):
        check_weights({"nope": 1.0})
    with pytest.raises(ValueError, match="negativos"):
        check_weights({"pop_walk": 1.5, "coverage": -0.5})


def test_percentile_spans_zero_to_one_and_fills_missing():
    p = percentile(pd.Series([10, 20, 30, None]))
    assert p.tolist() == pytest.approx([0.0, 0.5, 1.0, 0.5])


def test_normalize_inverts_less_is_better():
    f = pd.DataFrame({"dist_primary_m": [100, 500, 900], "pop_walk": [1, 2, 3]})
    z = normalize(f)
    assert z["dist_primary_m"].tolist() == pytest.approx([1.0, 0.5, 0.0])  # más cerca = mejor
    assert z["pop_walk"].tolist() == pytest.approx([0.0, 0.5, 1.0])


def test_score_applies_weights_and_risk():
    z = pd.DataFrame({k: [1.0, 0.0] for k in FEATURES})
    out = score(z, WEIGHTS["retail"], risk=pd.Series([0.5, 0.0]))
    assert out["base"].tolist() == [100.0, 0.0]
    assert out["score"].tolist() == [50.0, 0.0]


def test_fill_from_neighbors_uses_rings_and_marks_source():
    h3 = pytest.importorskip("h3")
    pytest.importorskip("geopandas")
    from sitio.layers.score import fill_from_neighbors

    center = h3.latlng_to_cell(19.48, -99.18, 9)
    ring1 = sorted(h3.grid_ring(center, 1))
    far = sorted(h3.grid_ring(center, 4))[0]
    values = pd.Series({center: None, ring1[0]: 0.2, ring1[1]: 0.4, far: None}, dtype="float64")
    out, source = fill_from_neighbors(values, k_max=2)
    assert out[center] == pytest.approx(0.3)
    assert source[center] == "vecinas k=1"
    assert source[ring1[0]] == "medido"
    assert pd.isna(out[far]) and pd.isna(source[far])
