"""Mapillary: teselas de cobertura, decodificación y muestreo de imágenes.

Las imágenes se encuentran con las teselas vectoriales de cobertura (capa "image",
zoom 14), no con la búsqueda por recuadro de /images, que limita el tamaño del
recuadro y ha devuelto errores 500. Referencia:
https://www.mapillary.com/developer/api-documentation

Sin dependencias geográficas pesadas, para poder probarlo por separado.
"""

from __future__ import annotations

import pandas as pd

TILE_URL = "https://tiles.mapillary.com/maps/vtp/mly1_public/2/{z}/{x}/{y}?access_token={token}"
IMAGE_URL = "https://graph.mapillary.com/{id}?fields={fields}&access_token={token}"
ZOOM = 14


def tiles_for_bbox(west: float, south: float, east: float, north: float, zoom: int = ZOOM):
    """Teselas XYZ que cubren el recuadro."""
    import mercantile

    return list(mercantile.tiles(west, south, east, north, zooms=zoom))


def decode_points(data: bytes, x: int, y: int, z: int, layer: str = "image") -> list[dict]:
    """Tesela MVT -> puntos con lng/lat y propiedades.

    Las coordenadas de la tesela van de 0 a `extent` con el origen abajo a la
    izquierda; se interpolan en metros de Web Mercator y luego se pasan a grados.
    """
    import mapbox_vector_tile
    import mercantile

    tile = mapbox_vector_tile.decode(data)
    if layer not in tile:
        return []
    lyr = tile[layer]
    extent = lyr.get("extent", 4096)
    b = mercantile.xy_bounds(x, y, z)
    out = []
    for f in lyr["features"]:
        geom = f["geometry"]
        if geom["type"] != "Point":
            continue
        px, py = geom["coordinates"]
        mx = b.left + px / extent * (b.right - b.left)
        my = b.bottom + py / extent * (b.top - b.bottom)
        lng, lat = mercantile.lnglat(mx, my)
        out.append({"lng": lng, "lat": lat, **f["properties"]})
    return out


def sample_per_cell(points: pd.DataFrame, per_cell: int, max_total: int) -> pd.DataFrame:
    """Hasta `per_cell` imágenes por celda, las más recientes, sin pasar de `max_total`.

    Si el total pasa del tope, baja el número por celda hasta que quepa: así
    ninguna celda pierde todas sus imágenes por culpa de las más cubiertas.
    """
    if points.empty:
        return points
    ordered = points.sort_values(["h3_index", "captured_at"], ascending=[True, False])
    k = per_cell
    while k > 0:
        sample = ordered.groupby("h3_index", sort=False).head(k)
        if len(sample) <= max_total:
            return sample.reset_index(drop=True)
        k -= 1
    return ordered.groupby("h3_index", sort=False).head(1).head(max_total).reset_index(drop=True)
