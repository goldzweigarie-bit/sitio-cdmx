"""Capa 8: imágenes de calle de Mapillary (cobertura y muestra por celda H3).

La ingesta tiene tres etapas, todas asíncronas con un semáforo que limita las
peticiones en vuelo, y cada una queda en la traza de Gantt:

  1. teselas de cobertura (zoom 14) que cubren la alcaldía -> puntos de imágenes
  2. muestra: hasta PER_CELL imágenes recientes por celda (sin panorámicas),
     con un tope de MAX_IMAGES -> URL de la miniatura de cada una (Graph API)
  3. descarga de las miniaturas a data/raw/streetview/img/

Requiere MAPILLARY_TOKEN en .env (token de cliente, empieza con MLY|).

Salida: layer_streetview, por celda
  n_images        imágenes de Mapillary en la celda (cobertura)
  n_sampled       imágenes descargadas para segmentar
  newest_year     año de la imagen más reciente
Si existe la segmentación (python -m sitio.segment), además:
  green_view, sidewalk, building_view, sky_view, cars, pedestrian
                  proporción media de píxeles por clase en las imágenes de la celda
"""

from __future__ import annotations

import json
import os
import time
from datetime import UTC, datetime

import pandas as pd

from .. import db
from ..config import CLEAN_DIR, CRS_METRIC, CRS_WGS84, DOWNLOAD_CONCURRENCY, H3_RES, RAW_DIR
from ..download import FetchError, TraceEvent, fetch_json, gather_bounded
from ..mapillary_api import (
    IMAGE_URL,
    TILE_URL,
    ZOOM,
    decode_points,
    sample_per_cell,
    tiles_for_bbox,
)
from . import boundaries

DOWNLOADS: list[str] = []  # API, no archivo: ver afetch
RAW = RAW_DIR / "streetview"
IMG = RAW / "img"
POINTS = RAW / "points.parquet"
SAMPLE = RAW / "sample.parquet"
OUT = CLEAN_DIR / "streetview"
PER_CELL = int(os.getenv("STREETVIEW_PER_CELL", "10"))
MAX_IMAGES = int(os.getenv("STREETVIEW_MAX_IMAGES", "3000"))
THUMB = os.getenv("STREETVIEW_THUMB", "thumb_1024_url")
LIMIT = max(DOWNLOAD_CONCURRENCY, 8)
# columna en layer_streetview -> clase (o suma de clases) de la segmentación
SEG_COLS = {
    "green_view": "vegetation",
    "sidewalk": "sidewalk",
    "building_view": "building",
    "sky_view": "sky",
    "cars": "car",
    "pedestrian": "pedestrian",
}


def _token() -> str:
    token = os.getenv("MAPILLARY_TOKEN", "").strip().strip("'\"")
    if not token:
        raise RuntimeError("MAPILLARY_TOKEN está vacío: agrégalo a .env")
    return token


def _shift(events: list[TraceEvent], offset: float, stage: str) -> list[TraceEvent]:
    for e in events:
        e.start += offset
        e.end += offset
        e.name = f"{stage} {e.name}"
    return events


