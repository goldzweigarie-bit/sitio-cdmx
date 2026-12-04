# Benchmark de segmentación (SegFormer-B0, CPU)

64 imágenes de Mapillary de 1024 px. CPU lógicas: 16. Mediana de 3 corridas. Base de cada speedup: la misma forma con N = 1.

| Forma | N | T(N) (s) | Imágenes/s | S(N) | E(N) |
| --- | --- | --- | --- | --- | --- |
| procesos | 1 | 23.24 | 2.8 | 1.00 | 1.00 |
| procesos | 2 | 13.31 | 4.8 | 1.75 | 0.87 |
| procesos | 4 | 9.79 | 6.5 | 2.37 | 0.59 |
| procesos | 8 | 9.65 | 6.6 | 2.41 | 0.30 |
| procesos | 16 | 9.58 | 6.7 | 2.43 | 0.15 |
| hilos | 1 | 22.39 | 2.9 | 1.00 | 1.00 |
| hilos | 2 | 12.85 | 5.0 | 1.74 | 0.87 |
| hilos | 4 | 9.00 | 7.1 | 2.49 | 0.62 |
| hilos | 8 | 8.57 | 7.5 | 2.61 | 0.33 |
| hilos | 16 | 8.39 | 7.6 | 2.67 | 0.17 |
| intra-op | 1 | 22.45 | 2.9 | 1.00 | 1.00 |
| intra-op | 2 | 14.86 | 4.3 | 1.51 | 0.76 |
| intra-op | 4 | 10.46 | 6.1 | 2.15 | 0.54 |
| intra-op | 8 | 8.96 | 7.1 | 2.51 | 0.31 |
| intra-op | 16 | 10.33 | 6.2 | 2.17 | 0.14 |
