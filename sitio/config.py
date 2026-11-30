"""Settings shared by every layer. Values come from the environment where it makes sense."""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

# Study area: Azcapotzalco (INEGI keys: state 09, municipality 002)
STATE = "09"
MUN = "002"
CVEGEO_MUN = STATE + MUN
ALCALDIA_NAME = "Azcapotzalco"

# Analysis grid: H3 resolution 9 (~0.1 km2 per cell)
H3_RES = int(os.getenv("H3_RES", "9"))

# CRSs: WGS84 for storage and the web, UTM 14N for anything measured in metres
CRS_WGS84 = "EPSG:4326"
CRS_METRIC = "EPSG:32614"

DATA_DIR = Path(os.getenv("DATA_DIR", "data"))
RAW_DIR = DATA_DIR / "raw"
CLEAN_DIR = DATA_DIR / "clean"
TRACE_DIR = Path(os.getenv("TRACE_DIR", "bench/traces"))

DATABASE_URL = os.getenv("DATABASE_URL", "postgresql+psycopg://sitio:sitio@localhost:5433/sitio")

DOWNLOAD_CONCURRENCY = int(os.getenv("DOWNLOAD_CONCURRENCY", "4"))


@dataclass(frozen=True)
class Source:
    """A downloadable file. `page` is where to get it by hand if the direct URL breaks."""

    layer: str
    url: str
    filename: str
    page: str
    license: str

    @property
    def dest(self) -> Path:
        return RAW_DIR / self.layer / self.filename


def _url(layer: str, default: str) -> str:
    return os.getenv(f"SOURCE_URL_{layer.upper()}", default)


SOURCES: dict[str, Source] = {
    "boundaries": Source(
        layer="boundaries",
        url=_url(
            "boundaries",
            "https://www.inegi.org.mx/contenidos/productos/prod_serv/contenidos/espanol/"
            "bvinegi/productos/geografia/marcogeo/889463807469/09_ciudaddemexico.zip",
        ),
        filename="09_ciudaddemexico.zip",
        page="https://www.inegi.org.mx/app/biblioteca/ficha.html?upc=889463807469",
        license="INEGI Términos de Libre Uso de la Información",
    ),
    "census": Source(
        layer="census",
        url=_url(
            "census",
            "https://www.inegi.org.mx/contenidos/programas/ccpv/2020/datosabiertos/"
            "ageb_manzana/ageb_mza_urbana_09_cpv2020_csv.zip",
        ),
        filename="ageb_mza_urbana_09_cpv2020_csv.zip",
        page="https://www.inegi.org.mx/programas/ccpv/2020/#datos_abiertos",
        license="INEGI Términos de Libre Uso de la Información",
    ),
}
