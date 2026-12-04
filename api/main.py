"""API de solo lectura sobre PostGIS. Cada petición lee la base; no hay estado en memoria.

GET /health           la base responde
GET /layers           tablas de capas y sus campos numéricos
GET /hexes?layer=...  cuadrícula H3 unida con una capa, en GeoJSON
GET /boundary         contorno de Azcapotzalco, en GeoJSON
GET /weights          variables y pesos por omisión de cada perfil
GET /score            calificación recalculada con pesos propios, en GeoJSON
GET /catchment        área de influencia a pie o en auto desde un punto, con resumen
"""

from __future__ import annotations

import json
import os
import threading
from contextlib import asynccontextmanager
from typing import Literal

import h3
import routing
import weights as W
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import Response
from psycopg import sql
from psycopg_pool import ConnectionPool, PoolTimeout

DATABASE_URL = os.environ.get("DATABASE_URL", "postgresql://sitio:sitio@localhost:5433/sitio")

# Un pool pequeño por proceso worker. Acotado: una ráfaga de peticiones espera una
# conexión en lugar de abrir una por petición.
H3_RES = 9
pool = ConnectionPool(DATABASE_URL, min_size=1, max_size=5, open=False, timeout=10)


@asynccontextmanager
async def lifespan(_: FastAPI):
    pool.open()
    yield
    pool.close()


app = FastAPI(title="sitio-cdmx", lifespan=lifespan)


@app.exception_handler(PoolTimeout)
def pool_exhausted(_, __) -> Response:
    """Pool saturado: 503 con Retry-After en lugar de un 500. Es la respuesta correcta de
    un recurso acotado bajo sobrecarga, y el cliente sabe que puede reintentar."""
    return Response("pool de conexiones saturado", status_code=503, headers={"Retry-After": "1"})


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


@app.get("/weights")
def get_weights() -> dict:
    return {"features": W.FEATURES, "labels": W.LABELS, "defaults": W.DEFAULTS}


@app.get("/score")
def score_with_weights(
    profile: Literal["retail", "industrial"] = "retail",
    pop_walk: float | None = None,
    workforce_drive: float | None = None,
    dist_primary_m: float | None = None,
    competition: float | None = None,
    street_activity: float | None = None,
    large_share: float | None = None,
    coverage: float | None = None,
) -> Response:
    """Pesos que falten toman el valor por omisión del perfil; luego se reescalan a suma 1."""
    given = {
        "pop_walk": pop_walk, "workforce_drive": workforce_drive,
        "dist_primary_m": dist_primary_m, "competition": competition,
        "street_activity": street_activity, "large_share": large_share, "coverage": coverage,
    }  # fmt: skip
    raw = {k: (v if v is not None else W.DEFAULTS[profile][k]) for k, v in given.items()}
    try:
        w = W.normalize(raw)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from None

    terms = sql.SQL(" + ").join(
        sql.SQL("%s * coalesce(s.{}, 0.5)").format(sql.Identifier(f"z_{k}")) for k in W.FEATURES
    )
    q = sql.SQL("""
        WITH scored AS (
          SELECT g.h3_index, g.geometry, s.risk, 100 * ({terms}) AS base
          FROM h3_grid g JOIN layer_score s USING (h3_index)
        )
        SELECT json_build_object(
          'type', 'FeatureCollection',
          'weights', %s::json,
          'features', coalesce(json_agg(json_build_object(
            'type', 'Feature', 'id', h3_index,
            'geometry', ST_AsGeoJSON(geometry, 6)::json,
            'properties', json_build_object(
              'h3_index', h3_index,
              'score', round((base * (1 - coalesce(risk, 0)))::numeric, 1),
              'base', round(base::numeric, 1),
              'risk', risk)
          )), '[]'::json)
        )::text
        FROM scored
    """).format(terms=terms)
    params = [w[k] for k in W.FEATURES] + [json.dumps(w)]
    with pool.connection() as conn:
        (body,) = conn.execute(q, params).fetchone()
    return _geojson(body)


# La red vial se carga una vez por proceso y la primera petición la construye. Varias
# peticiones pueden llegar a la vez en hilos distintos del mismo proceso: el candado
# protege solo la construcción (la región crítica), no cada búsqueda.
_net: routing.Network | None = None
_net_lock = threading.Lock()


def network() -> routing.Network:
    global _net
    if _net is None:
        with _net_lock:
            if _net is None:  # otro hilo pudo construirla mientras esperábamos
                q = """
                    SELECT u, v, length, highway,
                           ST_X(ST_StartPoint(geometry)), ST_Y(ST_StartPoint(geometry)),
                           ST_X(ST_EndPoint(geometry)), ST_Y(ST_EndPoint(geometry))
                    FROM roads_edges
                """
                with pool.connection() as conn:
                    _net = routing.Network.from_rows(conn.execute(q).fetchall())
    return _net


@app.get("/catchment")
def catchment(
    lat: float = Query(..., ge=19.40, le=19.56),
    lng: float = Query(..., ge=-99.26, le=-99.10),
    minutes: float = Query(15, gt=0, le=30),
    mode: Literal["walk", "drive"] = "walk",
) -> Response:
    """Polígono alcanzable desde (lat, lng) en `minutes`, con población, comercios y
    calificación media de las celdas que toca."""
    net = network()
    start = net.nearest_node(lng, lat)
    times = routing.reachable(net, start, minutes * 60, mode)
    if len(times) < 3:
        raise HTTPException(422, "el punto está fuera de la red vial")
    # Celdas H3 que contienen algún nodo alcanzado. Se calcula aquí y no con un polígono
    # en PostGIS: la consulta queda en buscar <= 317 celdas por índice, así cada petición
    # ocupa su conexión del pool solo unos milisegundos.
    cells = sorted({h3.latlng_to_cell(net.coords[n][1], net.coords[n][0], H3_RES) for n in times})
    q = """
        WITH cells AS (
          SELECT g.h3_index, g.geometry FROM h3_grid g WHERE g.h3_index = ANY(%s)
        )
        SELECT json_build_object(
          'type', 'Feature',
          'geometry', ST_AsGeoJSON((SELECT ST_Union(geometry) FROM cells), 6)::json,
          'properties', json_build_object(
            'mode', %s::text, 'minutes', %s::float8, 'nodes', %s::int,
            'cells', (SELECT count(*) FROM cells),
            'population', (SELECT round(coalesce(sum(c.pobtot), 0)) FROM layer_census c
                           JOIN cells USING (h3_index)),
            'establishments', (SELECT coalesce(sum(d.est_total), 0) FROM layer_denue d
                               JOIN cells USING (h3_index)),
            'retail_score', (SELECT round(avg(s.retail_score)::numeric, 1) FROM layer_score s
                             JOIN cells USING (h3_index)),
            'industrial_score', (SELECT round(avg(s.industrial_score)::numeric, 1)
                                 FROM layer_score s JOIN cells USING (h3_index)),
            'h3_cells', (SELECT json_agg(h3_index) FROM cells))
        )::text
    """
    with pool.connection() as conn:
        (body,) = conn.execute(q, (cells, mode, minutes, len(times))).fetchone()
    return _geojson(body)
