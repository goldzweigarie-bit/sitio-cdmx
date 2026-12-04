# sitio-cdmx

Tablero de **aptitud de sitio** para **Azcapotzalco, Ciudad de México**. Capas de
datos abiertos se armonizan en una sola cuadrícula H3 (resolución 9, ~0.1 km² por
celda) en PostGIS, se califican para uso comercial e industrial ligero y se
muestran en un mapa interactivo.

Estado: semana 2. Capas listas: límites + cuadrícula, censo, vialidades, DENUE, edificios y peligros, y una primera calificación comercial e industrial.

## Inicio rápido

Requiere Docker Desktop y `make`.

```bash
cp .env.example .env          # agrega DENUE_TOKEN
make build && make up         # PostGIS, API en :8000, mapa en :8080
make all                      # descarga y carga todas las capas (~5-10 min la primera vez)
open http://localhost:8080
```

Una capa a la vez:

```bash
make layer LAYER=boundaries   # va primero: construye la cuadrícula H3
make layer LAYER=census
make layer LAYER=roads
make layer LAYER=denue        # requiere DENUE_TOKEN en .env
make layer LAYER=buildings    # huellas de Overture Maps
make layer LAYER=hazards      # Atlas de Riesgos (sismo, inundación)
make layer LAYER=streetview   # imágenes de calle de Mapillary (requiere MAPILLARY_TOKEN)
make layer LAYER=score        # calificación: combina las capas anteriores
```

Si el INEGI mueve un archivo, el comando imprime la página de donde bajarlo y la
ruta donde guardarlo; después `make process LAYER=<nombre>` sigue desde ahí. También
se puede cambiar la URL directa en `.env` (`SOURCE_URL_CENSUS=...`).

## Estructura

```text
sitio/            paquete del pipeline: python -m sitio {ingest,process,run} <capa|all>
  config.py       área de estudio, CRS, resolución H3, URL de las fuentes
  download.py     descargas asíncronas: semáforo, reintentos, manifiestos, trazas de Gantt
  harmonize.py    relleno de conteos suprimidos y reparto por área (pandas puro)
  h3grid.py       cuadrícula H3 con cobertura completa del borde
  denue_api.py    consultas paginadas al DENUE y clasificación SCIAN
  mapillary_api.py  teselas de cobertura de Mapillary y muestreo por celda
  morphology.py   área, perímetro y compacidad de huellas (vectorizado y Python puro)
  scoring.py      normalización por percentil, pesos por perfil y penalización por riesgo
  layers/         un módulo por capa: boundaries, census, roads, denue, buildings, hazards, streetview, score
api/              FastAPI, servida por gunicorn con workers prefork
web/              mapa MapLibre detrás de nginx (que redirige /api)
db/init/          SQL que corre al crear la base
bench/            scripts de benchmark, trazas y resultados
tests/            pytest
```

## Flujo de trabajo

Cada capa pasa por el mismo ciclo: issue → rama `layer/<nombre>` → ingesta →
procesamiento → carga → pruebas → benchmark → exponer en la API y el mapa → PR
(CI en verde) → `make snapshot` y etiqueta. `make help` lista todos los comandos.

## Datos

Ver [DATA_LICENSES.md](DATA_LICENSES.md). Los datos nunca se suben al repositorio;
`make all` los reconstruye.

## Licencia

MIT
