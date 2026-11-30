"""Layer 2: Censo 2020 by manzana, harmonized onto the H3 grid.

Steps
  1. Keep Azcapotzalco rows; split AGEB totals from manzana rows.
  2. Fill suppressed manzana counts from the AGEB totals (harmonize.fill_suppressed).
  3. Intersect manzana polygons with H3 cells; move counts by area (harmonize.area_weighted).
  4. Check that the hex totals add back up to the published alcaldía total.

Output: layer_census (h3_index, counts, densities per km2 inside the alcaldía)
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd

from .. import db
from ..config import CLEAN_DIR, CRS_METRIC, MUN, SOURCES
from ..harmonize import area_weighted, fill_suppressed, to_numeric_inegi
from . import boundaries
from ._files import extract, find_one

DOWNLOADS = ["census"]
OUT = CLEAN_DIR / "census"

# Counts only: averages and percentages can't be split by area.
COLS = ["POBTOT", "POB15_64", "PEA", "VIVTOT", "TVIVHAB"]
MIN_CONSERVED = 0.97


def _read_csv() -> pd.DataFrame:
    folder = extract(SOURCES["census"].dest)
    path = find_one(folder, "conjunto_de_datos_ageb_urbana_09_cpv2020.csv")
    try:
        return pd.read_csv(path, dtype=str, encoding="utf-8")
    except UnicodeDecodeError:
        return pd.read_csv(path, dtype=str, encoding="latin-1")


def tidy(raw: pd.DataFrame) -> tuple[pd.DataFrame, pd.DataFrame, float]:
    """-> (manzana rows, AGEB total rows, published alcaldía POBTOT)."""
    df = raw.copy()
    for col, width in [("ENTIDAD", 2), ("MUN", 3), ("LOC", 4), ("AGEB", 4), ("MZA", 3)]:
        df[col] = df[col].astype(str).str.strip().str.zfill(width)
    df = df[df["MUN"] == MUN]
    for col in COLS:
        df[col] = to_numeric_inegi(df[col])

    df["cvegeo_ageb"] = df["ENTIDAD"] + df["MUN"] + df["LOC"] + df["AGEB"]
    df["CVEGEO"] = df["cvegeo_ageb"] + df["MZA"]

    mun_total = df.loc[(df["LOC"] == "0000") & (df["AGEB"] == "0000"), "POBTOT"]
    ageb_tot = df[(df["AGEB"] != "0000") & (df["MZA"] == "000")]
    manz = df[(df["AGEB"] != "0000") & (df["MZA"] != "000")]
    total = float(mun_total.iloc[0]) if len(mun_total) else float(ageb_tot["POBTOT"].sum())
    return manz[["CVEGEO", "cvegeo_ageb", *COLS]], ageb_tot[["cvegeo_ageb", *COLS]], total


def overlap_shares(polys: gpd.GeoDataFrame, cells: gpd.GeoDataFrame, key: str) -> pd.DataFrame:
    """(key, h3_index, share) where share = overlap area / polygon area, in metres."""
    polys_m = polys[[key, "geometry"]].to_crs(CRS_METRIC)
    polys_m["src_area"] = polys_m.area
    pieces = gpd.overlay(
        polys_m,
        cells[["h3_index", "geometry"]].to_crs(CRS_METRIC),
        how="intersection",
        keep_geom_type=True,
    )
    pieces["share"] = pieces.area / pieces["src_area"]
    return pd.DataFrame(pieces[[key, "h3_index", "share"]])


def process() -> None:
    manz_vals, ageb_tot, published = _read_csv().pipe(tidy)
    filled = fill_suppressed(manz_vals, ageb_tot, group="cvegeo_ageb", cols=COLS)

    grid = boundaries.grid()
    polys = boundaries.manzanas()
    unmatched = set(filled["CVEGEO"]) - set(polys["CVEGEO"])
    shares = overlap_shares(polys, grid, key="CVEGEO")
    per_hex = area_weighted(shares, filled, source="CVEGEO", target="h3_index", cols=COLS)

    out = grid[["h3_index", "inside_km2"]].merge(per_hex, on="h3_index", how="left")
    out[COLS] = out[COLS].fillna(0.0).round(1)
    out["pop_density_km2"] = (out["POBTOT"] / out["inside_km2"]).where(out["inside_km2"] > 0)
    out = out.drop(columns="inside_km2")
    out.columns = [c.lower() for c in out.columns]

    conserved = out["pobtot"].sum() / published if published else float("nan")
    print(
        f"census: {len(filled)} manzanas -> {len(out)} cells; "
        f"POBTOT on grid {out['pobtot'].sum():,.0f} of {published:,.0f} published "
        f"({conserved:.1%}); {len(unmatched)} manzanas without a polygon"
    )
    if conserved < MIN_CONSERVED:
        raise ValueError(f"only {conserved:.1%} of the population reached the grid")

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "census_h3.parquet", index=False)
    db.write_layer(out, "census")
