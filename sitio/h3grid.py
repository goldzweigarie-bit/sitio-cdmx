"""The analysis grid: H3 hexagons covering the study area."""

from __future__ import annotations

import geopandas as gpd
import h3
from shapely.geometry import Polygon
from shapely.geometry.base import BaseGeometry

from .config import CRS_METRIC, CRS_WGS84


def cell_polygon(cell: str) -> Polygon:
    """H3 cell -> shapely polygon in (lng, lat) order."""
    return Polygon([(lng, lat) for lat, lng in h3.cell_to_boundary(cell)])


def build_grid(area: BaseGeometry, res: int, buffer_m: float = 300.0) -> gpd.GeoDataFrame:
    """Every H3 cell at `res` that touches `area` (WGS84).

    H3 polyfill keeps cells whose centre falls inside the polygon, which misses cells
    on the edge. Buffering first, then keeping only cells that intersect the real
    boundary, gives full coverage. `share_inside` is the part of each cell inside the
    area (1.0 for interior cells), used to compute densities on land that counts.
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
