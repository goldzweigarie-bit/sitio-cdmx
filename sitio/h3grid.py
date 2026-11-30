"""La cuadrícula de análisis: hexágonos H3 que cubren el área de estudio."""

from __future__ import annotations

import geopandas as gpd
import h3
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from .config import CRS_METRIC, CRS_WGS84


def cell_polygon(cell: str) -> Polygon:
    """Celda H3 -> polígono de shapely en orden (lng, lat)."""
    return Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(cell)])


def build_grid(area: BaseGeometry, res: int, buffer_m: float = 300.0) -> gpd.GeoDataFrame:
    """Todas las celdas H3 de resolución `res` que tocan `area` (WGS84).

    El polyfill de H3 solo conserva las celdas cuyo centro cae dentro del polígono, y
    pierde las del borde. Ampliar primero el polígono y luego quedarse con las celdas
    que tocan el límite real da cobertura completa. `share_inside` es la parte de cada
    celda dentro del área (1.0 en las interiores); sirve para calcular densidades
    solo sobre el suelo que cuenta.
    """
    area_m = gpd.GeoSeries([area], crs=CRS_WGS84).to_crs(CRS_METRIC)
    buffered = area_m.buffer(buffer_m).to_crs(CRS_WGS84).iloc[0]

    cells = sorted(h3.geo_to_cells(buffered, res))
    grid = gpd.GeoDataFrame(
        {"h3_index": cells}, geometry=[cell_polygon(c) for c in cells], crs=CRS_WGS84
    )

    grid_m = grid.to_crs(CRS_METRIC)
    inside = grid_m.intersection(area_m.iloc[0])
    grid["area_km2"] = grid_m.area / 1e6
    grid["inside_km2"] = inside.area / 1e6
    grid["share_inside"] = (grid["inside_km2"] / grid["area_km2"]).round(4)
    return grid[grid["share_inside"] > 0].reset_index(drop=True)
