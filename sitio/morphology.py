"""Morfología de edificios: área, perímetro y compacidad de cada huella.

Tres implementaciones de lo mismo, para el benchmark de cómputo:

  vectorized()      shapely 2 sobre arreglos completos: el bucle corre en C (la que usa la capa)
  per_object()      un bucle en Python que llama a shapely geometría por geometría
  pure_python()     fórmula del área de Gauss (shoelace) y perímetro en Python puro;
                    ligada al GIL, así que solo se acelera repartiéndola entre procesos

Compacidad de Polsby-Popper: 4·π·área / perímetro², 1 para un círculo y cerca de 0
para formas alargadas o muy recortadas.
"""

from __future__ import annotations

import math

import numpy as np
import shapely


def vectorized(geoms: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """-> (área, perímetro, compacidad) para un arreglo de polígonos en metros."""
    area = shapely.area(geoms)
    perim = shapely.length(geoms)
    with np.errstate(divide="ignore", invalid="ignore"):
        compact = np.where(perim > 0, 4 * math.pi * area / perim**2, 0.0)
    return area, perim, compact


def per_object(geoms) -> tuple[list[float], list[float], list[float]]:
    area, perim, compact = [], [], []
    for g in geoms:
        a, p = g.area, g.length
        area.append(a)
        perim.append(p)
        compact.append(4 * math.pi * a / p**2 if p > 0 else 0.0)
    return area, perim, compact


def ring_area_perimeter(coords: list[tuple[float, float]]) -> tuple[float, float]:
    """Área (con signo) y perímetro de un anillo cerrado, en Python puro."""
    area2 = 0.0
    perim = 0.0
    for (x0, y0), (x1, y1) in zip(coords, coords[1:], strict=False):
        area2 += x0 * y1 - x1 * y0
        perim += math.hypot(x1 - x0, y1 - y0)
    return area2 / 2, perim


def pure_python(rings: list[list[list[tuple[float, float]]]]) -> list[tuple[float, float, float]]:
    """rings: por polígono, [exterior, hueco1, ...] como listas de coordenadas.

    -> por polígono (área, perímetro, compacidad). Los huecos restan área y suman perímetro.
    """
    out = []
    for poly in rings:
        area = 0.0
        perim = 0.0
        for i, ring in enumerate(poly):
            a, p = ring_area_perimeter(ring)
            area += abs(a) if i == 0 else -abs(a)
            perim += p
        out.append((area, perim, 4 * math.pi * area / perim**2 if perim > 0 else 0.0))
    return out


def to_rings(geoms) -> list[list[list[tuple[float, float]]]]:
    """Polígonos de shapely -> listas de coordenadas (para pure_python y para procesos).

    Un MultiPolygon se reduce a su parte más grande: las huellas casi nunca tienen varias.
    """
    out = []
    for g in geoms:
        if g.geom_type == "MultiPolygon":
            g = max(g.geoms, key=lambda p: p.area)
        out.append([list(g.exterior.coords), *[list(r.coords) for r in g.interiors]])
    return out
