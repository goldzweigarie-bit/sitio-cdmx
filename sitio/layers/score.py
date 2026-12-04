"""Capa 7: calificación de aptitud por celda, perfiles comercial e industrial.

Lee las salidas limpias de las capas anteriores (census, roads, denue, buildings,
hazards), arma las variables de sitio/scoring.py y escribe layer_score:

  retail_score, industrial_score   0–100 con penalización por riesgo
  retail_base, industrial_base     0–100 sin penalización
  z_<variable>                     cada variable normalizada (0–1, 1 = favorable)
  risk                             0–0.5, de la capa hazards

También guarda las variables crudas en layer_features, para que la API pueda
recalcular la calificación con otros pesos.

Aproximaciones de esta versión (se reemplazan en la semana 3):
  * "a pie" y "en auto" son anillos H3, no rutas sobre la red vial
  * la actividad en calle combina comercios del DENUE con banqueta + personas en
    las imágenes de calle, si ya están segmentadas (si no, solo el DENUE)
  * los anillos solo cuentan celdas dentro de la alcaldía (efecto de borde)
"""

from __future__ import annotations

import geopandas as gpd
import pandas as pd

from .. import db
from ..config import CLEAN_DIR, CRS_METRIC
from ..scoring import FEATURES, WEIGHTS, normalize, score
from . import boundaries

DOWNLOADS: list[str] = []  # no descarga nada: combina capas ya procesadas
OUT = CLEAN_DIR / "score"
PRIMARY = {"motorway", "trunk", "primary", "motorway_link", "trunk_link", "primary_link"}
K_WALK, K_DRIVE, K_COMPETITION = 4, 10, 3


def _read(layer: str, name: str) -> pd.DataFrame:
    path = CLEAN_DIR / layer / name
    if not path.exists():
        raise FileNotFoundError(f"falta {path}: corre primero `make layer LAYER={layer}`")
    return pd.read_parquet(path)


def ring_sum(values: pd.Series, k: int) -> pd.Series:
    """Suma de `values` (indexado por h3_index) en el disco H3 de radio k de cada celda."""
    import h3

    lookup = values.to_dict()
    return pd.Series(
        {cell: sum(lookup.get(n, 0.0) for n in h3.grid_disk(cell, k)) for cell in values.index},
        dtype="float64",
    )


def fill_from_neighbors(values: pd.Series, k_max: int = 2) -> tuple[pd.Series, pd.Series]:
    """Rellena celdas sin dato con la media de sus vecinas H3 que sí tienen, buscando en
    anillos k = 1..k_max. Devuelve (valores, cómo se obtuvo cada uno): "medido",
    "vecinas k=1", "vecinas k=2" o NaN si ninguna vecina tiene dato."""
    import h3

    known = values.dropna().to_dict()
    out = values.copy()
    source = pd.Series(pd.NA, index=values.index, dtype="object")
    source[values.notna()] = "medido"
    for cell in values.index[values.isna()]:
        for k in range(1, k_max + 1):
            near = [known[n] for n in h3.grid_disk(cell, k) if n in known]
            if near:
                out[cell] = sum(near) / len(near)
                source[cell] = f"vecinas k={k}"
                break
    return out, source


def dist_to_primary(grid: gpd.GeoDataFrame, edges: pd.DataFrame) -> pd.Series:
    """Distancia en metros del centro de cada celda a la vía primaria más cercana."""
    roads = gpd.GeoDataFrame(edges, geometry="geometry")
    if roads.crs is None:
        roads = roads.set_crs("EPSG:4326")
    primary = roads[roads["highway"].isin(PRIMARY)].to_crs(CRS_METRIC)[["geometry"]]
    centers = gpd.GeoDataFrame(
        grid[["h3_index"]], geometry=grid.to_crs(CRS_METRIC).centroid, crs=CRS_METRIC
    )
    near = gpd.sjoin_nearest(centers, primary, distance_col="dist_m", how="left")
    return near.groupby("h3_index")["dist_m"].min()


