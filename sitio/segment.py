"""Segmentación semántica de las imágenes de calle, en un pool de procesos.

Modelo: SegFormer-B0 entrenado en Cityscapes (19 clases de escena urbana), de
Hugging Face: nvidia/segformer-b0-finetuned-cityscapes-512-1024. Se usa tal cual,
sin reentrenar, en CPU.

Por imagen se guarda la proporción de píxeles de cada clase. Por celda, la capa
streetview promedia esas proporciones: vegetación (índice de verde visible),
banqueta, edificio, cielo, autos y personas.

Esta etapa calcula (CPU ≈ reloj): cada proceso carga el modelo una vez y usa un
solo hilo de PyTorch, para que el reparto entre procesos sea lo único que cambia
al medir T(N).

Uso:
    docker compose run --rm worker python -m sitio.segment --workers 4
"""

from __future__ import annotations

import argparse
import os
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import pandas as pd

from .config import CLEAN_DIR, RAW_DIR

MODEL = os.getenv("SEGMENT_MODEL", "nvidia/segformer-b0-finetuned-cityscapes-512-1024")
IMG_DIR = RAW_DIR / "streetview" / "img"
OUT = CLEAN_DIR / "streetview" / "segmentation.parquet"

CITYSCAPES = [
    "road", "sidewalk", "building", "wall", "fence", "pole", "traffic_light",
    "traffic_sign", "vegetation", "terrain", "sky", "person", "rider", "car",
    "truck", "bus", "train", "motorcycle", "bicycle",
]  # fmt: skip

_model = None
_processor = None


def shares_from_labels(labels, n_classes: int = len(CITYSCAPES)) -> dict[str, float]:
    """Mapa de etiquetas (arreglo de enteros) -> proporción de píxeles por clase."""
    import numpy as np

    counts = np.bincount(np.asarray(labels).ravel(), minlength=n_classes)[:n_classes]
    total = counts.sum()
    return {
        name: float(c / total) if total else 0.0 for name, c in zip(CITYSCAPES, counts, strict=True)
    }


def init_worker(torch_threads: int = 1) -> None:
    """Carga el modelo una vez por proceso (initializer del pool)."""
    global _model, _processor
    import torch
    from transformers import AutoImageProcessor, SegformerForSemanticSegmentation

    torch.set_num_threads(torch_threads)
    _processor = AutoImageProcessor.from_pretrained(MODEL)
    _model = SegformerForSemanticSegmentation.from_pretrained(MODEL).eval()


def segment_file(path: str) -> dict:
    """Una imagen -> {id, proporciones por clase}. Requiere init_worker en este proceso."""
    import torch
    from PIL import Image

    if _model is None:
        init_worker()
    with Image.open(path) as im:
        image = im.convert("RGB")
    inputs = _processor(images=image, return_tensors="pt")
    with torch.inference_mode():
        logits = _model(**inputs).logits  # (1, 19, H/4, W/4): basta para proporciones
    labels = logits.argmax(dim=1)[0].numpy()
    return {"id": Path(path).stem, **shares_from_labels(labels)}


def run(paths: list[str], workers: int, torch_threads: int = 1) -> list[dict]:
    """Segmenta `paths` con `workers` procesos (1 = en este mismo proceso)."""
    if workers <= 1:
        init_worker(torch_threads)
        return [segment_file(p) for p in paths]
    with ProcessPoolExecutor(
        max_workers=workers, initializer=init_worker, initargs=(torch_threads,)
    ) as pool:
        return list(pool.map(segment_file, paths, chunksize=4))


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    ap.add_argument("--workers", type=int, default=min(4, os.cpu_count() or 1))
    ap.add_argument("--force", action="store_true", help="volver a segmentar todo")
    args = ap.parse_args()

    paths = sorted(str(p) for p in IMG_DIR.glob("*.jpg"))
    if not paths:
        raise SystemExit("No hay imágenes: corre primero `make ingest LAYER=streetview`.")
    done = pd.read_parquet(OUT) if OUT.exists() and not args.force else pd.DataFrame()
    seen = set(done["id"]) if not done.empty else set()
    todo = [p for p in paths if Path(p).stem not in seen]
    print(f"{len(paths)} imágenes, {len(todo)} por segmentar, {args.workers} procesos")
    if todo:
        t0 = time.perf_counter()
        rows = run(todo, args.workers)
        dt = time.perf_counter() - t0
        out = pd.concat([done, pd.DataFrame(rows)], ignore_index=True)
        OUT.parent.mkdir(parents=True, exist_ok=True)
        out.to_parquet(OUT, index=False)
        print(f"segmentadas {len(rows)} en {dt:.1f} s ({len(rows) / dt:.1f} imágenes/s) -> {OUT}")
    print("Siguiente: `make process LAYER=streetview` para promediar por celda.")


if __name__ == "__main__":
    main()
