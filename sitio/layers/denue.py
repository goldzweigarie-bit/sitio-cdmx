"""Capa 4: unidades económicas del DENUE (INEGI), contadas por celda H3.

La ingesta recorre por páginas todos los establecimientos registrados en
Azcapotzalco con BuscarAreaAct, varias páginas en vuelo a la vez
(ver denue_api.fetch_pages). Requiere DENUE_TOKEN en .env
(gratis: https://www.inegi.org.mx/app/api/denue/tokenVerify/tokenverify.html).

Salida: layer_denue, por celda
  est_total, est_<categoría>               establecimientos por categoría SCIAN
  emp_total, emp_retail, emp_industrial    personal ocupado estimado a partir del estrato
"""

from __future__ import annotations

import json
import os
from datetime import UTC, datetime

import pandas as pd

from .. import db
from ..config import CLEAN_DIR, DOWNLOAD_CONCURRENCY, H3_RES, MUN, RAW_DIR, STATE
from ..denue_api import (
    CATEGORIES,
    INDUSTRIAL,
    RETAIL,
    categorize,
    estrato_midpoint,
    fetch_pages,
    page_url,
)
from ..download import FetchError, fetch_json
from . import boundaries

DOWNLOADS: list[str] = []  # API, no archivo: ver afetch
RAW = RAW_DIR / "denue"
PAGES = RAW / "pages"
OUT = CLEAN_DIR / "denue"
PAGE_SIZE = int(os.getenv("DENUE_PAGE_SIZE", "1000"))


def _token() -> str:
    token = os.getenv("DENUE_TOKEN", "").strip()
    if not token:
        raise RuntimeError("DENUE_TOKEN está vacío: agrégalo a .env")
    return token


async def afetch(force: bool = False):
    """-> (mensaje, eventos de la traza). Lo llama el paso de ingesta de la CLI."""
    import httpx

    if any(PAGES.glob("p*.json")) and not force:
        return f"{PAGES} ya tiene páginas, se omite (--force para actualizar)", []
    token = _token()

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(90.0, connect=20.0),
        headers={"User-Agent": "sitio-cdmx/0.1 (open-data research)"},
    ) as client:

        async def fetch_page(page: int) -> list:
            url = page_url(STATE, MUN, page, PAGE_SIZE, token)
            data = await fetch_json(client, url, label=f"DENUE página {page}")
            return data if isinstance(data, list) else []  # sin resultados -> no es lista

        pages, events = await fetch_pages(
            fetch_page, page_size=PAGE_SIZE, limit=DOWNLOAD_CONCURRENCY
        )

    PAGES.mkdir(parents=True, exist_ok=True)
    for old in PAGES.glob("p*.json"):
        old.unlink()
    for page, rows in pages.items():
        (PAGES / f"p{page:04d}.json").write_text(json.dumps(rows, ensure_ascii=False))
    n = sum(len(r) for r in pages.values())
    manifest = {
        "query": page_url(STATE, MUN, 0, PAGE_SIZE, "<token>"),
        "pages": len(pages),
        "records": n,
        "downloaded_at": datetime.now(UTC).isoformat(),
    }
    (RAW / "manifest.json").write_text(json.dumps(manifest, indent=2))
    if n == 0:
        raise FetchError("el DENUE no devolvió registros: revisa el token")
    return f"{n} establecimientos en {len(pages)} páginas", events


def load_records() -> pd.DataFrame:
    rows = [r for f in sorted(PAGES.glob("p*.json")) for r in json.loads(f.read_text())]
    if not rows:
        raise FileNotFoundError(
            "No hay páginas del DENUE: corre primero `make ingest LAYER=denue`."
        )
    df = pd.DataFrame(rows).drop_duplicates("Id")
    df["lat"] = pd.to_numeric(df["Latitud"], errors="coerce")
    df["lng"] = pd.to_numeric(df["Longitud"], errors="coerce")
    df["category"] = categorize(df["CLASE_ACTIVIDAD_ID"])
    df["employees"] = estrato_midpoint(df["Estrato"])
    return df.dropna(subset=["lat", "lng"])


def process() -> None:
    import h3

    df = load_records()
    df["h3_index"] = [
        h3.latlng_to_cell(lat, lng, H3_RES) for lat, lng in zip(df["lat"], df["lng"], strict=True)
    ]
    grid = boundaries.grid()
    on_grid = df["h3_index"].isin(grid["h3_index"])

    names = [name for name, _ in CATEGORIES] + ["other"]
    counts = (
        pd.crosstab(df.loc[on_grid, "h3_index"], df.loc[on_grid, "category"])
        .reindex(columns=names, fill_value=0)
        .add_prefix("est_")
    )
    counts["est_total"] = counts.sum(axis=1)

    emp = df[on_grid].groupby("h3_index")
    employment = pd.DataFrame(
        {
            "emp_total": emp["employees"].sum(),
            "emp_retail": df[on_grid & df["category"].isin(RETAIL)]
            .groupby("h3_index")["employees"]
            .sum(),
            "emp_industrial": df[on_grid & df["category"].isin(INDUSTRIAL)]
            .groupby("h3_index")["employees"]
            .sum(),
        }
    )

    out = grid[["h3_index"]].merge(
        counts.join(employment, how="outer").reset_index(), on="h3_index", how="left"
    )
    value_cols = [c for c in out.columns if c != "h3_index"]
    out[value_cols] = out[value_cols].fillna(0)
    est_cols = [c for c in value_cols if c.startswith("est_")]
    out[est_cols] = out[est_cols].astype(int)
    out = out.round(1)

    OUT.mkdir(parents=True, exist_ok=True)
    # Sin datos de contacto: no hacen falta para el análisis.
    df.drop(columns=["Telefono", "Correo_e", "Sitio_internet"], errors="ignore").to_parquet(
        OUT / "establishments.parquet", index=False
    )
    out.to_parquet(OUT / "denue_h3.parquet", index=False)
    db.write_layer(out, "denue")

    by_cat = df.loc[on_grid, "category"].value_counts().to_dict()
    print(
        f"denue: {len(df)} establecimientos, {int(on_grid.sum())} en la cuadrícula, "
        f"{len(df) - int(on_grid.sum())} fuera; {int(out['emp_total'].sum()):,} personas "
        f"ocupadas (estimado); por categoría {by_cat}"
    )
