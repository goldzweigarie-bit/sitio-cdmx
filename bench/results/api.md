# Carga sobre la API

Cliente: 1 proceso asyncio + httpx.
S(K) = X(K)/X(1) y E(K) = S(K)/K sobre el throughput X.

| endpoint | K | peticiones/s | p50 ms | p95 ms | errores | S(K) | E(K) |
|---|---:|---:|---:|---:|---:|---:|---:|
| catchment | 1 | 244.9 | 123 | 188 | 0 | 1.00 | 1.00 |
| catchment | 2 | 290.3 | 73 | 219 | 0 | 1.19 | 0.59 |
| catchment | 4 | 228.8 | 121 | 226 | 0 | 0.93 | 0.23 |
| catchment | 8 | 293.4 | 60 | 289 | 0 | 1.20 | 0.15 |
| score | 1 | 307.4 | 70 | 281 | 0 | 1.00 | 1.00 |
| score | 2 | 400.8 | 58 | 200 | 0 | 1.30 | 0.65 |
| score | 4 | 353.4 | 65 | 229 | 0 | 1.15 | 0.29 |
| score | 8 | 250.4 | 90 | 312 | 0 | 0.81 | 0.10 |
