"""Small file helpers shared by layers."""

from __future__ import annotations

import zipfile
from fnmatch import fnmatch
from pathlib import Path


def extract(zip_path: Path) -> Path:
    """Unzip next to the archive once; return the folder."""
    if not zip_path.exists():
        raise FileNotFoundError(
            f"{zip_path} is missing. Run `make ingest` for this layer, or download it by "
            "hand from the source page in sitio/config.py and put it at that path."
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
    """The single file under `root` matching `pattern` (case-insensitive on the name)."""
    pat = pattern.lower()
    hits = [
        p
        for p in root.rglob("*")
        if p.is_file() and "__MACOSX" not in p.parts and fnmatch(p.name.lower(), pat)
    ]
    if len(hits) != 1:
        raise FileNotFoundError(f"expected one {pattern!r} under {root}, found {len(hits)}")
    return hits[0]
