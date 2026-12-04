"""Lógica de la API sin base de datos: pesos y rutas."""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))

import routing  # noqa: E402
import weights  # noqa: E402

from sitio.scoring import FEATURES, WEIGHTS  # noqa: E402


def test_api_defaults_match_pipeline():
    assert weights.DEFAULTS == WEIGHTS
    assert set(weights.FEATURES) == set(FEATURES)


def test_normalize_rescales_and_fills():
    w = weights.normalize({"pop_walk": 2, "coverage": 2, "unknown": 9})
    assert w["pop_walk"] == 0.5 and w["coverage"] == 0.5
    assert sum(w.values()) == pytest.approx(1)
    assert w["competition"] == 0


def test_normalize_rejects_bad_weights():
    with pytest.raises(ValueError, match="negativos"):
        weights.normalize({"pop_walk": -1, "coverage": 2})
    with pytest.raises(ValueError, match="mayor que 0"):
        weights.normalize({"pop_walk": 0})


def _line_network():
    # 1 -> 2 -> 3 en una sola dirección, tramos de 400 m de calle residencial
    rows = [
        (1, 2, 400.0, "residential", -99.20, 19.48, -99.196, 19.48),
        (2, 3, 400.0, "residential", -99.196, 19.48, -99.192, 19.48),
    ]
    return routing.Network.from_rows(rows)


def test_drive_respects_one_way_and_time_limit():
    net = _line_network()
    # 400 m a 20 km/h = 72 s por tramo
    assert set(routing.reachable(net, 1, 150, "drive")) == {1, 2, 3}
    assert set(routing.reachable(net, 1, 100, "drive")) == {1, 2}
    assert set(routing.reachable(net, 3, 600, "drive")) == {3}  # sentido contrario


def test_walk_ignores_direction():
    net = _line_network()
    # 400 m a 4.8 km/h = 300 s por tramo
    assert routing.reachable(net, 3, 600, "walk") == pytest.approx({3: 0, 2: 300, 1: 600})


def test_nearest_node():
    net = _line_network()
    assert net.nearest_node(-99.1955, 19.4801) == 2
