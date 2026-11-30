"""Capa 5: huellas de edificios de Overture Maps y su morfología por celda H3.

Overture combina OpenStreetMap, Esri Community Maps, Microsoft y Google Open Buildings.
La descarga usa el cliente oficial `overturemaps` sobre el recuadro de la alcaldía
(+200 m) y guarda GeoParquet en data/raw/buildings/.

Cada edificio se asigna a la celda donde cae su centroide.

Salida: layer_buildings, por celda
  n_buildings          número de edificios
  built_m2             área de huellas (m2)
  coverage             built_m2 / área de la celda (0-1)
  mean_footprint_m2    tamaño medio de huella
  large_share          parte del área construida en huellas > LARGE_M2 (naves, bodegas)
  compactness          compacidad media de Polsby-Popper (0-1)
  floor_area_m2        área de piso estimada: huella x niveles (o altura / 3 m)
  far                  floor_area_m2 / área de la celda (coeficiente de utilización)
"""

from __future__ import annotations

from datetime import UTC, datetime

import geopandas as gpd
import numpy as np
import pandas as pd

from .. import db
from ..config import CLEAN_DIR, CRS_METRIC, CRS_WGS84, H3_RES, RAW_DIR
from ..morphology import vectorized
from . import boundaries

DOWNLOADS: list[str] = []  # API, no archivo: ver fetch
RAW = RAW_DIR / "buildings"
RAW_FILE = RAW / "buildings.parquet"
OUT = CLEAN_DIR / "buildings"
BUFFER_M = 200
LARGE_M2 = 2000  # huella de una nave industrial o un centro comercial pequeño
FLOOR_HEIGHT_M = 3.0
KEEP = ["id", "height", "num_floors", "subtype", "class"]


def fetch(force: bool = False) -> str:
    """Descarga bloqueante (pyarrow sobre S3); la CLI la corre en un hilo."""
    import json

    import overturemaps

    if RAW_FILE.exists() and not force:
        return f"{RAW_FILE} ya existe, se omite"
    area = boundaries.alcaldia().to_crs(CRS_METRIC).buffer(BUFFER_M).to_crs(CRS_WGS84)
    west, south, east, north = area.total_bounds
    reader = overturemaps.record_batch_reader("building", (west, south, east, north))
    if reader is None:
        raise RuntimeError("Overture no devolvió edificios para el recuadro")
    df = reader.read_all().to_pandas()

    gdf = gpd.GeoDataFrame(
        df[[c for c in KEEP if c in df.columns]],
        geometry=gpd.GeoSeries.from_wkb(df["geometry"]),
        crs=CRS_WGS84,
    )
    RAW.mkdir(parents=True, exist_ok=True)
    gdf.to_parquet(RAW_FILE, index=False)
    manifest = {
        "source": "Overture Maps, tema buildings, tipo building",
        "bbox_wsen": [west, south, east, north],
        "records": len(gdf),
        "overturemaps_version": getattr(overturemaps, "__version__", "desconocida"),
        "downloaded_at": datetime.now(UTC).isoformat(),
    }
    (RAW / "manifest.json").write_text(json.dumps(manifest, indent=2))
    return f"{len(gdf)} edificios"


def process() -> None:
    import h3

    if not RAW_FILE.exists():
        raise FileNotFoundError("Corre primero `make ingest LAYER=buildings`.")
    b = gpd.read_parquet(RAW_FILE)
    b = b[b.geom_type.isin(["Polygon", "MultiPolygon"])].reset_index(drop=True)

    # Medidas en metros, todas de una vez (vectorizado)
    geoms_m = b.geometry.to_crs(CRS_METRIC).values
    area, _perim, compact = vectorized(geoms_m)
    b["footprint_m2"] = area
    b["compactness"] = compact

    def numeric(col: str) -> pd.Series:
        if col not in b.columns:
            return pd.Series(np.nan, index=b.index)
        return pd.to_numeric(b[col], errors="coerce")

    floors = numeric("num_floors")
    height = numeric("height")
    levels = floors.fillna(np.ceil(height / FLOOR_HEIGHT_M)).fillna(1).clip(lower=1)
    b["floor_area_m2"] = b["footprint_m2"] * levels

    cent = b.geometry.to_crs(CRS_METRIC).centroid.to_crs(CRS_WGS84)
    b["h3_index"] = [h3.latlng_to_cell(y, x, H3_RES) for x, y in zip(cent.x, cent.y, strict=True)]
    grid = boundaries.grid()
    b = b[b["h3_index"].isin(grid["h3_index"])]

    b["large_m2"] = b["footprint_m2"].where(b["footprint_m2"] > LARGE_M2, 0.0)
    g = b.groupby("h3_index")
    per_cell = pd.DataFrame(
        {
            "n_buildings": g.size(),
            "built_m2": g["footprint_m2"].sum(),
            "mean_footprint_m2": g["footprint_m2"].mean(),
            "large_m2": g["large_m2"].sum(),
            "compactness": g["compactness"].mean(),
            "floor_area_m2": g["floor_area_m2"].sum(),
        }
    ).reset_index()

    out = grid[["h3_index", "area_km2"]].merge(per_cell, on="h3_index", how="left")
    out = out.fillna({"n_buildings": 0, "built_m2": 0.0, "large_m2": 0.0, "floor_area_m2": 0.0})
    cell_m2 = out["area_km2"] * 1e6
    out["coverage"] = (out["built_m2"] / cell_m2).clip(upper=1)
    out["large_share"] = (out["large_m2"] / out["built_m2"]).where(out["built_m2"] > 0, 0.0)
    out["far"] = out["floor_area_m2"] / cell_m2
    out["n_buildings"] = out["n_buildings"].astype(int)
    out = out.drop(columns=["area_km2", "large_m2"]).round(3)

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "buildings_h3.parquet", index=False)
    db.write_layer(out, "buildings")

    with_height = int(height.notna().sum())
    print(
        f"buildings: {len(b)} edificios en la cuadrícula, cobertura media "
        f"{out['coverage'].mean():.1%}, {int((b['footprint_m2'] > LARGE_M2).sum())} huellas "
        f"> {LARGE_M2} m2; {with_height} con altura conocida"
    )
