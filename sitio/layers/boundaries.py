"""Layer 1: administrative boundaries (INEGI Marco Geoestadístico 2020) and the H3 grid.

Outputs
  boundary_alcaldia   1 polygon, Azcapotzalco
  boundary_ageb       urban AGEBs in the alcaldía
  boundary_manzana    city blocks, the unit the census is published at
  h3_grid             analysis cells with `share_inside`
"""

from __future__ import annotations

import geopandas as gpd

from .. import db
from ..config import ALCALDIA_NAME, CLEAN_DIR, CRS_WGS84, H3_RES, MUN, SOURCES
from ..h3grid import build_grid
from ._files import extract, find_one

DOWNLOADS = ["boundaries"]
OUT = CLEAN_DIR / "boundaries"


def _read(folder, filename: str) -> gpd.GeoDataFrame:
    gdf = gpd.read_file(find_one(folder, filename), where=f"CVE_MUN = '{MUN}'")
    if gdf.empty:
        raise ValueError(f"{filename}: no rows for CVE_MUN = {MUN}")
    return gdf.to_crs(CRS_WGS84)


def alcaldia() -> gpd.GeoDataFrame:
    """The study-area polygon, for other layers. Requires `process()` to have run."""
    path = OUT / "alcaldia.parquet"
    if not path.exists():
        raise FileNotFoundError("Run `make layer LAYER=boundaries` first.")
    return gpd.read_parquet(path)


def grid() -> gpd.GeoDataFrame:
    path = OUT / "h3_grid.parquet"
    if not path.exists():
        raise FileNotFoundError("Run `make layer LAYER=boundaries` first.")
    return gpd.read_parquet(path)


def manzanas() -> gpd.GeoDataFrame:
    return gpd.read_parquet(OUT / "manzana.parquet")


def process() -> None:
    folder = extract(SOURCES["boundaries"].dest)

    mun = _read(folder, "09mun.shp")
    ageb = _read(folder, "09a.shp")
    manz = _read(folder, "09m.shp")

    area = mun.geometry.union_all()
    grid_ = build_grid(area, H3_RES)

    OUT.mkdir(parents=True, exist_ok=True)
    for gdf, name in [(mun, "alcaldia"), (ageb, "ageb"), (manz, "manzana"), (grid_, "h3_grid")]:
        gdf.to_parquet(OUT / f"{name}.parquet")

    db.write_geo(mun, "boundary_alcaldia")
    db.write_geo(ageb, "boundary_ageb", key="CVEGEO")
    db.write_geo(manz, "boundary_manzana", key="CVEGEO")
    db.write_geo(grid_, "h3_grid", key="h3_index")

    print(
        f"{ALCALDIA_NAME}: {len(ageb)} AGEBs, {len(manz)} manzanas, "
        f"{len(grid_)} H3 cells at res {H3_RES} "
        f"({grid_['inside_km2'].sum():.1f} km2 inside the boundary)"
    )
