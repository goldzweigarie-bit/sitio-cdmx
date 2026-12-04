"""Pesos de la calificación para la API, sin dependencias.

La API recalcula la calificación con los pesos que el usuario mueve en el mapa,
usando las variables ya normalizadas (z_*) de layer_score:

    score = 100 · Σ w_k · z_k · (1 − risk)

Los valores por omisión son los mismos de sitio/scoring.py (una prueba lo verifica).
"""

from __future__ import annotations

FEATURES = [
    "pop_walk",
    "workforce_drive",
    "dist_primary_m",
    "competition",
    "street_activity",
    "large_share",
    "coverage",
]

LABELS = {
    "pop_walk": "Población a pie",
    "workforce_drive": "Fuerza laboral a ~3 km",
    "dist_primary_m": "Cercanía a vía primaria",
    "competition": "Poca competencia",
    "street_activity": "Actividad en calle",
    "large_share": "Naves grandes",
    "coverage": "Cobertura construida",
}

DEFAULTS: dict[str, dict[str, float]] = {
    "retail": {
        "pop_walk": 0.30,
        "workforce_drive": 0.05,
        "dist_primary_m": 0.10,
        "competition": 0.20,
        "street_activity": 0.20,
        "large_share": 0.00,
        "coverage": 0.15,
    },
    "industrial": {
        "pop_walk": 0.05,
        "workforce_drive": 0.25,
        "dist_primary_m": 0.30,
        "competition": 0.00,
        "street_activity": 0.00,
        "large_share": 0.25,
        "coverage": 0.15,
    },
}


def normalize(raw: dict[str, float]) -> dict[str, float]:
    """Pesos del usuario -> pesos válidos que suman 1.

    Ignora variables desconocidas; un peso negativo es un error. Los deslizadores
    no tienen que sumar 1: aquí se reescalan.
    """
    w = {k: float(v) for k, v in raw.items() if k in FEATURES}
    if any(v < 0 for v in w.values()):
        raise ValueError("los pesos no pueden ser negativos")
    total = sum(w.values())
    if total <= 0:
        raise ValueError("al menos un peso debe ser mayor que 0")
    return {k: w.get(k, 0.0) / total for k in FEATURES}
