# sitio-cdmx

Site suitability dashboard for **Azcapotzalco, Mexico City**. Open data layers are
harmonized onto one H3 grid (resolution 9, ~0.1 km² per cell) in PostGIS, scored
for retail and light-industrial use, and shown on an interactive map.

Status: week 1. Layers built so far are boundaries + grid, census and roads.

## Quick start

Requires Docker (Docker Desktop or OrbStack) and `make`.

```bash
cp .env.example .env
make build && make up        # PostGIS, API on :8000, map on :8080
make all                     # download and load every layer (~5-10 min the first time)
open http://localhost:8080
```

One layer at a time:

```bash
make layer LAYER=boundaries   # must run first: it builds the H3 grid
make layer LAYER=census
make layer LAYER=roads
```

If INEGI moves a file, the command prints the page to download it from and the
path to save it at, then `make process LAYER=<name>` continues from there. A
direct URL can also be overridden in `.env` (`SOURCE_URL_CENSUS=...`).

## Layout

```text
sitio/            pipeline package: python -m sitio {ingest,process,run} <layer|all>
  config.py       study area, CRS, H3 resolution, source URLs
  download.py     async downloads: semaphore, retries, manifests, Gantt traces
  harmonize.py    suppressed-count filling and area-weighted transfer (pure pandas)
  h3grid.py       H3 grid with full edge coverage
  layers/         one module per layer: boundaries, census, roads
api/              FastAPI, served by gunicorn with prefork workers
web/              MapLibre map behind nginx (proxies /api)
db/init/          SQL run when the database is first created
bench/            benchmark scripts, traces and results
tests/            pytest
```

## Workflow

Each layer goes through the same loop: issue → branch `layer/<name>` → ingest →
process → load → test → benchmark → expose in the API and map → PR (CI green) →
`make snapshot` and tag. `make help` lists every command.

## Data

See [DATA_LICENSES.md](DATA_LICENSES.md). Data is never committed; `make all`
rebuilds it.

## License

MIT
