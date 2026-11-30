"""Utilidades de archivos compartidas por las capas."""

from __future__ import annotations

import zipfile
from fnmatch import fnmatch
from pathlib import Path


def extract(zip_path: Path) -> Path:
    """Descomprime una sola vez junto al archivo; devuelve la carpeta."""
    if not zip_path.exists():
        raise FileNotFoundError(
            f"Falta {zip_path}. Corre `make ingest` para esta capa, o descárgalo a mano "
            "de la página de la fuente en sitio/config.py y ponlo en esa ruta."
        )
    out = zip_path.with_suffix("")
    marker = out / ".extracted"
    if not marker.exists():
        out.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(zip_path) as zf:
            zf.extractall(out)
        marker.touch()
    return out


def find_one(root: Path, pattern: str) -> Path:
    """El único archivo bajo `root` que coincide con `pattern` (sin distinguir mayúsculas)."""
    pat = pattern.lower()
    hits = [
        p
        for p in root.rglob("*")
        if p.is_file() and "__MACOSX" not in p.parts and fnmatch(p.name.lower(), pat)
    ]
    if len(hits) != 1:
        raise FileNotFoundError(f"se esperaba un {pattern!r} en {root}, se encontraron {len(hits)}")
    return hits[0]
