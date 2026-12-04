"""Áreas de influencia sobre la red vial: Dijkstra en Python puro, sin dependencias.

La red (tramos de roads_edges) se carga una vez por proceso worker de la API y se
guarda en memoria: es de solo lectura, así que compartirla entre peticiones no
abre condiciones de carrera.

Velocidades supuestas (km/h): a pie 4.8 en cualquier vía y en ambos sentidos; en
auto, según el tipo de vía y respetando los sentidos de la red de OSMnx.
"""

from __future__ import annotations

import heapq
import math
from collections import defaultdict
from dataclasses import dataclass, field

WALK_KMH = 4.8
DRIVE_KMH = {
    "motorway": 60, "motorway_link": 40, "trunk": 50, "trunk_link": 35,
    "primary": 40, "primary_link": 30, "secondary": 35, "secondary_link": 25,
    "tertiary": 30, "tertiary_link": 25, "residential": 20, "living_street": 10,
    "unclassified": 25, "service": 15,
}  # fmt: skip
DEFAULT_DRIVE_KMH = 20


@dataclass
class Network:
    """Grafo dirigido: nodo -> [(vecino, metros, tipo de vía)] y coordenadas de nodos."""

    adj: dict[int, list[tuple[int, float, str]]] = field(default_factory=lambda: defaultdict(list))
    adj_walk: dict[int, list[tuple[int, float, str]]] = field(
        default_factory=lambda: defaultdict(list)
    )  # sin sentidos: cada tramo en ambas direcciones
    coords: dict[int, tuple[float, float]] = field(default_factory=dict)  # (lng, lat)

    @classmethod
    def from_rows(cls, rows) -> Network:
        """rows: (u, v, metros, highway, lng_u, lat_u, lng_v, lat_v)."""
        net = cls()
        for u, v, length, highway, xu, yu, xv, yv in rows:
            net.adj[u].append((v, float(length), str(highway)))
            net.adj_walk[u].append((v, float(length), str(highway)))
            net.adj_walk[v].append((u, float(length), str(highway)))
            net.coords.setdefault(u, (xu, yu))
            net.coords.setdefault(v, (xv, yv))
        return net

    def nearest_node(self, lng: float, lat: float) -> int:
        """Nodo más cercano (distancia equirrectangular; basta a escala de ciudad)."""
        k = math.cos(math.radians(lat))
        return min(
            self.coords,
            key=lambda n: ((self.coords[n][0] - lng) * k) ** 2 + (self.coords[n][1] - lat) ** 2,
        )


def seconds(length_m: float, highway: str, mode: str) -> float:
    kmh = WALK_KMH if mode == "walk" else DRIVE_KMH.get(highway, DEFAULT_DRIVE_KMH)
    return length_m / (kmh / 3.6)


def reachable(net: Network, start: int, limit_s: float, mode: str) -> dict[int, float]:
    """Nodos alcanzables desde `start` en `limit_s` segundos -> segundos para llegar.

    A pie la red se recorre sin sentidos (cada tramo sirve en ambas direcciones).
    """
    adj = net.adj_walk if mode == "walk" else net.adj

    best = {start: 0.0}
    queue = [(0.0, start)]
    while queue:
        t, node = heapq.heappop(queue)
        if t > best.get(node, math.inf):
            continue
        for nxt, length, hw in adj.get(node, ()):
            nt = t + seconds(length, hw, mode)
            if nt <= limit_s and nt < best.get(nxt, math.inf):
                best[nxt] = nt
                heapq.heappush(queue, (nt, nxt))
    return best
