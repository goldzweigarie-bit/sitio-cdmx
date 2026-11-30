"""Descargas con concurrencia acotada, reintentos, un manifiesto por archivo y traza de Gantt.

La etapa de ingesta espera a la red, así que solapa las esperas en un solo event
loop (asyncio) y limita con un semáforo cuántas peticiones hay en vuelo.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import random
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import asdict, dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import TypeVar

T = TypeVar("T")
R = TypeVar("R")

RETRYABLE_STATUS = {408, 425, 429, 500, 502, 503, 504}


@dataclass
class TraceEvent:
    """La vida de una tarea en la línea de tiempo: segundos desde que empezó el lote."""

    name: str
    start: float
    end: float
    status: str
    detail: str = ""


async def gather_bounded(
    items: Iterable[T],
    worker: Callable[[T], Awaitable[R]],
    limit: int,
    name: Callable[[T], str] = str,
) -> tuple[list[R | BaseException], list[TraceEvent]]:
    """Ejecuta `worker` sobre cada elemento, como máximo `limit` a la vez.

    Devuelve los resultados en el orden de entrada (una excepción en lugar de cada
    elemento que falló) y una traza de cuándo ocupó cada tarea un lugar.
    """
    if limit < 1:
        raise ValueError("limit debe ser >= 1")
    sem = asyncio.Semaphore(limit)
    t0 = time.perf_counter()
    trace: list[TraceEvent] = []

    async def run(item: T) -> R | BaseException:
        async with sem:
            start = time.perf_counter() - t0
            status, detail = "cancelled", ""
            try:
                result = await worker(item)
                status, detail = "ok", ""
                return result
            except Exception as exc:  # se registra, no se lanza: una falla no detiene el lote
                status, detail = "error", repr(exc)
                return exc
            finally:
                trace.append(
                    TraceEvent(name(item), start, time.perf_counter() - t0, status, detail)
                )

    results = await asyncio.gather(*(run(i) for i in items))
    trace.sort(key=lambda e: e.start)
    return list(results), trace


def write_trace(events: list[TraceEvent], label: str, trace_dir: Path) -> Path:
    trace_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
    path = trace_dir / f"{label}-{stamp}.json"
    path.write_text(json.dumps([asdict(e) for e in events], indent=2))
    return path


async def download_file(
    client,  # httpx.AsyncClient
    url: str,
    dest: Path,
    *,
    retries: int = 4,
    base_delay: float = 1.0,
    force: bool = False,
) -> dict:
    """Descarga `url` a `dest` por partes, reintentando fallas transitorias con espera exponencial.

    Escribe `<dest>.manifest.json` con URL, tamaño, SHA-256 y hora. Omite la descarga
    si `dest` ya existe, salvo con `force`.
    """
    import httpx

    manifest_path = dest.with_name(dest.name + ".manifest.json")
    if dest.exists() and not force:
        return {"path": str(dest), "skipped": True}

    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    for attempt in range(1, retries + 1):
        try:
            sha, size = hashlib.sha256(), 0
            async with client.stream("GET", url) as resp:
                resp.raise_for_status()
                with tmp.open("wb") as fh:
                    async for chunk in resp.aiter_bytes(1 << 16):
                        fh.write(chunk)
                        sha.update(chunk)
                        size += len(chunk)
            tmp.replace(dest)
            manifest = {
                "url": url,
                "path": str(dest),
                "bytes": size,
                "sha256": sha.hexdigest(),
                "downloaded_at": datetime.now(UTC).isoformat(),
                "attempts": attempt,
            }
            manifest_path.write_text(json.dumps(manifest, indent=2))
            return manifest
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code not in RETRYABLE_STATUS or attempt == retries:
                raise
        except httpx.TransportError:
            if attempt == retries:
                raise
        await asyncio.sleep(base_delay * 2 ** (attempt - 1) + random.uniform(0, base_delay))
    raise RuntimeError("inalcanzable")


class FetchError(RuntimeError):
    """Una petición que falló definitivamente. El mensaje nunca incluye la URL, porque
    algunas URL llevan un token de API."""


async def fetch_json(
    client,  # httpx.AsyncClient
    url: str,
    *,
    label: str,
    retries: int = 4,
    base_delay: float = 1.0,
):
    """GET a `url` y parsea JSON, reintentando fallas transitorias con espera exponencial."""
    import httpx

    for attempt in range(1, retries + 1):
        try:
            resp = await client.get(url)
            resp.raise_for_status()
            return resp.json()
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code not in RETRYABLE_STATUS or attempt == retries:
                raise FetchError(f"{label}: HTTP {code}") from None
        except httpx.TransportError as exc:
            if attempt == retries:
                raise FetchError(f"{label}: {type(exc).__name__} tras {attempt} intentos") from None
        except ValueError:
            raise FetchError(f"{label}: la respuesta no es JSON") from None
        await asyncio.sleep(base_delay * 2 ** (attempt - 1) + random.uniform(0, base_delay))
    raise RuntimeError("inalcanzable")


async def download_all(
    jobs: list[tuple[str, Path]],
    *,
    limit: int,
    timeout: float = 120.0,
    force: bool = False,
) -> tuple[list[dict | BaseException], list[TraceEvent]]:
    """Descarga pares (url, destino) con como máximo `limit` en vuelo."""
    import httpx

    headers = {"User-Agent": "sitio-cdmx/0.1 (open-data research)"}
    async with httpx.AsyncClient(
        timeout=httpx.Timeout(timeout, connect=20.0), follow_redirects=True, headers=headers
    ) as client:
        return await gather_bounded(
            jobs,
            lambda job: download_file(client, job[0], job[1], force=force),
            limit=limit,
            name=lambda job: job[1].name,
        )
