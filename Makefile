COMPOSE := docker compose
RUN     := $(COMPOSE) run --rm worker
LAYER   ?= all
STAGE   ?= ingest
API_KS  ?= 1 2 4 8

.PHONY: help build up down logs ingest process layer all test lint bench bench-api psql snapshot static

help:  ## Lista los comandos
	@grep -E '^[a-z-]+:.*##' Makefile | sed 's/:.*##/ -/'

build:  ## Construye las imágenes del worker y la API
	$(COMPOSE) --profile tools build

up:  ## Levanta db, api y web (mapa en http://localhost:8080)
	$(COMPOSE) up -d db api web

down:  ## Detiene todo (los datos quedan en el volumen pgdata)
	$(COMPOSE) down

logs:  ## Sigue los logs de la API
	$(COMPOSE) logs -f api

ingest:  ## Paso 3: descarga datos crudos, p. ej. make ingest LAYER=census
	$(RUN) python -m sitio ingest $(LAYER)

process:  ## Pasos 4-5: limpia, agrega a H3 y carga en PostGIS
	$(RUN) python -m sitio process $(LAYER)

layer: ingest process  ## Ingesta + procesamiento de una capa

all:  ## Corre todas las capas en orden
	$(RUN) python -m sitio run all

test:  ## Paso 6: corre las pruebas
	$(RUN) pytest -q

lint:  ## Revisa el código con ruff
	$(RUN) ruff check .

bench:  ## Paso 7: benchmark, p. ej. make bench STAGE=ingest
	$(RUN) python bench/bench_$(STAGE).py

bench-api:  ## Paso 8: carga sobre la API con K procesos, p. ej. make bench-api API_KS="1 2 4"
	rm -f bench/results/api.jsonl
	for k in $(API_KS); do \
	  WEB_CONCURRENCY=$$k $(COMPOSE) up -d --force-recreate api || exit 1; \
	  $(RUN) python bench/bench_api.py run --k $$k || exit 1; \
	done
	$(RUN) python bench/bench_api.py report
	$(COMPOSE) up -d --force-recreate api

static:  ## Exporta la demo estática a web/data/ para GitHub Pages (requiere make up)
	$(COMPOSE) run --rm --user $$(id -u):$$(id -g) worker python -m sitio.static_site

psql:  ## Abre una consola psql
	$(COMPOSE) exec db psql -U $${POSTGRES_USER:-sitio} $${POSTGRES_DB:-sitio}

snapshot:  ## Paso 10: respaldo de PostGIS en snapshots/ para la demo
	mkdir -p snapshots
	$(COMPOSE) exec -T db pg_dump -U $${POSTGRES_USER:-sitio} -Fc $${POSTGRES_DB:-sitio} > snapshots/sitio-$$(date +%Y%m%d).dump
	@ls -lh snapshots | tail -1
