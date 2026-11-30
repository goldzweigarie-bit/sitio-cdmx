import asyncio

import pytest

from sitio.download import gather_bounded


def _run(coro):
    return asyncio.run(coro)


def test_gather_bounded_never_exceeds_limit():
    in_flight = 0
    peak = 0

    async def work(i):
        nonlocal in_flight, peak
        in_flight += 1
        peak = max(peak, in_flight)
        await asyncio.sleep(0.01)
        in_flight -= 1
        return i * 2

    results, trace = _run(gather_bounded(range(20), work, limit=4))
    assert results == [i * 2 for i in range(20)]
    assert peak == 4
    assert len(trace) == 20


def test_gather_bounded_overlaps_waits():
    async def wait(_):
        await asyncio.sleep(0.05)

    results, trace = _run(gather_bounded(range(10), wait, limit=10))
    total = max(e.end for e in trace)
    assert total < 0.25  # 10 waits of 0.05 s overlapped, not 0.5 s in series


def test_gather_bounded_records_failures_without_stopping():
    async def maybe_fail(i):
        if i == 2:
            raise ValueError("boom")
        return i

    results, trace = _run(gather_bounded(range(4), maybe_fail, limit=2))
    assert isinstance(results[2], ValueError)
    assert [r for r in results if not isinstance(r, Exception)] == [0, 1, 3]
    assert sorted(e.status for e in trace) == ["error", "ok", "ok", "ok"]


def test_gather_bounded_rejects_zero_limit():
    with pytest.raises(ValueError):
        _run(gather_bounded([1], lambda x: asyncio.sleep(0), limit=0))


def test_download_file_retries_then_writes_manifest(tmp_path):
    httpx = pytest.importorskip("httpx")
    from sitio.download import download_file

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        if calls["n"] < 3:
            return httpx.Response(503)
        return httpx.Response(200, content=b"hello")

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await download_file(
                client, "https://x/f.zip", tmp_path / "f.zip", base_delay=0.0
            )

    manifest = _run(go())
    assert calls["n"] == 3
    assert (tmp_path / "f.zip").read_bytes() == b"hello"
    assert manifest["bytes"] == 5 and manifest["attempts"] == 3
    assert (tmp_path / "f.zip.manifest.json").exists()


def test_download_file_does_not_retry_404(tmp_path):
    httpx = pytest.importorskip("httpx")
    from sitio.download import download_file

    calls = {"n": 0}

    def handler(request):
        calls["n"] += 1
        return httpx.Response(404)

    async def go():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            await download_file(client, "https://x/f.zip", tmp_path / "f.zip", base_delay=0.0)

    with pytest.raises(httpx.HTTPStatusError):
        _run(go())
    assert calls["n"] == 1