async def afetch(force: bool = False):
    """-> (mensaje, eventos de la traza). Lo llama el paso de ingesta de la CLI."""
    import h3
    import httpx

    if SAMPLE.exists() and any(IMG.glob("*.jpg")) and not force:
        return f"{IMG} ya tiene imágenes, se omite (--force para actualizar)", []
    token = _token()
    area = boundaries.alcaldia().to_crs(CRS_METRIC).buffer(100).to_crs(CRS_WGS84)
    west, south, east, north = area.total_bounds
    grid_cells = set(boundaries.grid()["h3_index"])
    t0 = time.perf_counter()
    events: list[TraceEvent] = []
    headers = {"User-Agent": "sitio-cdmx/0.1 (open-data research)"}

    async with httpx.AsyncClient(
        timeout=httpx.Timeout(60.0, connect=20.0), headers=headers
    ) as client:
        # 1. Teselas de cobertura
        tiles = tiles_for_bbox(west, south, east, north, ZOOM)

        async def get_tile(t):
            url = TILE_URL.format(z=t.z, x=t.x, y=t.y, token=token)
            resp = await client.get(url)
            if resp.status_code == 404:
                return []
            if resp.status_code != 200:
                raise FetchError(f"tesela {t.z}/{t.x}/{t.y}: HTTP {resp.status_code}")
            return decode_points(resp.content, t.x, t.y, t.z)

        offset = time.perf_counter() - t0
        results, trace = await gather_bounded(
            tiles, get_tile, limit=LIMIT, name=lambda t: f"{t.x}/{t.y}"
        )
        events += _shift(trace, offset, "tesela")
        errors = [r for r in results if isinstance(r, BaseException)]
        if errors:
            raise errors[0]
        pts = pd.DataFrame([p for r in results for p in r])
        if pts.empty:
            raise FetchError("las teselas no traen imágenes: revisa el token")
        if pts["id"].dtype.kind == "f":  # un id flotante perdió dígitos: la API no lo encontrará
            raise FetchError("los id de las teselas llegaron como flotantes")
        pts["id"] = pts["id"].astype("int64").astype(str)
        pts = pts.drop_duplicates("id")
        pts["h3_index"] = [
            h3.latlng_to_cell(la, lo, H3_RES) for la, lo in zip(pts["lat"], pts["lng"], strict=True)
        ]
        pts = pts[pts["h3_index"].isin(grid_cells)]
        if "is_pano" in pts.columns:
            pts = pts[~pts["is_pano"].fillna(False).astype(bool)]
        RAW.mkdir(parents=True, exist_ok=True)
        pts.to_parquet(POINTS, index=False)

        # 2. Muestra por celda y URL de las miniaturas
        sample = sample_per_cell(pts, PER_CELL, MAX_IMAGES)

        async def get_url(image_id):
            url = IMAGE_URL.format(id=image_id, fields=THUMB, token=token)
            data = await fetch_json(client, url, label=f"imagen {image_id}")
            return data.get(THUMB)

        offset = time.perf_counter() - t0
        urls, trace = await gather_bounded(
            list(sample["id"]), get_url, limit=LIMIT, name=lambda i: f"url {i}"
        )
        events += _shift(trace, offset, "metadatos")
        sample["thumb_url"] = [u if isinstance(u, str) else None for u in urls]
        failed = [u for u in urls if isinstance(u, BaseException)]
        sample = sample.dropna(subset=["thumb_url"])
        if sample.empty:
            detail = f" Primer error: {failed[0]}" if failed else ""
            raise FetchError(
                f"0 de {len(urls)} imágenes devolvieron miniatura: el token lee las teselas "
                f"pero no la API de imágenes.{detail}"
            )
        if failed:
            print(f"aviso: {len(failed)} de {len(urls)} imágenes sin miniatura")

        # 3. Descarga de miniaturas
        IMG.mkdir(parents=True, exist_ok=True)

        async def get_image(row):
            path = IMG / f"{row.id}.jpg"
            if path.exists() and not force:
                return path.stat().st_size
            resp = await client.get(row.thumb_url, follow_redirects=True)
            if resp.status_code != 200:
                raise FetchError(f"miniatura {row.id}: HTTP {resp.status_code}")
            path.write_bytes(resp.content)
            return len(resp.content)

        offset = time.perf_counter() - t0
        sizes, trace = await gather_bounded(
            list(sample.itertuples(index=False)), get_image, limit=LIMIT, name=lambda r: str(r.id)
        )
        events += _shift(trace, offset, "imagen")

    ok = pd.Series(
        [not isinstance(s, BaseException) for s in sizes], index=sample.index, dtype=bool
    )
    sample = sample[ok].drop(columns="thumb_url")  # las URL firmadas caducan: no se guardan
    sample.to_parquet(SAMPLE, index=False)
    mb = sum(s for s in sizes if not isinstance(s, BaseException)) / 1e6
    (RAW / "manifest.json").write_text(
        json.dumps(
            {
                "tiles": len(tiles),
                "images_in_grid": len(pts),
                "sampled": len(sample),
                "failed_downloads": int((~ok).sum()),
                "megabytes": round(mb, 1),
                "per_cell": PER_CELL,
                "max_images": MAX_IMAGES,
                "thumb": THUMB,
                "downloaded_at": datetime.now(UTC).isoformat(),
            },
            indent=2,
        )
    )
    return (
        f"{len(tiles)} teselas, {len(pts)} imágenes en la cuadrícula, "
        f"{len(sample)} descargadas ({mb:.0f} MB, {int((~ok).sum())} fallidas)"
    ), events


def process() -> None:
    if not POINTS.exists():
        raise FileNotFoundError("Corre primero `make ingest LAYER=streetview`.")
    pts = pd.read_parquet(POINTS)
    sample = pd.read_parquet(SAMPLE) if SAMPLE.exists() else pts.iloc[0:0]
    grid = boundaries.grid()

    pts["year"] = pd.to_datetime(pts["captured_at"], unit="ms", errors="coerce").dt.year
    per_cell = pd.DataFrame(
        {
            "n_images": pts.groupby("h3_index").size(),
            "newest_year": pts.groupby("h3_index")["year"].max(),
            "n_sampled": sample.groupby("h3_index").size(),
        }
    )
    out = grid[["h3_index"]].merge(per_cell.reset_index(), on="h3_index", how="left")
    out[["n_images", "n_sampled"]] = out[["n_images", "n_sampled"]].fillna(0).astype(int)

    # Proporciones por clase de la segmentación (sitio/segment.py), promediadas por celda
    seg_path = OUT / "segmentation.parquet"
    n_seg = 0
    if seg_path.exists():
        seg = pd.read_parquet(seg_path)
        seg["id"] = seg["id"].astype(str)
        sample["id"] = sample["id"].astype(str)
        seg = seg.merge(sample[["id", "h3_index"]], on="id", how="inner")
        n_seg = len(seg)
        seg["pedestrian"] = seg["sidewalk"] + seg["person"]
        means = seg.groupby("h3_index")[list(SEG_COLS.values())].mean()
        means = means.rename(columns={v: k for k, v in SEG_COLS.items()}).reset_index()
        out = out.merge(means, on="h3_index", how="left").round(4)

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "streetview_h3.parquet", index=False)
    db.write_layer(out, "streetview")

    covered = int((out["n_images"] > 0).sum())
    print(
        f"streetview: {len(pts)} imágenes en la cuadrícula; {covered} de {len(out)} celdas con "
        f"cobertura ({covered / len(out):.0%}); {int(out['n_sampled'].sum())} descargadas; "
        f"año más reciente: mediana {out['newest_year'].median():.0f}; "
        f"{n_seg} imágenes segmentadas"
        + ("" if n_seg else " (corre `python -m sitio.segment` para agregar las clases)")
    )
