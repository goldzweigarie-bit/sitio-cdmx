"""Command line: python -m sitio {ingest,process,run} <layer...|all> [--force]

ingest   download raw data (step 3). File downloads for all requested layers run
         concurrently with a bounded semaphore; a Gantt trace goes to bench/traces/.
process  clean, put on the H3 grid and load into PostGIS (steps 4-5).
run      ingest + process, layer by layer, in build order.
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
        sys.exit(f"unknown layer(s): {', '.join(unknown)}. Choose from: {', '.join(ORDER)}, all")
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
                print(f"FAILED {dest.name}: {res}")
                print(f"  get it by hand from {page}\n  and save it as {dest}")
            elif res.get("skipped"):
                print(f"skip   {dest.name} (already downloaded; --force to refresh)")
            else:
                print(f"ok     {dest.name}: {res['bytes'] / 1e6:.1f} MB")

    # Layers fetched through an API client rather than a file URL (e.g. roads/Overpass).
    for name in layers:
        fetch = getattr(LAYERS[name], "fetch", None)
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
            print(f"FAILED {name}: {exc}")

    if events:
        print(f"trace  {write_trace(events, 'ingest-' + '-'.join(layers), TRACE_DIR)}")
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
    parser.add_argument("layers", nargs="+", help=f"{', '.join(ORDER)} or all")
    parser.add_argument("--force", action="store_true", help="re-download even if present")
    args = parser.parse_args(argv)
    layers = _resolve(args.layers)

    if args.command == "ingest":
        sys.exit(0 if asyncio.run(_ingest(layers, args.force)) else 1)
    if args.command == "process":
        _process(layers)
        return
    # run: one layer at a time, because later layers need the boundary and grid
    for name in layers:
        if not asyncio.run(_ingest([name], args.force)):
            sys.exit(1)
        _process([name])


if __name__ == "__main__":
    main()
