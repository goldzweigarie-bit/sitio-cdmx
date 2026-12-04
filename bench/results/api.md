# Carga sobre la API

Cliente: varios procesos, cada uno con asyncio + httpx; mediana de 3 corridas.
S(K) = X(K)/X(1) y E(K) = S(K)/K sobre el throughput X.

| endpoint | K | peticiones/s | p50 ms | p95 ms | errores | S(K) | E(K) |
|---|---:|---:|---:|---:|---:|---:|---:|
| catchment | 1 | 47.3 | 667 | 815 | 1 | 1.00 | 1.00 |
| catchment | 2 | 86.2 | 360 | 504 | 5 | 1.82 | 0.91 |
| catchment | 4 | 139.2 | 213 | 415 | 7 | 2.94 | 0.74 |
| catchment | 8 | 158.3 | 146 | 390 | 6 | 3.35 | 0.42 |
| score | 1 | 966.6 | 32 | 36 | 0 | 1.00 | 1.00 |
| score | 2 | 1476.6 | 20 | 27 | 0 | 1.53 | 0.76 |
| score | 4 | 1463.1 | 18 | 36 | 0 | 1.51 | 0.38 |
| score | 8 | 1443.9 | 18 | 35 | 0 | 1.49 | 0.19 |
