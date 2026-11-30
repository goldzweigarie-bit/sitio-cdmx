# Benchmark de ingesta (DENUE)

16 páginas de 200 registros de Azcapotzalco, 8 hilos / peticiones en vuelo, mediana de 3 corridas. CPU lógicas: 8. Base del speedup: secuencial.

| Método | T mediana (s) | Speedup vs. secuencial | Peticiones en vuelo (promedio) |
| --- | --- | --- | --- |
| secuencial | 8.16 | 1.00 | 1.0 |
| hilos | 1.86 | 4.38 | 6.5 |
| asyncio | 2.10 | 3.88 | 6.4 |

Diagramas de Gantt: `bench/figures/ingest_<método>.png`.
