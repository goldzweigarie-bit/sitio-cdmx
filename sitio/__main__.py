"""Línea de comandos: python -m sitio {ingest,process,run} <capa...|all> [--force]

ingest   descarga los datos crudos (paso 3). Las descargas de archivos de todas las
         capas pedidas corren en paralelo con un semáforo; la traza de Gantt va a
         bench/traces/.
process  limpia, pasa a la cuadrícula H3 y carga en PostGIS (pasos 4-5).
run      ingest + process, capa por capa, en orden de construcción.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
import time

from .config import DOWNLOAD_CONCURRENCY, SOURCES, TRACE_DIR
from .download import TraceEvent, download_all, write_trace
from .layers import LAYERS, ORDER


def _resolve(names: list[str]) -> list[str]:
    if names == ["all"]:
        return ORDER
    unknown = [n for n in names if n not in LAYERS]
    if unknown:
        sys.exit(f"capa(s) desconocida(s): {', '.join(unknown)}. Opciones: {', '.join(ORDER)}, all")
    return [n for n in ORDER if n in names]


async def _ingest(layers: list[str], force: bool) -> bool:
    keys = [k for name in layers for k in getattr(LAYERS[name], "DOWNLOADS", [])]
    jobs = [(SOURCES[k].url, SOURCES[k].dest) for k in keys]
    events: list[TraceEvent] = []
    ok = True

    if jobs:
        results, events = await download_all(jobs, limit=DOWNLOAD_CONCURRENCY, force=force)
        for (_url, dest), res in zip(jobs, results, strict=True):
            if isinstance(res, BaseException):
                ok = False
                page = next(s.page for s in SOURCES.values() if s.dest == dest)
                print(f"FALLÓ  {dest.name}: {res}")
                print(f"  descárgalo a mano de {page}\n  y guárdalo como {dest}")
            elif res.get("skipped"):
                print(f"omito  {dest.name} (ya descargado; --force para actualizar)")
            else:
                print(f"ok     {dest.name}: {res['bytes'] / 1e6:.1f} MB")

    # Capas que se obtienen de una API y no de la URL de un archivo.
    for name in layers:
        afetch = getattr(LAYERS[name], "afetch", None)
        if afetch is not None:  # cliente asíncrono, p. ej. páginas de DENUE
            t0 = time.perf_counter()
            try:
                msg, sub = await afetch(force)
                events.extend(sub)
                print(f"ok     {name}: {msg} en {time.perf_counter() - t0:.1f} s")
            except Exception as exc:
                ok = False
                events.append(TraceEvent(name, 0.0, time.perf_counter() - t0, "error", str(exc)))
                print(f"FALLÓ  {name}: {exc}")
            continue
        fetch = getattr(LAYERS[name], "fetch", None)  # cliente bloqueante, p. ej. Overpass
        if fetch is None:
            continue
        t0 = time.perf_counter()
        try:
            msg = await asyncio.to_thread(fetch, force)
            events.append(TraceEvent(name, 0.0, time.perf_counter() - t0, "ok", msg))
            print(f"ok     {name}: {msg}")
        except Exception as exc:
            ok = False
            events.append(TraceEvent(name, 0.0, time.perf_counter() - t0, "error", repr(exc)))
            print(f"FALLÓ  {name}: {exc}")

    if events:
        print(f"traza  {write_trace(events, 'ingest-' + '-'.join(layers), TRACE_DIR)}")
    return ok


def _process(layers: list[str]) -> None:
    for name in layers:
        t0 = time.perf_counter()
        print(f"--- process {name}")
        LAYERS[name].process()
        print(f"    {time.perf_counter() - t0:.1f} s")


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(
        prog="python -m sitio",
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("command", choices=["ingest", "process", "run"])
    parser.add_argument("layers", nargs="+", help=f"{', '.join(ORDER)} o all")
    parser.add_argument("--force", action="store_true", help="volver a descargar aunque exista")
    args = parser.parse_args(argv)
    layers = _resolve(args.layers)

    if args.command == "ingest":
        sys.exit(0 if asyncio.run(_ingest(layers, args.force)) else 1)
    if args.command == "process":
        _process(layers)
        return
    # run: una capa a la vez, porque las posteriores necesitan el límite y la cuadrícula
    for name in layers:
        if not asyncio.run(_ingest([name], args.force)):
            sys.exit(1)
        _process([name])


if __name__ == "__main__":
    main()
