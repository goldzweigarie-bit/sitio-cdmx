"""API del DENUE del INEGI: armado de consultas, descarga por páginas y clasificación.

Sin dependencias geográficas, para poder probarlo por separado. La capa que pone
los resultados en la cuadrícula es sitio/layers/denue.py.

Referencia: https://www.inegi.org.mx/servicios/api_denue.html
BuscarAreaAct recibe, en orden: entidad, municipio, localidad, AGEB, manzana,
sector, subsector, rama, clase, nombre, registro inicial, registro final, id, token.
"""

from __future__ import annotations

import re
import time
from collections.abc import Awaitable, Callable

import pandas as pd

from .download import TraceEvent, gather_bounded

BASE = "https://www.inegi.org.mx/app/api/denue/v1/consulta/BuscarAreaAct"


def page_url(state: str, mun: str, page: int, size: int, token: str) -> str:
    """URL de los registros [(page-1)*size + 1, page*size] de todos los establecimientos
    de un municipio."""
    first = (page - 1) * size + 1
    last = page * size
    return f"{BASE}/{state}/{mun}/0/0/0/0/0/0/0/0/{first}/{last}/0/{token}"


async def fetch_pages(
    fetch_page: Callable[[int], Awaitable[list]],
    *,
    page_size: int,
    limit: int,
    wave: int | None = None,
) -> tuple[dict[int, list], list[TraceEvent]]:
    """Descarga las páginas 1, 2, 3, ... hasta que una llegue incompleta.

    El total no se conoce de antemano, así que las páginas salen en oleadas de `wave`
    peticiones, con como máximo `limit` en vuelo. La oleada con una página incompleta
    es la última. Las páginas después del final llegan vacías y se descartan.
    """
    wave = wave or 2 * limit
    t0 = time.perf_counter()
    pages: dict[int, list] = {}
    events: list[TraceEvent] = []
    first = 1
    while True:
        batch = list(range(first, first + wave))
        offset = time.perf_counter() - t0
        results, trace = await gather_bounded(
            batch, fetch_page, limit=limit, name=lambda p: f"página {p}"
        )
        for e in trace:
            e.start += offset
            e.end += offset
        events.extend(trace)
        for page, res in zip(batch, results, strict=True):
            if isinstance(res, BaseException):
                raise res
            if res:
                pages[page] = res
        sizes = [len(r) for r in results]
        short = [i for i, n in enumerate(sizes) if n < page_size]
        if short:
            # Una página incompleta seguida de una con datos significa que el servidor
            # devuelve menos registros de los pedidos: se saltarían registros, así que se
            # detiene con error.
            if any(sizes[i + 1 :] and max(sizes[i + 1 :]) > 0 for i in short):
                raise ValueError(
                    f"el servidor devolvió páginas incompletas antes del final (tamaños {sizes}); "
                    "baja DENUE_PAGE_SIZE"
                )
            return pages, events
        first += wave


# Prefijos SCIAN, en orden: gana la primera coincidencia.
CATEGORIES: list[tuple[str, tuple[str, ...]]] = [
    ("retail_large", ("4621",)),  # tiendas de autoservicio y departamentales
    ("retail", ("46",)),  # comercio al por menor
    ("food_service", ("722",)),  # preparación de alimentos y bebidas
    ("manufacturing", ("31", "32", "33")),  # industrias manufactureras
    ("wholesale", ("43",)),  # comercio al por mayor
    ("logistics", ("48", "49")),  # transportes, correos y almacenamiento
    ("offices", ("51", "52", "53", "54", "55", "56")),  # servicios profesionales y oficinas
]
RETAIL = ["retail_large", "retail", "food_service"]
INDUSTRIAL = ["manufacturing", "wholesale", "logistics"]


def categorize(scian: pd.Series) -> pd.Series:
    """Clase SCIAN de 6 dígitos -> una de CATEGORIES, u 'other'."""
    codes = scian.astype("string").str.strip().fillna("")
    out = pd.Series("other", index=scian.index, dtype="object")
    done = pd.Series(False, index=scian.index)
    for name, prefixes in CATEGORIES:
        hit = codes.str.startswith(prefixes) & ~done
        out[hit] = name
        done |= hit
    return out


_NUM = re.compile(r"\d+")


def estrato_midpoint(estrato: pd.Series) -> pd.Series:
    """Texto del estrato de personal ocupado -> estimación puntual de personas.

    "0 a 5 personas" -> 2.5; "251 y más personas" -> 251 (rango abierto: se usa el
    límite inferior, así los totales son conservadores); lo que no se pueda leer -> 0.
    """

    def one(text) -> float:
        nums = [int(n) for n in _NUM.findall(str(text))]
        if len(nums) >= 2:
            return (nums[0] + nums[1]) / 2
        if len(nums) == 1:
            return float(nums[0])
        return 0.0

    return estrato.map(one).astype("float64")
