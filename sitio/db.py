"""PostGIS helpers. Every layer table is keyed by `h3_index`."""

from __future__ import annotations

from functools import lru_cache

import geopandas as gpd
import pandas as pd
from sqlalchemy import Engine, create_engine, text

from .config import DATABASE_URL


@lru_cache(maxsize=1)
def engine() -> Engine:
    return create_engine(DATABASE_URL, pool_pre_ping=True)


def write_geo(gdf: gpd.GeoDataFrame, table: str, key: str | None = None) -> None:
    """Replace `table` with `gdf`, then add a spatial index and a key index."""
    eng = engine()
    gdf.to_postgis(table, eng, if_exists="replace", index=False)
    with eng.begin() as conn:
        geom = gdf.geometry.name
        conn.execute(text(f'CREATE INDEX ON "{table}" USING GIST ("{geom}")'))
        if key:
            conn.execute(text(f'CREATE UNIQUE INDEX ON "{table}" ("{key}")'))
        conn.execute(text(f'ANALYZE "{table}"'))


def write_layer(df: pd.DataFrame, layer: str) -> str:
    """Write a non-spatial layer table `layer_<name>`: one row per H3 cell."""
    table = f"layer_{layer}"
    if df["h3_index"].duplicated().any():
        raise ValueError(f"{table}: duplicate h3_index values")
    eng = engine()
    df.to_sql(table, eng, if_exists="replace", index=False)
    with eng.begin() as conn:
        conn.execute(text(f'CREATE UNIQUE INDEX ON "{table}" (h3_index)'))
        conn.execute(text(f'ANALYZE "{table}"'))
    return table


def read_geo(table: str) -> gpd.GeoDataFrame:
    return gpd.read_postgis(f'SELECT * FROM "{table}"', engine(), geom_col="geometry")
