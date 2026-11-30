"""API de solo lectura sobre PostGIS. Cada petición lee la base; no hay estado en memoria.

GET /health           la base responde
GET /layers           tablas de capas y sus campos numéricos
GET /hexes?layer=...  cuadrícula H3 unida con una capa, en GeoJSON
GET /boundary         contorno de Azcapotzalco, en GeoJSON
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from psycopg import sql
from psycopg_pool import ConnectionPool

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://sitio:sitio@localhost:5433/sitio")

# Un pool pequeño por proceso worker. Acotado: una ráfaga de peticiones espera una
# conexión en lugar de abrir una por petición.
pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=5, open=False)


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open()
    yield
    pool.close()


app = FastAPI(title="sitio-cdmx", lifespan=lifespan)

NUMERIC = ("smallint", "integer", "bigint", "real", "double precision", "numeric")


def _layers() -> dict[str, list[str]]:
    q = """
        SELECT table_name, column_name
        FROM information_schema.columns
        WHERE table_schema = 'public' AND table_name LIKE 'layer\\_%%'
          AND data_type = ANY(%s)
        ORDER BY table_name, ordinal_position
    """
    out: dict[str, list[str]] = {}
    with pool.connection() as conn:
        for table, column in conn.execute(q, (list(NUMERIC),)):
            out.setdefault(table.removeprefix("layer_"), []).append(column)
    return out


def _geojson(body: str) -> Response:
    return Response(content=body, media_type="application/geo+json")


@app.get("/health")
def health() -> dict:
    with pool.connection() as conn:
        conn.execute("SELECT 1")
    return {"status": "ok"}


@app.get("/layers")
def layers() -> dict[str, list[str]]:
    return _layers()


@app.get("/hexes")
def hexes(layer: str = Query(..., pattern=r"^[a-z0-9_]+$")) -> Response:
    # El nombre de la tabla no puede ser un parámetro, así que se valida contra el
    # catálogo y luego se cita como identificador: ningún texto del usuario llega al SQL.
    if layer not in _layers():
        raise HTTPException(404, f"capa desconocida {layer!r}")
    q = sql.SQL("""
        SELECT json_build_object(
          'type', 'FeatureCollection',
          'features', coalesce(json_agg(json_build_object(
            'type', 'Feature',
            'id', g.h3_index,
            'geometry', ST_AsGeoJSON(g.geometry, 6)::json,
            'properties', coalesce(to_jsonb(l), '{{}}'::jsonb)
                          || jsonb_build_object('h3_index', g.h3_index,
                                                'share_inside', g.share_inside)
          )), '[]'::json)
        )::text
        FROM h3_grid g
        LEFT JOIN {table} l USING (h3_index)
    """).format(table=sql.Identifier(f"layer_{layer}"))
    with pool.connection() as conn:
        (body,) = conn.execute(q).fetchone()
    return _geojson(body)


@app.get("/boundary")
def boundary() -> Response:
    q = """
        SELECT json_build_object('type', 'Feature',
                                 'properties', json_build_object('name', "NOMGEO"),
                                 'geometry', ST_AsGeoJSON(geometry, 6)::json)::text
        FROM boundary_alcaldia LIMIT 1
    """
    with pool.connection() as conn:
        row = conn.execute(q).fetchone()
    if row is None:
        raise HTTPException(404, "corre primero la capa boundaries")
    return _geojson(row[0])
