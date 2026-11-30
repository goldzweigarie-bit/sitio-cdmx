"""Calificación de aptitud: normalización por percentil, pesos por perfil y penalización por riesgo.

Pandas puro, sin geometría: la capa sitio/layers/score.py calcula las variables y
aquí se combinan. La API usará las mismas funciones para recalcular con los pesos
que elija el usuario en el mapa.

    base_h  = 100 · Σ_k w_k · z_{h,k}          (Σ w_k = 1)
    score_h = base_h · (1 − risk_h)             (risk en 0–0.5)

z es el rango percentil de cada variable dentro de la alcaldía (0–1), invertido
cuando menos es mejor (distancia a vía primaria, competencia).
"""

from __future__ import annotations

import pandas as pd

FEATURES = {
    "pop_walk": "Población a ~15 min a pie (anillo H3 k=4, ~1.2 km)",
    "workforce_drive": "Población de 15 a 64 años a ~3 km (anillo H3 k=10)",
    "dist_primary_m": "Distancia a la vía primaria más cercana (m; menos es mejor)",
    "competition": "Supermercados y tiendas departamentales a ~900 m (menos es mejor)",
    "street_activity": "Comercios y restaurantes en la celda (provisional)",
    "large_share": "Parte del área construida en huellas > 2,000 m2",
    "coverage": "Cobertura construida de la celda",
}
INVERT = {"dist_primary_m", "competition"}

# Comercial: estrategia de "hueco de mercado". Premia demanda densa a pie y castiga
# supermercados y tiendas departamentales cercanas (competition invertida): busca
# zonas desatendidas, no las que ya concentran centros comerciales.
WEIGHTS: dict[str, dict[str, float]] = {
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


def percentile(s: pd.Series) -> pd.Series:
    """Rango percentil en 0–1 (empates promediados); los faltantes quedan en 0.5."""
    r = s.rank(pct=True, method="average")
    if r.notna().sum() > 1:
        lo, hi = r.min(), r.max()
        r = (r - lo) / (hi - lo) if hi > lo else r * 0 + 0.5
    return r.fillna(0.5).astype("float64")


def normalize(features: pd.DataFrame, invert: set[str] = INVERT) -> pd.DataFrame:
    """Variables crudas -> z en 0–1, donde 1 siempre es lo más favorable."""
    z = pd.DataFrame(index=features.index)
    for col in features.columns:
        p = percentile(features[col])
        z[col] = 1 - p if col in invert else p
    return z


def check_weights(weights: dict[str, float]) -> None:
    unknown = set(weights) - set(FEATURES)
    if unknown:
        raise ValueError(f"pesos para variables desconocidas: {sorted(unknown)}")
    if any(w < 0 for w in weights.values()):
        raise ValueError("los pesos no pueden ser negativos")
    total = sum(weights.values())
    if abs(total - 1) > 1e-6:
        raise ValueError(f"los pesos deben sumar 1 (suman {total:.3f})")


def score(z: pd.DataFrame, weights: dict[str, float], risk: pd.Series) -> pd.DataFrame:
    """-> DataFrame con `base` (0–100) y `score` (base con penalización por riesgo)."""
    check_weights(weights)
    base = sum(w * z[k] for k, w in weights.items() if w) * 100
    if not isinstance(base, pd.Series):  # todos los pesos en 0
        base = pd.Series(0.0, index=z.index)
    return pd.DataFrame({"base": base, "score": base * (1 - risk.clip(0, 0.5))}).round(1)
