"""Pruebas que requieren el stack geoespacial (corren en el contenedor worker: `make test`)."""

import pandas as pd
import pytest

gpd = pytest.importorskip("geopandas")
pytest.importorskip("h3")

from shapely.geometry import box  # noqa: E402

from sitio.config import CRS_WGS84  # noqa: E402
from sitio.h3grid import build_grid  # noqa: E402

# Caja de ~2 km x 2 km en Azcapotzalco
AREA = box(-99.20, 19.47, -99.18, 19.49)


def test_grid_covers_the_whole_area():
    grid = build_grid(AREA, res=9)
    assert grid["h3_index"].is_unique
    assert grid["share_inside"].between(0, 1).all()
    area_km2 = gpd.GeoSeries([AREA], crs=CRS_WGS84).to_crs("EPSG:32614").area.iloc[0] / 1e6
    assert grid["inside_km2"].sum() == pytest.approx(area_km2, rel=0.01)


def test_overlap_shares_sum_to_one_for_covered_polygons():
    from sitio.layers.census import overlap_shares

    grid = build_grid(AREA, res=9)
    polys = gpd.GeoDataFrame(
        {"CVEGEO": ["a", "b"]},
        geometry=[box(-99.195, 19.475, -99.19, 19.48), box(-99.188, 19.482, -99.185, 19.486)],
        crs=CRS_WGS84,
    )
    shares = overlap_shares(polys, grid, key="CVEGEO")
    assert shares.groupby("CVEGEO")["share"].sum().round(6).tolist() == [1.0, 1.0]


def test_census_tidy_splits_totals_and_manzanas():
    from sitio.layers.census import COLS, tidy

    base = {c: "10" for c in COLS}
    rows = [
        {
            "ENTIDAD": "9",
            "MUN": "2",
            "LOC": "0",
            "AGEB": "0000",
            "MZA": "0",
            **base,
            "POBTOT": "30",
        },  # total de la alcaldía
        {
            "ENTIDAD": "9",
            "MUN": "2",
            "LOC": "1",
            "AGEB": "0010",
            "MZA": "0",
            **base,
            "POBTOT": "30",
        },  # total del AGEB
        {
            "ENTIDAD": "9",
            "MUN": "2",
            "LOC": "1",
            "AGEB": "0010",
            "MZA": "1",
            **base,
            "POBTOT": "20",
        },
        {"ENTIDAD": "9", "MUN": "2", "LOC": "1", "AGEB": "0010", "MZA": "2", **base, "POBTOT": "*"},
        {"ENTIDAD": "9", "MUN": "3", "LOC": "1", "AGEB": "0010", "MZA": "1", **base},
    ]
    manz, ageb, total = tidy(pd.DataFrame(rows))
    assert total == 30
    assert manz["CVEGEO"].tolist() == ["0900200010010001", "0900200010010002"]
    assert len(ageb) == 1 and manz["POBTOT"].isna().sum() == 1
