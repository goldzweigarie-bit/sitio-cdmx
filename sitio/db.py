"""Utilidades de PostGIS. Toda tabla de capa usa `h3_index` como llave."""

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
    """Reemplaza `table` con `gdf` y luego agrega un índice espacial y uno de llave."""
    eng = engine()
    gdf.to_postgis(table, eng, if_exists="replace", index=False)
    with eng.begin() as conn:
        geom = gdf.geometry.name
        conn.execute(text(f'CREATE INDEX ON "{table}" USING GIST ("{geom}")'))
        if key:
            conn.execute(text(f'CREATE UNIQUE INDEX ON "{table}" ("{key}")'))
        conn.execute(text(f'ANALYZE "{table}"'))


def write_layer(df: pd.DataFrame, layer: str) -> str:
    """Escribe una tabla de capa no espacial `layer_<nombre>`: una fila por celda H3."""
    table = f"layer_{layer}"
    if df["h3_index"].duplicated().any():
        raise ValueError(f"{table}: valores de h3_index duplicados")
    eng = engine()
    df.to_sql(table, eng, if_exists="replace", index=False)
    with eng.begin() as conn:
        conn.execute(text(f'CREATE UNIQUE INDEX ON "{table}" (h3_index)'))
        conn.execute(text(f'ANALYZE "{table}"'))
    return table


def read_geo(table: str) -> gpd.GeoDataFrame:
    return gpd.read_postgis(f'SELECT * FROM "{table}"', engine(), geom_col="geometry")
