"""Benchmark de segmentación: procesos vs. hilos vs. hilos internos de PyTorch.

Las mismas imágenes, tres formas de usar N núcleos:

  procesos   ProcessPoolExecutor con N procesos, 1 hilo de PyTorch cada uno
  hilos      ThreadPoolExecutor con N hilos y un solo modelo compartido; PyTorch
             suelta el GIL dentro de sus operaciones, así que los hilos también
             pueden ejecutar en paralelo
  intra-op   1 proceso, 1 hilo de Python, PyTorch con N hilos internos

Reporta T(N), S(N) = T(1)/T(N) y E(N) = S(N)/N para cada forma. La base de cada
speedup es la misma forma con N = 1. El tiempo de los procesos incluye arrancarlos
y cargar el modelo en cada uno.

Uso (con imágenes ya descargadas):
    docker compose run --rm worker python bench/bench_segment.py --images 64
"""

from __future__ import annotations

import argparse
import os
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sitio import segment  # noqa: E402

HERE = Path(__file__).resolve().parent


def t_processes(paths: list[str], n: int) -> float:
    t0 = time.perf_counter()
    if n > 1:
        segment.run(paths, workers=n, torch_threads=1)
    else:
        _single(paths, 1)
    return time.perf_counter() - t0


def _single(paths: list[str], torch_threads: int) -> None:
    segment.init_worker(torch_threads)
    for p in paths:
        segment.segment_file(p)


def t_threads(paths: list[str], n: int) -> float:
    segment.init_worker(1)  # un modelo compartido por todos los hilos
    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=n) as pool:
        list(pool.map(segment.segment_file, paths))
    return time.perf_counter() - t0


def t_intraop(paths: list[str], n: int) -> float:
    segment.init_worker(n)
    t0 = time.perf_counter()
    for p in paths:
        segment.segment_file(p)
    return time.perf_counter() - t0


METHODS = {"procesos": t_processes, "hilos": t_threads, "intra-op": t_intraop}


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--images", type=int, default=64)
    ap.add_argument("--runs", type=int, default=3)
    args = ap.parse_args()

    paths = sorted(str(p) for p in segment.IMG_DIR.glob("*.jpg"))[: args.images]
    if not paths:
        sys.exit("No hay imágenes: corre primero `make ingest LAYER=streetview`.")
    cpus = os.cpu_count() or 1
    ns = [n for n in (1, 2, 4, 8, 16) if n <= cpus]
    segment.init_worker(1)  # descarga el modelo antes de medir
    segment.segment_file(paths[0])
    print(f"{len(paths)} imágenes, {cpus} CPU lógicas, mediana de {args.runs} corridas")

    table: dict[str, dict[int, float]] = {}
    for name, fn in METHODS.items():
        table[name] = {}
        for n in ns:
            t = statistics.median(fn(paths, n) for _ in range(args.runs))
            table[name][n] = t
            print(f"  {name:<9} N={n}  {t:6.2f} s  ({len(paths) / t:.1f} imágenes/s)")

    lines = [
        "# Benchmark de segmentación (SegFormer-B0, CPU)",
        "",
        f"{len(paths)} imágenes de Mapillary de 1024 px. CPU lógicas: {cpus}. "
        f"Mediana de {args.runs} corridas. Base de cada speedup: la misma forma con N = 1.",
        "",
        "| Forma | N | T(N) (s) | Imágenes/s | S(N) | E(N) |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for name, row in table.items():
        for n, t in row.items():
            s = row[1] / t
            lines.append(
                f"| {name} | {n} | {t:.2f} | {len(paths) / t:.1f} | {s:.2f} | {s / n:.2f} |"
            )
    lines.append("")
    out = HERE / "results" / "segment.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    print("\n".join(lines))

    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt

        fig, ax = plt.subplots(figsize=(5.5, 3.8))
        for name, row in table.items():
            ax.plot(list(row), [row[1] / row[n] for n in row], "o-", label=name)
        ax.plot(ns, ns, "--", color="gray", label="ideal")
        ax.set_xlabel("núcleos usados (N)")
        ax.set_ylabel("speedup S(N)")
        ax.set_title("Segmentación: procesos vs. hilos vs. hilos de PyTorch", fontsize=9)
        ax.legend()
        ax.grid(alpha=0.3)
        fig.tight_layout()
        path = HERE / "figures" / "segment_speedup.png"
        path.parent.mkdir(parents=True, exist_ok=True)
        fig.savefig(path, dpi=130)
        print(f"figura {path}")
    except ModuleNotFoundError:
        print("aviso: falta matplotlib; se omite la figura")
    print(f"escrito {out}")


if __name__ == "__main__":
    main()
