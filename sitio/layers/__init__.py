"""One module per data layer. Each exposes `ingest(force)` and `process()`.

ORDER is the build order: later layers read the grid and boundary that
`boundaries` produces.
"""

from . import boundaries, census, roads

LAYERS = {
    "boundaries": boundaries,
    "census": census,
    "roads": roads,
}

ORDER = list(LAYERS)
