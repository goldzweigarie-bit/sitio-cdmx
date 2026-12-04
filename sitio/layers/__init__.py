"""Un módulo por capa de datos. Cada uno expone `process()` y una forma de descarga:
`DOWNLOADS` (archivos), `fetch(force)` (cliente bloqueante) o `afetch(force)` (asíncrono).

ORDER es el orden de construcción: las capas posteriores leen la cuadrícula y el
límite que produce `boundaries`.
"""

from . import boundaries, buildings, census, denue, hazards, roads, score, streetview

LAYERS = {
    "boundaries": boundaries,
    "census": census,
    "roads": roads,
    "denue": denue,
    "buildings": buildings,
    "hazards": hazards,
    "streetview": streetview,
    "score": score,
}

ORDER = list(LAYERS)
