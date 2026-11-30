"""Read-only API over PostGIS. Every request reads the database; no state in memory.

GET /health           database reachable
GET /layers           layer tables and their numeric fields
GET /hexes?layer=...  H3 grid joined with one layer, as GeoJSON
GET /boundary         Azcapotzalco outline, as GeoJSON
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from psycopg import sql
from psycopg_pool import ConnectionPool

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://sitio:sitio@localhost:5433/sitio")

# One small pool per worker process. Bounded: a burst of requests waits for a
# connection instead of opening one per request.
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
    # The table name can't be a bound parameter, so it is checked against the
    # catalogue and then quoted as an identifier: no user text reaches the SQL.
    if layer not in _layers():
        raise HTTPException(404, f"unknown layer {layer!r}")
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
        raise HTTPException(404, "run the boundaries layer first")
    return _geojson(row[0])
