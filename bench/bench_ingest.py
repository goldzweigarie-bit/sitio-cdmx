"""Benchmark de ingesta: las mismas páginas del DENUE, secuencial vs. hilos vs. asyncio.

La ingesta espera a la red (CPU del cliente << reloj), así que solapar esperas debería
bajar el tiempo total hacia el de la petición más lenta. Este script lo mide.

Uso (desde la raíz del repo):
    docker compose run --rm worker python bench/bench_ingest.py --pages 16 --size 200

Escribe:
    bench/results/ingest.md            tabla con la mediana de cada método
    bench/figures/ingest_<método>.png  diagrama de Gantt de la última corrida
    bench/traces/bench-ingest-*.json   eventos crudos
"""

from __future__ import annotations

import argparse
import asyncio
import os
import random
import statistics
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sitio.config import MUN, STATE, TRACE_DIR  # noqa: E402
from sitio.denue_api import page_url  # noqa: E402
from sitio.download import TraceEvent, gather_bounded, write_trace  # noqa: E402

HERE = Path(__file__).resolve().parent
HEADERS = {"User-Agent": "sitio-cdmx/0.1 (benchmark)"}
TIMEOUT = httpx.Timeout(90.0, connect=20.0)


def _get(client: httpx.Client, url: str) -> int:
    resp = client.get(url)
    resp.raise_for_status()
    data = resp.json()
    return len(data) if isinstance(data, list) else 0


def run_sequential(urls: list[str], workers: int) -> tuple[float, int, list[TraceEvent]]:
    events, n = [], 0
    t0 = time.perf_counter()
    with httpx.Client(timeout=TIMEOUT, headers=HEADERS) as client:
        for i, url in enumerate(urls, 1):
            start = time.perf_counter() - t0
            n += _get(client, url)
            events.append(TraceEvent(f"página {i}", start, time.perf_counter() - t0, "ok"))
    return time.perf_counter() - t0, n, events


def run_threads(urls: list[str], workers: int) -> tuple[float, int, list[TraceEvent]]:
    t0 = time.perf_counter()
    with httpx.Client(timeout=TIMEOUT, headers=HEADERS) as client:

        def task(item):
            i, url = item
            start = time.perf_counter() - t0
            got = _get(client, url)
            return got, TraceEvent(f"página {i}", start, time.perf_counter() - t0, "ok")

        with ThreadPoolExecutor(max_workers=workers) as pool:
            out = list(pool.map(task, enumerate(urls, 1)))
    return time.perf_counter() - t0, sum(o[0] for o in out), [o[1] for o in out]


def run_async(urls: list[str], workers: int) -> tuple[float, int, list[TraceEvent]]:
    async def main():
        async with httpx.AsyncClient(timeout=TIMEOUT, headers=HEADERS) as client:

            async def one(url: str) -> int:
                resp = await client.get(url)
                resp.raise_for_status()
                data = resp.json()
                return len(data) if isinstance(data, list) else 0

            t0 = time.perf_counter()
            results, events = await gather_bounded(
                urls, one, limit=workers, name=lambda u: f"página {urls.index(u) + 1}"
            )
            elapsed = time.perf_counter() - t0
        errors = [r for r in results if isinstance(r, BaseException)]
        if errors:
            raise RuntimeError(f"{len(errors)} peticiones fallaron: {errors[0]}")
        return elapsed, sum(results), events

    return asyncio.run(main())


METHODS = {"secuencial": run_sequential, "hilos": run_threads, "asyncio": run_async}


def gantt(events: list[TraceEvent], title: str, path: Path) -> bool:
    """Dibuja el Gantt; devuelve False si matplotlib no está instalado."""
    try:
        import matplotlib
    except ModuleNotFoundError:
        return False

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    events = sorted(events, key=lambda e: e.start)
    fig, ax = plt.subplots(figsize=(8, 0.3 * len(events) + 1.2))
    for row, e in enumerate(events):
        ax.barh(row, e.end - e.start, left=e.start, height=0.6, color="#2b8cbe")
    ax.set_yticks(range(len(events)), [e.name for e in events], fontsize=7)
    ax.invert_yaxis()
    ax.set_xlabel("segundos desde el inicio")
    ax.set_title(title, fontsize=10)
    ax.grid(axis="x", alpha=0.3)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, dpi=130)
    plt.close(fig)
    return True


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--pages", type=int, default=16, help="páginas por corrida")
    ap.add_argument("--size", type=int, default=200, help="registros por página")
    ap.add_argument("--workers", type=int, default=8, help="hilos / peticiones en vuelo")
    ap.add_argument(
        "--runs", type=int, default=3, help="corridas por método (se reporta la mediana)"
    )
    args = ap.parse_args()

    token = os.getenv("DENUE_TOKEN", "").strip()
    if not token:
        sys.exit("DENUE_TOKEN está vacío: agrégalo a .env")
    urls = [page_url(STATE, MUN, p, args.size, token) for p in range(1, args.pages + 1)]

    times: dict[str, list[float]] = {m: [] for m in METHODS}
    records: dict[str, int] = {}
    last: dict[str, list[TraceEvent]] = {}
    for run in range(1, args.runs + 1):
        order = list(METHODS)
        random.shuffle(order)  # el orden cambia en cada corrida para no favorecer a nadie
        for name in order:
            elapsed, n, events = METHODS[name](urls, args.workers)
            times[name].append(elapsed)
            records[name] = n
            last[name] = events
            print(f"corrida {run}  {name:<10} {elapsed:6.2f} s  {n} registros")

    if len(set(records.values())) != 1:
        sys.exit(f"los métodos devolvieron distinto número de registros: {records}")

    base = statistics.median(times["secuencial"])
    rows = []
    for name, ts in times.items():
        t = statistics.median(ts)
        busy = sum(e.end - e.start for e in last[name])
        in_flight = busy / max(e.end for e in last[name])  # L = suma de esperas / tiempo total
        rows.append((name, t, base / t, in_flight))
        drew = gantt(
            last[name],
            f"{name}: {args.pages} páginas, {t:.2f} s",
            HERE / "figures" / f"ingest_{name}.png",
        )
        if not drew:
            print("aviso: falta matplotlib (corre `make build`); se omiten los Gantt")
        write_trace(last[name], f"bench-ingest-{name}", TRACE_DIR)

    lines = [
        "# Benchmark de ingesta (DENUE)",
        "",
        f"{args.pages} páginas de {args.size} registros de Azcapotzalco, {args.workers} hilos / "
        f"peticiones en vuelo, mediana de {args.runs} corridas. CPU lógicas: {os.cpu_count()}. "
        "Base del speedup: secuencial.",
        "",
        "| Método | T mediana (s) | Speedup vs. secuencial | Peticiones en vuelo (promedio) |",
        "| --- | --- | --- | --- |",
        *[f"| {n} | {t:.2f} | {s:.2f} | {L:.1f} |" for n, t, s, L in rows],
        "",
        "Diagramas de Gantt: `bench/figures/ingest_<método>.png`.",
        "",
    ]
    out = HERE / "results" / "ingest.md"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(lines))
    print("\n".join(lines))
    print(f"escrito {out}")


if __name__ == "__main__":
    main()
