import pandas as pd
import pytest

from sitio.harmonize import area_weighted, fill_suppressed, to_numeric_inegi


def test_to_numeric_inegi_masks_suppressed_values():
    s = pd.Series(["12", "*", "N/D", " 7 ", ""])
    out = to_numeric_inegi(s)
    assert out.tolist()[0] == 12.0
    assert out.isna().tolist() == [False, True, True, False, True]


def test_fill_suppressed_restores_ageb_totals():
    parts = pd.DataFrame({"ageb": ["A", "A", "A", "B", "B"], "pop": [10.0, None, None, 5.0, 5.0]})
    totals = pd.DataFrame({"ageb": ["A", "B"], "pop": [30.0, 10.0]})
    out = fill_suppressed(parts, totals, group="ageb", cols=["pop"])
    assert out["pop"].isna().sum() == 0
    assert out.groupby("ageb")["pop"].sum().to_dict() == {"A": 30.0, "B": 10.0}
    assert out.loc[1, "pop"] == out.loc[2, "pop"] == 10.0


def test_fill_suppressed_never_negative():
    parts = pd.DataFrame({"ageb": ["A", "A"], "pop": [50.0, None]})
    totals = pd.DataFrame({"ageb": ["A"], "pop": [40.0]})  # lo conocido ya excede el total
    out = fill_suppressed(parts, totals, group="ageb", cols=["pop"])
    assert out.loc[1, "pop"] == 0.0


def test_area_weighted_conserves_totals():
    values = pd.DataFrame({"mza": ["m1", "m2"], "pop": [100.0, 40.0]})
    pieces = pd.DataFrame(
        {
            "mza": ["m1", "m1", "m2"],
            "cell": ["h1", "h2", "h2"],
            "share": [0.25, 0.75, 1.0],
        }
    )
    out = area_weighted(pieces, values, source="mza", target="cell", cols=["pop"])
    assert out.set_index("cell")["pop"].to_dict() == {"h1": 25.0, "h2": 115.0}
    assert out["pop"].sum() == pytest.approx(values["pop"].sum())


def test_weighted_mean_by_overlap_area():
    from sitio.harmonize import weighted_mean

    values = pd.DataFrame({"ageb": ["a", "b", "c"], "risk": [1.0, 0.0, None]})
    pieces = pd.DataFrame(
        {
            "ageb": ["a", "b", "b", "c"],
            "cell": ["h1", "h1", "h2", "h2"],
            "weight": [30.0, 10.0, 50.0, 50.0],
        }
    )
    out = weighted_mean(pieces, values, source="ageb", target="cell", cols=["risk"])
    got = out.set_index("cell")["risk"].to_dict()
    assert got["h1"] == pytest.approx(0.75)  # (1*30 + 0*10) / 40
    assert got["h2"] == 0.0  # c no tiene valor: no cuenta
