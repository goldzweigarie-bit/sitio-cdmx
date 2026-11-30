"""Capa 6: peligros del Atlas de Riesgos de la CDMX (SGIRPC), por celda H3.

Fuente: "Indicadores a nivel AGEB" del repositorio de descargas del Atlas de Riesgos
(https://www.atlas.cdmx.gob.mx/descargas/), en GeoJSON para toda la ciudad (2,454 AGEB).
Campos usados: SISMO, INUNDACION, SUS_LADERA, VUL_SOCIAL, CVEGEO.

Descarga: se prueban, en orden, las URL de HAZARD_URLS (el Atlas primero; los WFS del
GeoNode de la CDMX como respaldo). Si ninguna responde, se acepta un archivo puesto a
mano en data/raw/hazards/ (GeoJSON, GPKG, SHP o ZIP).

Los indicadores vienen como categorías ("Muy bajo" ... "Muy alto") o como números;
ambos se pasan a 0-1. Cada celda recibe el promedio ponderado por área de los AGEB
que la tocan.

Salida: layer_hazards, por celda
  seismic, flood, landslide, social_vuln   0-1 (1 = peor)
  risk                                     0-0.5, para la calificación:
                                           0.5 x promedio de sismo e inundación
"""

from __future__ import annotations

import json
import os
import unicodedata
from datetime import UTC, datetime
from urllib.parse import urlencode

import geopandas as gpd
import pandas as pd

from .. import db
from ..config import CLEAN_DIR, CRS_METRIC, CRS_WGS84, CVEGEO_MUN, RAW_DIR
from ..harmonize import weighted_mean
from . import boundaries
from ._files import extract

DOWNLOADS: list[str] = []  # API, no archivo: ver fetch
RAW = RAW_DIR / "hazards"
RAW_FILE = RAW / "peligro_agebs.geojson"
OUT = CLEAN_DIR / "hazards"
LAYER_NAME = "geonode:peligro_agebs_cdmx_2020_sgirpc"
FIELDS = {
    "SISMO": "seismic",
    "INUNDACION": "flood",
    "SUS_LADERA": "landslide",
    "VUL_SOCIAL": "social_vuln",
}


def _wfs(base: str) -> str:
    params = {
        "service": "WFS",
        "version": "1.0.0",
        "request": "GetFeature",
        "typeName": LAYER_NAME,
        "outputFormat": "application/json",
        "srsName": "EPSG:4326",
        "CQL_FILTER": f"CVEGEO LIKE '{CVEGEO_MUN}%'",
    }
    return f"{base}?{urlencode(params)}"


ATLAS_GEOJSON = (
    "https://www.atlas.cdmx.gob.mx/descargas/bk?f=geojson"
    "&s=AtlasOnline/Servicio_Indicadores_AGEB&t=MapServer&i=0"
)

HAZARD_URLS = [
    u
    for u in [
        os.getenv("SOURCE_URL_HAZARDS"),
        ATLAS_GEOJSON,
        _wfs("https://sieg.cdmx.gob.mx/geoserver/ows"),
        _wfs("https://dev-sieg.cdmx.gob.mx/geoserver/ows"),
        _wfs("https://idegeo.centrogeo.org.mx/geoserver/ows"),
    ]
    if u
]

CATEGORIES = {"muy bajo": 0.0, "bajo": 0.25, "medio": 0.5, "alto": 0.75, "muy alto": 1.0}


def _plain(text) -> str:
    s = unicodedata.normalize("NFKD", str(text)).encode("ascii", "ignore").decode()
    return " ".join(s.lower().replace("_", " ").split())


def to_unit(s: pd.Series) -> pd.Series:
    """Categorías ("Muy alto", ...) o números -> 0-1, donde 1 es el peor valor.

    Números: rango percentil dentro de los datos (robusto a escalas distintas).
    """
    as_num = pd.to_numeric(s, errors="coerce")
    if as_num.notna().mean() > 0.8:
        return as_num.rank(pct=True, method="average").astype("float64")
    return s.map(lambda v: CATEGORIES.get(_plain(v))).astype("float64")


