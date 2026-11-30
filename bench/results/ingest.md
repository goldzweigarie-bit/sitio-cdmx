# Benchmark de ingesta (DENUE)

16 páginas de 200 registros de Azcapotzalco, 8 hilos / peticiones en vuelo, mediana de 3 corridas. CPU lógicas: 8. Base del speedup: secuencial.

| Método | T mediana (s) | Speedup vs. secuencial | Peticiones en vuelo (promedio) |
| --- | --- | --- | --- |
| secuencial | 8.10 | 1.00 | 1.0 |
| hilos | 1.70 | 4.78 | 6.9 |
| asyncio | 1.88 | 4.31 | 6.1 |

Diagramas de Gantt: `bench/figures/ingest_<método>.png`.
