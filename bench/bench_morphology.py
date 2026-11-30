"""Benchmark de cómputo: área, perímetro y compacidad de todas las huellas de edificios.

Compara, sobre los mismos edificios de Azcapotzalco:

  1. Python puro en un proceso (fórmula de Gauss, ligada al GIL)
  2. Python puro repartido en N procesos (ProcessPoolExecutor): T(1), T(2), T(4), T(8)
  3. Bucle de Python que llama a shapely objeto por objeto
  4. shapely vectorizado (el bucle corre en C)

Esta etapa calcula (CPU ≈ reloj), al revés que la ingesta: los hilos no ayudarían
por el GIL; los procesos sí, hasta que el costo de copiar los datos domina.

Uso (después de `make layer LAYER=buildings`):
    docker compose run --rm worker python bench/bench_morphology.py

Escribe bench/results/morphology.md y bench/figures/morphology_speedup.png.
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import geopandas as gpd  # noqa: E402
import numpy as np  # noqa: E402

from sitio.config import CRS_METRIC  # noqa: E402
from sitio.layers.buildings import RAW_FILE  # noqa: E402
from sitio.morphology import per_object, pure_python, to_rings, vectorized  # noqa: E402

HERE = Path(__file__).resolve().parent


def timed(fn, *args, runs: int) -> float:
    times = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn(*args)
        times.append(time.perf_counter() - t0)
    return statistics.median(times)


def chunks(items: list, n: int) -> list[list]:
    size = -(-len(items) // n)  # techo
    return [items[i : i + size] for i in range(0, len(items), size)]


def in_processes(rings: list, workers: int) -> list:
    # El tiempo medido incluye arrancar los procesos y copiar (pickle) las coordenadas.
    with ProcessPoolExecutor(max_workers=workers) as pool:
        parts = pool.map(pure_python, chunks(rings, workers * 4))
        return [r for part in parts for r in part]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--runs", type=int, default=3, help="corridas por variante (mediana)")
    ap.add_argument("--limit", type=int, default=0, help="usar solo los primeros N edificios")
    args = ap.parse_args()

    if not RAW_FILE.exists():
        sys.exit("Faltan los edificios: corre primero `make ingest LAYER=buildings`.")
    b = gpd.read_parquet(RAW_FILE)
    b = b[b.geom_type.isin(["Polygon", "MultiPolygon"])]
    if args.limit:
        b = b.head(args.limit)
    geoms = b.geometry.to_crs(CRS_METRIC).values
    rings = to_rings(geoms)
    n = len(geoms)
    cpus = os.cpu_count() or 1
    print(f"{n} edificios, {cpus} CPU lógicas, mediana de {args.runs} corridas")

    # Mismo resultado en todas las variantes (tolerancia por redondeo)
    ref, _, _ = vectorized(geoms)
    check = np.array([a for a, _, _ in pure_python(rings)])
    diff = np.abs(ref - check)
    bad = int((diff > 1e-6 * np.abs(ref) + 1e-2).sum())
    print(f"  diferencia máxima de área Python puro vs. shapely: {diff.max():.2e} m2")
    if bad:
        worst = int(diff.argmax())
        sys.exit(
            f"Python puro y shapely no coinciden en {bad} de {n} áreas "
            f"(peor: {geoms[worst].geom_type}, {ref[worst]:.2f} vs {check[worst]:.2f} m2)"
        )

    results: list[tuple[str, float]] = []
    t1 = timed(pure_python, rings, runs=args.runs)
    results.append(("Python puro, 1 proceso", t1))
    print(f"  Python puro, 1 proceso    {t1:7.3f} s")

    workers = [w for w in (1, 2, 4, 8) if w <= cpus]
    pool_times: dict[int, float] = {}
    for w in workers:
        t = timed(in_processes, rings, w, runs=args.runs)
        pool_times[w] = t
        results.append((f"Python puro, pool de {w} procesos", t))
        print(f"  pool de {w} procesos        {t:7.3f} s")

    t_obj = timed(per_object, geoms, runs=args.runs)
    results.append(("bucle Python + shapely por objeto", t_obj))
    print(f"  shapely por objeto        {t_obj:7.3f} s")

    t_vec = timed(vectorized, geoms, runs=args.runs)
    results.append(("shapely vectorizado", t_vec))
    print(f"  shapely vectorizado       {t_vec:7.3f} s")

    base_pool = pool_times[1]
    lines = [
        "# Benchmark de morfología (edificios de Overture)",
        "",
        f"{n} huellas de Azcapotzalco: área, perímetro y compacidad. CPU lógicas: {cpus}. "
        f"Mediana de {args.runs} corridas.",
        "",
        "| Variante | T mediana (s) | Speedup vs. Python puro (1 proceso) |",
        "| --- | --- | --- |",
        *[f"| {name} | {t:.3f} | {t1 / t:.1f} |" for name, t in results],
        "",
        "## Pool de procesos: speedup y eficiencia",
        "",
        "Base: el mismo pool con 1 proceso, S(N) = T(1)/T(N), E(N) = S(N)/N. "
        "Incluye arrancar procesos y copiar las coordenadas.",
        "",
        "| N | T(N) (s) | S(N) | E(N) |",
        "| --- | --- | --- | --- |",
        *[
            f"| {w} | {t:.3f} | {base_pool / t:.2f} | {base_pool / t / w:.2f} |"
            for w, t in pool_times.items()
        ],
        "",
    ]
    out = HERE / "results" / "morphology.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    print("\n".join(lines))

    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        ns = list(pool_times)
        fig, ax = plt.subplots(figsize=(5, 3.5))
        ax.plot(ns, [base_pool / pool_times[w] for w in ns], "o-", label="medido")
        ax.plot(ns, ns, "--", color="gray", label="ideal")
        ax.set_xlabel("procesos (N)")
        ax.set_ylabel("speedup S(N)")
        ax.set_title("Morfología en Python puro con un pool de procesos", fontsize=9)
        ax.legend()
        ax.grid(alpha=0.3)
        fig.tight_layout()
        fig_path = HERE / "figures" / "morphology_speedup.png"
        fig_path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(fig_path, dpi=130)
        print(f"figura {fig_path}")
    except ModuleNotFoundError:
        print("aviso: falta matplotlib (corre `make build`); se omite la figura")
    print(f"escrito {out}")


if __name__ == "__main__":
    main()