def features() -> pd.DataFrame:
    grid = boundaries.grid()
    census = _read("census", "census_h3.parquet").set_index("h3_index")
    denue = _read("denue", "denue_h3.parquet").set_index("h3_index")
    buildings = _read("buildings", "buildings_h3.parquet").set_index("h3_index")
    edges = gpd.read_parquet(CLEAN_DIR / "roads" / "edges.parquet")

    idx = grid["h3_index"]
    big_retail = denue["est_retail_large"]
    f = pd.DataFrame(index=idx)
    f["pop_walk"] = ring_sum(census["pobtot"], K_WALK)
    f["workforce_drive"] = ring_sum(census["pob15_64"], K_DRIVE)
    f["dist_primary_m"] = dist_to_primary(grid, edges)
    f["competition"] = ring_sum(big_retail, K_COMPETITION)
    shops = (denue["est_retail"] + denue["est_food_service"]).reindex(idx)
    f["street_activity"] = shops
    f["street_source"] = "solo DENUE"
    sv_path = CLEAN_DIR / "streetview" / "streetview_h3.parquet"
    if sv_path.exists():
        sv = pd.read_parquet(sv_path).set_index("h3_index")
        if "pedestrian" in sv.columns and sv["pedestrian"].notna().sum() > 30:
            # Mitad comercios del DENUE, mitad banqueta + personas en las imágenes de calle.
            # Una celda sin imágenes toma la media de sus vecinas; si tampoco hay, queda
            # solo con el DENUE. Antes se rellenaba con la mediana, lo que empujaba a 0.5
            # justo a las celdas sin cobertura, incluidas algunas del top 10.
            ped, source = fill_from_neighbors(sv["pedestrian"].reindex(idx))
            shops_rank = shops.rank(pct=True)
            ped_rank = ped.rank(pct=True)
            f["street_activity"] = ((shops_rank + ped_rank) / 2).fillna(shops_rank)
            f["street_source"] = source.fillna("solo DENUE")
    f["large_share"] = buildings["large_share"]
    f["coverage"] = buildings["coverage"]
    return f.reindex(idx)


def process() -> None:
    f = features()
    risk = _read("hazards", "hazards_h3.parquet").set_index("h3_index")["risk"].reindex(f.index)
    z = normalize(f[list(FEATURES)])

    out = pd.DataFrame(index=f.index)
    for profile, weights in WEIGHTS.items():
        s = score(z, weights, risk.fillna(risk.median()))
        out[f"{profile}_score"] = s["score"]
        out[f"{profile}_base"] = s["base"]
    out["risk"] = risk
    out["street_source"] = f["street_source"]
    out = out.join(z.add_prefix("z_").round(3)).reset_index(names="h3_index")

    OUT.mkdir(parents=True, exist_ok=True)
    out.to_parquet(OUT / "score_h3.parquet", index=False)
    f.reset_index(names="h3_index").to_parquet(OUT / "features_h3.parquet", index=False)
    db.write_layer(out, "score")
    feats = f.reset_index(names="h3_index")
    db.write_layer(feats.round({c: 1 for c in FEATURES}), "features")

    _sanity(out, f)


def _sanity(out: pd.DataFrame, f: pd.DataFrame) -> None:
    """Imprime qué hay en las 10 mejores celdas de cada perfil."""
    estab_path = CLEAN_DIR / "denue" / "establishments.parquet"
    estab = pd.read_parquet(estab_path) if estab_path.exists() else None
    denue = _read("denue", "denue_h3.parquet").set_index("h3_index")

    for profile in WEIGHTS:
        top = out.nlargest(10, f"{profile}_score")["h3_index"]
        print(
            f"--- {profile}: 10 mejores celdas, calificación "
            f"{out[f'{profile}_score'].nlargest(10).min():.0f}"
            f"–{out[f'{profile}_score'].max():.0f} (mediana de la alcaldía "
            f"{out[f'{profile}_score'].median():.0f})"
        )
        cols = (
            ["est_manufacturing", "est_logistics", "est_wholesale"]
            if profile == "industrial"
            else ["est_retail_large", "est_retail"]
        )
        for c in cols:
            print(
                f"    {c}: {denue.loc[top, c].mean():.1f} en el top 10 vs "
                f"{denue[c].mean():.1f} promedio"
            )
        key = "large_share" if profile == "industrial" else "pop_walk"
        print(f"    {key}: {f.loc[top, key].mean():,.2f} en el top 10 vs {f[key].mean():,.2f}")
        if estab is not None and "Colonia" in estab.columns:
            col = estab[estab["h3_index"].isin(top)]["Colonia"].value_counts().head(3)
            print(f"    colonias más frecuentes: {', '.join(col.index)}")
