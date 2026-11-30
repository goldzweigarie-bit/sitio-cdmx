COMPOSE := docker compose
RUN     := $(COMPOSE) run --rm worker
LAYER   ?= all

.PHONY: help build up down logs ingest process layer all test lint psql snapshot

help:  ## List targets
	@grep -E '^[a-z-]+:.*##' Makefile | sed 's/:.*##/ -/'

build:  ## Build the worker and API images
	$(COMPOSE) --profile tools build

up:  ## Start db, api and web (map at http://localhost:8080)
	$(COMPOSE) up -d db api web

down:  ## Stop everything (data stays in the pgdata volume)
	$(COMPOSE) down

logs:  ## Follow API logs
	$(COMPOSE) logs -f api

ingest:  ## Step 3: download raw data, e.g. make ingest LAYER=census
	$(RUN) python -m sitio ingest $(LAYER)

process:  ## Steps 4-5: clean, aggregate to H3, load to PostGIS
	$(RUN) python -m sitio process $(LAYER)

layer: ingest process  ## Ingest + process one layer

all:  ## Run every layer in order
	$(RUN) python -m sitio run all

test:  ## Step 6: run the test suite
	$(RUN) pytest -q

lint:  ## Ruff lint
	$(RUN) ruff check .

psql:  ## Open a psql shell
	$(COMPOSE) exec db psql -U $${POSTGRES_USER:-sitio} $${POSTGRES_DB:-sitio}

snapshot:  ## Step 10: dump PostGIS to snapshots/ for the hosted demo
	mkdir -p snapshots
	$(COMPOSE) exec -T db pg_dump -U $${POSTGRES_USER:-sitio} -Fc $${POSTGRES_DB:-sitio} > snapshots/sitio-$$(date +%Y%m%d).dump
	@ls -lh snapshots | tail -1
