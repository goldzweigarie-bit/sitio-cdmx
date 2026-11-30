"""Capa 3: red vial transitable en auto de OpenStreetMap (vía OSMnx).

Salidas
  roads_edges   todos los tramos, guardados para calcular áreas de influencia después
  layer_roads   por celda H3: km de vialidad, km de vías primarias, intersecciones, densidades
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd
import shapely

from .. import db
from ..config import CLEAN_DIR, CRS_METRIC, CRS_WGS84, RAW_DIR
from . import boundaries

DOWNLOADS: list[str] = []  # no es un archivo: se obtiene por la API de Overpass
RAW = RAW_DIR / "roads"
GRAPHML = RAW / "drive.graphml"
OUT = CLEAN_DIR / "roads"
BUFFER_M = 1000  # las vías justo afuera del límite importan para el acceso
PRIMARY = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}


def fetch(force: bool = False) -> str:
    """Descarga bloqueante de Overpass; la CLI la corre en un hilo."""
    import osmnx as ox

    if GRAPHML.exists() and not force:
        return f"{GRAPHML} ya existe, se omite"
    RAW.mkdir(parents=True, exist_ok=True)
    ox.settings.use_cache = True
    ox.settings.cache_folder = str(RAW / "cache")

    area = boundaries.alcaldia().to_crs(CRS_METRIC).buffer(BUFFER_M).to_crs(CRS_WGS84)
    graph = ox.graph_from_polygon(area.union_all(), network_type="drive")
    ox.save_graphml(graph, GRAPHML)
    return f"{graph.number_of_nodes()} nodos, {graph.number_of_edges()} tramos"


def _first(value) -> str:
    """Las etiquetas de OSM pueden ser listas tras simplificar; se queda la primera."""
    if isinstance(value, list):
        return str(value[0])
    return str(value)


def process() -> None:
    import osmnx as ox

    graph = ox.load_graphml(GRAPHML)
    nodes, edges = ox.graph_to_gdfs(graph)
    edges = edges.reset_index()[["u", "v", "key", "highway", "length", "geometry"]]
    edges["highway"] = edges["highway"].map(_first)

    grid = boundaries.grid()
    grid_m = grid[["h3_index", "area_km2", "geometry"]].to_crs(CRS_METRIC)
    edges_m = edges.to_crs(CRS_METRIC)

    # Qué tramo toca qué celda y luego la longitud exacta dentro de cada celda,
    # calculada para todos los pares a la vez (shapely vectorizado, sin bucle en Python).
    pairs = gpd.sjoin(edges_m, grid_m, predicate="intersects", how="inner")
    cell_geoms = grid_m.geometry.values[pairs["index_right"].to_numpy()]
    pairs["km"] = shapely.length(shapely.intersection(pairs.geometry.values, cell_geoms)) / 1000
    pairs["primary_km"] = pairs["km"].where(pairs["highway"].isin(PRIMARY), 0.0)
    per_cell = pairs.groupby("h3_index", as_index=False)[["km", "primary_km"]].sum()

    # Intersecciones: nodos donde se juntan 3 o más calles
    junctions = nodes[nodes["street_count"] >= 3].to_crs(CRS_METRIC)
    hits = gpd.sjoin(junctions[["geometry"]], grid_m, predicate="within", how="inner")
    per_cell_j = hits.groupby("h3_index").size().rename("intersections").reset_index()

    out = (
        grid[["h3_index", "area_km2"]]
        .merge(per_cell, on="h3_index", how="left")
        .merge(per_cell_j, on="h3_index", how="left")
        .fillna({"km": 0.0, "primary_km": 0.0, "intersections": 0})
        .rename(columns={"km": "road_km"})
    )
    out["road_density_km_km2"] = out["road_km"] / out["area_km2"]
    out["intersections_km2"] = out["intersections"] / out["area_km2"]
    out["intersections"] = out["intersections"].astype(int)
    out = out.drop(columns="area_km2").round(3)

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "roads_h3.parquet", index=False)
    edges.to_parquet(OUT / "edges.parquet", index=False)
    db.write_geo(gpd.GeoDataFrame(edges, crs=CRS_WGS84), "roads_edges")
    db.write_layer(pd.DataFrame(out), "roads")
    print(
        f"roads: {len(edges)} tramos, {pairs['km'].sum():.0f} km en la cuadrícula, "
        f"{int(out['intersections'].sum())} intersecciones"
    )
