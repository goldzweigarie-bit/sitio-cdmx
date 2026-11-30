# Benchmark de morfología (edificios de Overture)

83107 huellas de Azcapotzalco: área, perímetro y compacidad. CPU lógicas: 8. Mediana de 3 corridas.

| Variante | T mediana (s) | Speedup vs. Python puro (1 proceso) |
| --- | --- | --- |
| Python puro, 1 proceso | 0.132 | 1.0 |
| Python puro, pool de 1 procesos | 0.733 | 0.2 |
| Python puro, pool de 2 procesos | 0.875 | 0.2 |
| Python puro, pool de 4 procesos | 0.225 | 0.6 |
| Python puro, pool de 8 procesos | 0.185 | 0.7 |
| bucle Python + shapely por objeto | 0.065 | 2.0 |
| shapely vectorizado | 0.005 | 28.2 |

## Pool de procesos: speedup y eficiencia

Base: el mismo pool con 1 proceso, S(N) = T(1)/T(N), E(N) = S(N)/N. Incluye arrancar procesos y copiar las coordenadas.

| N | T(N) (s) | S(N) | E(N) |
| --- | --- | --- | --- |
| 1 | 0.733 | 1.00 | 1.00 |
| 2 | 0.875 | 0.84 | 0.42 |
| 4 | 0.225 | 3.26 | 0.82 |
| 8 | 0.185 | 3.97 | 0.50 |
