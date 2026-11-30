# Benchmarks

Cada benchmark reporta la máquina (`os.cpu_count()`), la base contra la que se mide
cada aceleración y la mediana de 3 corridas.

| Etapa | Pregunta | Script | Estado |
| --- | --- | --- | --- |
| Ingesta | Descargas secuenciales vs. hilos vs. asíncronas | `bench_ingest.py` | hecho |
| Morfología | Python puro, pool de procesos T(N), shapely por objeto y vectorizado | `bench_morphology.py` | semana 2 |
| Segmentación | T(1), T(2), T(4), T(8) con un pool de procesos | `bench_segment.py` | semana 3 |
| API | Peticiones/s con K = 1, 2, 4 workers prefork | `bench_api.py` | semana 4 |

`python -m sitio ingest ...` ya escribe una traza de Gantt de cada descarga en
`bench/traces/` (un evento JSON por tarea: inicio, fin, estado).

Los resultados van en `bench/results/`; las figuras, en `bench/figures/`.

Correr: `docker compose run --rm worker python bench/bench_ingest.py`.
