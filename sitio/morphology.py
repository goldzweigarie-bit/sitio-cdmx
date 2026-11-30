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
    """Área (con signo) y perímetro de un anillo cerrado, en Python puro.

    Las coordenadas UTM son grandes (~10^6 m): se restan las del primer vértice antes
    de multiplicar, para no perder precisión en la fórmula de Gauss.
    """
    x_ref, y_ref = coords[0]
    area2 = 0.0
    perim = 0.0
    for (x0, y0), (x1, y1) in zip(coords, coords[1:], strict=False):
        x0, y0, x1, y1 = x0 - x_ref, y0 - y_ref, x1 - x_ref, y1 - y_ref
        area2 += x0 * y1 - x1 * y0
        perim += math.hypot(x1 - x0, y1 - y0)
    return area2 / 2, perim


Rings = list[list[list[tuple[float, float]]]]  # partes -> [exterior, hueco1, ...] -> coords


def pure_python(geoms: list[Rings]) -> list[tuple[float, float, float]]:
    """Por geometría (lista de partes, cada una [exterior, huecos...]):
    -> (área, perímetro, compacidad). Los huecos restan área y suman perímetro.
    """
    out = []
    for parts in geoms:
        area = 0.0
        perim = 0.0
        for rings in parts:
            for i, ring in enumerate(rings):
                a, p = ring_area_perimeter(ring)
                area += abs(a) if i == 0 else -abs(a)
                perim += p
        out.append((area, perim, 4 * math.pi * area / perim**2 if perim > 0 else 0.0))
    return out


def to_rings(geoms) -> list[Rings]:
    """Polígonos y multipolígonos de shapely -> listas de coordenadas.

    Python puro y los procesos trabajan con listas, no con objetos de shapely.
    """
    out = []
    for g in geoms:
        polys = list(g.geoms) if g.geom_type == "MultiPolygon" else [g]
        out.append(
            [[list(p.exterior.coords), *[list(r.coords) for r in p.interiors]] for p in polys]
        )
    return out
