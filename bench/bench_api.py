"""Prueba de carga de la API: cómo escala con K procesos de gunicorn.

Dos endpoints con perfiles distintos:

  score       una consulta SQL grande; el trabajo lo hace PostGIS, el proceso de la
              API casi solo espera E/S
  catchment   Dijkstra en Python puro; ocupa CPU dentro del proceso de la API. Los
              endpoints síncronos de FastAPI corren en un pool de hilos, pero el GIL
              deja avanzar a uno solo a la vez: dentro de un proceso no hay paralelismo,
              entre procesos sí

El cliente es un solo proceso con asyncio y un semáforo que limita las peticiones en
vuelo (--concurrency). Para cada K se mide throughput (peticiones/s) y latencia
p50/p95; S(K) = X(K)/X(1) y E(K) = S(K)/K sobre el throughput.

Uso: `make bench-api` reinicia la API con cada K y llama a este script:
    python bench/bench_api.py run --k 2      # agrega una fila a results/api.jsonl
    python bench/bench_api.py report         # tabla y figura
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import statistics
import sys
import time
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
RESULTS = HERE / "results" / "api.jsonl"
FEATURES = [
    "pop_walk", "workforce_drive", "dist_primary_m", "competition",
    "street_activity", "large_share", "coverage",
]  # fmt: skip
# Zona central de Azcapotzalco: casi todo punto aquí cae sobre la red vial
LAT, LNG = (19.470, 19.500), (-99.205, -99.165)


def score_params(rng: random.Random) -> dict:
    return {"profile": rng.choice(["retail", "industrial"])} | {
        k: round(rng.random(), 2) for k in FEATURES
    }


def catchment_params(rng: random.Random) -> dict:
    return {
        "lat": round(rng.uniform(*LAT), 5),
        "lng": round(rng.uniform(*LNG), 5),
        "minutes": rng.choice([10, 15]),
        "mode": "walk",
    }


SCENARIOS = {"score": ("/score", score_params), "catchment": ("/catchment", catchment_params)}


def pct(xs: list[float], q: float) -> float:
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(q * len(xs)))]


async def wait_ready(client: httpx.AsyncClient, timeout: float = 90) -> None:
    t0 = time.monotonic()
    while time.monotonic() - t0 < timeout:
        try:
            if (await client.get("/health")).status_code == 200:
                return
        except httpx.TransportError:
            pass
        await asyncio.sleep(1)
    raise SystemExit("la API no respondió a tiempo")


async def load(client, path, make_params, n, concurrency, seed) -> dict:
    rng = random.Random(seed)
    params = [make_params(rng) for _ in range(n)]
    sem = asyncio.Semaphore(concurrency)
    lat: list[float] = []
    errors = 0

    async def one(p: dict) -> None:
        nonlocal errors
        async with sem:
            t = time.perf_counter()
            try:
                r = await client.get(path, params=p)
            except httpx.TransportError:  # conexión caída o tiempo agotado: cuenta como error
                errors += 1
                return
            if r.status_code == 200:
                lat.append(time.perf_counter() - t)
            else:
                errors += 1

    t0 = time.perf_counter()
    await asyncio.gather(*(one(p) for p in params))
    wall = time.perf_counter() - t0
    return {
        "ok": len(lat),
        "errors": errors,
        "wall_s": wall,
        "rps": len(lat) / wall,
        "p50_ms": 1000 * statistics.median(lat) if lat else None,
        "p95_ms": 1000 * pct(lat, 0.95) if lat else None,
    }


async def run(args) -> None:
    limits = httpx.Limits(max_connections=args.concurrency)
    async with httpx.AsyncClient(base_url=args.url, timeout=120, limits=limits) as client:
        await wait_ready(client)
        # Calentamiento: cada proceso carga su red vial en la primera petición de catchment.
        # Se manda una ráfaga para que les toque a todos antes de medir.
        rng = random.Random(0)
        await asyncio.gather(
            *(client.get("/catchment", params=catchment_params(rng)) for _ in range(4 * args.k)),
            return_exceptions=True,
        )
        RESULTS.parent.mkdir(exist_ok=True)
        for name, (path, make) in SCENARIOS.items():
            n = args.requests if name == "score" else args.requests // 2
            row = {"k": args.k, "endpoint": name, "concurrency": args.concurrency}
            row |= await load(client, path, make, n, args.concurrency, seed=args.k)
            print(json.dumps(row))
            with RESULTS.open("a") as f:
                f.write(json.dumps(row) + "\n")


def report() -> None:
    rows = [json.loads(line) for line in RESULTS.read_text().splitlines() if line]
    base = {r["endpoint"]: r["rps"] for r in rows if r["k"] == 1}
    lines = [
        "# Carga sobre la API",
        "",
        "Cliente: 1 proceso asyncio + httpx.",
        "S(K) = X(K)/X(1) y E(K) = S(K)/K sobre el throughput X.",
        "",
        "| endpoint | K | peticiones/s | p50 ms | p95 ms | errores | S(K) | E(K) |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for r in sorted(rows, key=lambda r: (r["endpoint"], r["k"])):
        s = r["rps"] / base[r["endpoint"]] if r["endpoint"] in base else float("nan")
        lines.append(
            f"| {r['endpoint']} | {r['k']} | {r['rps']:.1f} | {r['p50_ms'] or 0:.0f} | "
            f"{r['p95_ms'] or 0:.0f} | {r['errors']} | {s:.2f} | {s / r['k']:.2f} |"
        )
    out = HERE / "results" / "api.md"
    out.write_text("\n".join(lines) + "\n")
    print(out.read_text())

    try:
        import matplotlib

        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib no está instalado: se omite la figura")
        return
    fig, ax = plt.subplots(figsize=(5, 4))
    ks = sorted({r["k"] for r in rows})
    ax.plot(ks, ks, "k--", lw=1, label="ideal")
    for ep in base:
        pts = sorted((r["k"], r["rps"] / base[ep]) for r in rows if r["endpoint"] == ep)
        ax.plot([k for k, _ in pts], [v for _, v in pts], "o-", label=ep)
    ax.set_xlabel("procesos de gunicorn (K)")
    ax.set_ylabel("speedup S(K)")
    ax.set_xticks(ks)
    ax.legend()
    fig.tight_layout()
    path = HERE / "figures" / "api_speedup.png"
    path.parent.mkdir(exist_ok=True)
    fig.savefig(path, dpi=150)
    print(f"figura: {path}")


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--k", type=int, required=True, help="procesos con los que arrancó la API")
    r.add_argument("--url", default="http://api:8000")
    r.add_argument("--concurrency", type=int, default=32)
    r.add_argument("--requests", type=int, default=400)
    sub.add_parser("report")
    args = ap.parse_args()
    if args.cmd == "run":
        asyncio.run(run(args))
    else:
        report()


if __name__ == "__main__":
    sys.exit(main())
