"""Pasos de armonización en pandas puro, sin geometría, para que sean fáciles de probar.

Dos problemas que el censo necesita resolver antes de pasar a la cuadrícula H3:

1. El INEGI suprime conteos pequeños (aparecen como "*") para proteger la privacidad.
   El total del AGEB sí se publica, así que las personas faltantes se conocen en
   agregado: `fill_suppressed` reparte la diferencia por igual entre las manzanas
   suprimidas de cada AGEB.
2. Manzanas y hexágonos no coinciden. `area_weighted` pasa conteos de los polígonos
   de origen a las celdas de destino en proporción al área compartida.
"""

from __future__ import annotations

import pandas as pd

SUPPRESSED = {"*", "N/D", "N/A", ""}


def to_numeric_inegi(s: pd.Series) -> pd.Series:
    """Valor del CSV del INEGI -> float; marcas de suprimido o no disponible -> NaN."""
    s = s.astype("string").str.strip()
    return pd.to_numeric(s.where(~s.isin(SUPPRESSED)), errors="coerce").astype("float64")


def fill_suppressed(
    parts: pd.DataFrame, totals: pd.DataFrame, group: str, cols: list[str]
) -> pd.DataFrame:
    """Rellena los NaN de `parts` para que cada grupo sume su total publicado.

    parts:  una fila por manzana, con `group` (la clave del AGEB) y NaN donde se suprimió.
    totals: una fila por grupo con el total publicado del AGEB para cada columna.

    El residuo (total - suma de los valores conocidos) se reparte por igual entre las
    filas suprimidas del grupo, con mínimo 0. Si falta el total, los NaN pasan a 0.
    """
    out = parts.copy()
    tot = totals.set_index(group)
    for col in cols:
        known = out.groupby(group)[col].sum(min_count=1).fillna(0.0)
        n_missing = out[col].isna().groupby(out[group]).sum()
        residual = (tot[col].reindex(known.index) - known).clip(lower=0)
        n = n_missing.reindex(known.index).astype("float64")
        per_row = (residual / n.where(n > 0)).fillna(0.0)
        out[col] = out[col].fillna(out[group].map(per_row)).fillna(0.0)
    return out


def area_weighted(
    pieces: pd.DataFrame,
    values: pd.DataFrame,
    source: str,
    target: str,
    cols: list[str],
    share: str = "share",
) -> pd.DataFrame:
    """Pasa conteos de unidades de origen a celdas de destino según la fracción traslapada.

    pieces: una fila por traslape (origen, destino) con `share` = área traslapada / área de origen.
    values: una fila por unidad de origen con las columnas de conteo.

    Un origen cubierto por completo tiene fracciones que suman 1, así que se conservan los totales.
    """
    merged = pieces[[source, target, share]].merge(values[[source, *cols]], on=source, how="inner")
    merged[cols] = merged[cols].mul(merged[share], axis=0)
    return merged.groupby(target, as_index=False)[cols].sum()


def weighted_mean(
    pieces: pd.DataFrame,
    values: pd.DataFrame,
    source: str,
    target: str,
    cols: list[str],
    weight: str = "weight",
) -> pd.DataFrame:
    """Promedio de valores (no conteos) de las unidades de origen en cada celda.

    pieces: una fila por traslape (origen, destino) con `weight` = área traslapada.
    Los valores faltantes no cuentan: cada columna se pondera solo con los pesos
    de los orígenes que sí tienen valor.
    """
    m = pieces[[source, target, weight]].merge(values[[source, *cols]], on=source, how="inner")
    out = {}
    for col in cols:
        w = m[weight].where(m[col].notna(), 0.0)
        num = (m[col].fillna(0.0) * w).groupby(m[target]).sum()
        den = w.groupby(m[target]).sum()
        out[col] = num / den.where(den > 0)
    return pd.DataFrame(out).reset_index().rename(columns={"index": target})
