"""Exporta el tablero como sitio estático para GitHub Pages.

Lee la API en marcha (las mismas respuestas que ve el mapa) y escribe en web/data/:

  grid.geojson      celdas H3 con su geometría, h3_index y share_inside
  values.json       {capa: {h3_index: {campo: valor}}}, sin geometría
  layers.json       capas y campos numéricos, como GET /layers
  weights.json      variables, etiquetas y pesos por omisión, como GET /weights
  boundary.geojson  contorno de la alcaldía, como GET /boundary
  meta.json         fecha de la exportación y número de celdas

En GitHub Pages, web/static.js lee estos archivos y recalcula la calificación en el
navegador con la misma fórmula que GET /score. Las áreas de influencia no se exportan:
necesitan la red vial y la API, así que solo funcionan al correr el proyecto localmente.

Uso: make up && make static
"""

from __future__ import annotations

import argparse
import json
from datetime import UTC, datetime
from pathlib import Path

import httpx

GRID_FIELDS = ("h3_index", "share_inside")
OUT = Path(__file__).resolve().parents[1] / "web" / "data"


def split_hexes(fc: dict) -> tuple[list[dict], dict[str, dict]]:
    """Una respuesta de GET /hexes -> (celdas con geometría, {h3_index: valores de la capa}).

    La geometría y los campos de la cuadrícula van una sola vez en grid.geojson; cada capa
    guarda solo sus valores, así el sitio no repite la geometría por capa.
    """
    grid, values = [], {}
    for f in fc["features"]:
        props = f["properties"]
        h3 = props["h3_index"]
        grid.append(
            {
                "type": "Feature",
                "id": h3,
                "geometry": f["geometry"],
                "properties": {k: props.get(k) for k in GRID_FIELDS},
            }
        )
        values[h3] = {k: v for k, v in props.items() if k not in GRID_FIELDS}
    return grid, values


def _write(path: Path, obj) -> int:
    text = json.dumps(obj, ensure_ascii=False, separators=(",", ":"))
    path.write_text(text, encoding="utf-8")
    return len(text.encode())


def export(api: str, out: Path) -> None:
    out.mkdir(parents=True, exist_ok=True)
    with httpx.Client(base_url=api, timeout=120) as client:

        def get(path: str, **params):
            r = client.get(path, params=params)
            r.raise_for_status()
            return r.json()

        layers = get("/layers")
        weights = get("/weights")
        boundary = get("/boundary")
        grid, values = None, {}
        for name in layers:
            cells, values[name] = split_hexes(get("/hexes", layer=name))
            grid = grid or cells

    if not grid:
        raise SystemExit("la API no devolvió celdas: corre primero `make all`")
    files = {
        "grid.geojson": {"type": "FeatureCollection", "features": grid},
        "values.json": values,
        "layers.json": layers,
        "weights.json": weights,
        "boundary.geojson": boundary,
        "meta.json": {
            "exported_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "cells": len(grid),
            "layers": sorted(layers),
        },
    }
    total = 0
    for name, obj in files.items():
        size = _write(out / name, obj)
        total += size
        print(f"{name:18} {size / 1024:8.1f} KB")
    print(f"{len(grid)} celdas, {len(layers)} capas, {total / 1024:.0f} KB en {out}")


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--api", default="http://api:8000")
    ap.add_argument("--out", type=Path, default=OUT)
    args = ap.parse_args()
    export(args.api, args.out)


if __name__ == "__main__":
    main()