def fetch(force: bool = False) -> str:
    """Descarga bloqueante: prueba cada URL hasta que una devuelva el GeoJSON."""
    import httpx

    manual = [p for p in RAW.glob("*") if p.suffix.lower() in {".gpkg", ".shp", ".zip"}]
    if (RAW_FILE.exists() or manual) and not force:
        return "ya hay datos en data/raw/hazards, se omite"
    RAW.mkdir(parents=True, exist_ok=True)
    tried = []
    with httpx.Client(
        timeout=90,
        follow_redirects=True,
        headers={"User-Agent": "sitio-cdmx/0.1 (open-data research)"},
    ) as client:
        for url in HAZARD_URLS:
            host = url.split("/")[2]
            try:
                resp = client.get(url)
                resp.raise_for_status()
                data = resp.json()
                n = len(data.get("features", []))
                if n == 0:
                    tried.append(f"{host}: 0 AGEB")
                    continue
            except Exception as exc:
                tried.append(f"{host}: {type(exc).__name__}")
                continue
            RAW_FILE.write_text(json.dumps(data))
            (RAW / "manifest.json").write_text(
                json.dumps(
                    {"url": url, "records": n, "downloaded_at": datetime.now(UTC).isoformat()},
                    indent=2,
                )
            )
            return f"{n} AGEB desde {host}"
    raise RuntimeError(
        "ningún servicio respondió ("
        + "; ".join(tried)
        + "). Descarga 'Indicadores a nivel AGEB' (GeoJSON) de "
        "https://www.atlas.cdmx.gob.mx/descargas/ y ponlo en data/raw/hazards/"
    )


def _read() -> gpd.GeoDataFrame:
    if RAW_FILE.exists():
        return gpd.read_file(RAW_FILE)
    for p in sorted(RAW.glob("*")):
        if p.suffix.lower() == ".zip":
            folder = extract(p)
            shp = next(folder.rglob("*.shp"), None) or next(folder.rglob("*.gpkg"), None)
            if shp:
                return gpd.read_file(shp)
        if p.suffix.lower() in {".gpkg", ".shp"}:
            return gpd.read_file(p)
    raise FileNotFoundError("No hay datos de peligros: corre `make ingest LAYER=hazards`.")


def process() -> None:
    raw = _read()
    raw.columns = [c.upper() if c != raw.geometry.name else c for c in raw.columns]
    missing = [f for f in [*FIELDS, "CVEGEO"] if f not in raw.columns]
    if missing:
        raise ValueError(f"faltan campos en los datos de peligros: {missing}")
    if raw.crs is None:
        raw = raw.set_crs(CRS_WGS84)
    ageb = raw[raw["CVEGEO"].astype(str).str.startswith(CVEGEO_MUN)].to_crs(CRS_WGS84)
    if ageb.empty:
        raise ValueError(f"ningún AGEB con CVEGEO {CVEGEO_MUN}* en los datos de peligros")

    for src, dst in FIELDS.items():
        ageb[dst] = to_unit(ageb[src])
    cols = list(FIELDS.values())

    grid = boundaries.grid()
    pieces = gpd.overlay(
        ageb[["CVEGEO", "geometry"]].to_crs(CRS_METRIC),
        grid[["h3_index", "geometry"]].to_crs(CRS_METRIC),
        how="intersection",
        keep_geom_type=True,
    )
    pieces["weight"] = pieces.area
    per_cell = weighted_mean(
        pd.DataFrame(pieces[["CVEGEO", "h3_index", "weight"]]),
        pd.DataFrame(ageb[["CVEGEO", *cols]]),
        source="CVEGEO",
        target="h3_index",
        cols=cols,
    )

    out = grid[["h3_index"]].merge(per_cell, on="h3_index", how="left")
    # Celdas sin AGEB urbano (p. ej. el parque Tezozómoc): mediana de la alcaldía
    out[cols] = out[cols].fillna(out[cols].median())
    out["risk"] = 0.5 * out[["seismic", "flood"]].mean(axis=1)
    out = out.round(3)

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "hazards_h3.parquet", index=False)
    db.write_layer(out, "hazards")
    print(
        f"hazards: {len(ageb)} AGEB -> {len(out)} celdas; riesgo medio {out['risk'].mean():.2f} "
        f"(máx. {out['risk'].max():.2f}); valores de SISMO: "
        f"{sorted(map(str, ageb['SISMO'].dropna().unique()))[:6]}"
    )
