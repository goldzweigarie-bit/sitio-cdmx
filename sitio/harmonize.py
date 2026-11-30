"""Pure-pandas harmonization steps, kept free of geometry so they are easy to test.

Two problems the census needs solved before it can go on the H3 grid:

1. INEGI suppresses small counts (shown as "*") to protect privacy. The AGEB total is
   still published, so the missing people are known in aggregate: `fill_suppressed`
   spreads the gap evenly over the suppressed manzanas of each AGEB.
2. Manzanas and hexagons don't line up. `area_weighted` moves counts from source
   polygons to target cells in proportion to overlapping area.
"""

from __future__ import annotations

import pandas as pd

SUPPRESSED = {"*", "N/D", "N/A", ""}


def to_numeric_inegi(s: pd.Series) -> pd.Series:
    """INEGI CSV value -> float; suppressed or not-available markers -> NaN."""
    s = s.astype("string").str.strip()
    return pd.to_numeric(s.where(~s.isin(SUPPRESSED)), errors="coerce").astype("float64")


def fill_suppressed(
    parts: pd.DataFrame, totals: pd.DataFrame, group: str, cols: list[str]
) -> pd.DataFrame:
    """Fill NaN counts in `parts` so each group sums to its published total.

    parts:  one row per manzana, with `group` (the AGEB key) and NaN where suppressed.
    totals: one row per group with the published AGEB total for each column.

    The residual (total - sum of known values) is split evenly among the group's
    suppressed rows and clipped at 0. If a total is itself missing, NaNs become 0.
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
    """Move counts from source units to target cells by overlap share.

    pieces: one row per (source, target) overlap with `share` = overlap area / source area.
    values: one row per source unit with the count columns.

    A source fully covered by targets has shares summing to 1, so totals are conserved.
    """
    merged = pieces[[source, target, share]].merge(values[[source, *cols]], on=source, how="inner")
    merged[cols] = merged[cols].mul(merged[share], axis=0)
    return merged.groupby(target, as_index=False)[cols].sum()
