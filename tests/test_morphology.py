import math

import pytest

shapely = pytest.importorskip("shapely")
np = pytest.importorskip("numpy")

from sitio.morphology import ring_area_perimeter  # noqa: E402


def test_ring_area_perimeter_square():
    square = [(0, 0), (10, 0), (10, 10), (0, 10), (0, 0)]
    area, perim = ring_area_perimeter(square)
    assert abs(area) == 100
    assert perim == 40


def test_ring_area_precise_with_utm_coordinates():
    x, y = 480_000.123, 2_160_000.456  # coordenadas típicas de UTM 14N en la CDMX
    square = [(x, y), (x + 7, y), (x + 7, y + 3), (x, y + 3), (x, y)]
    area, _ = ring_area_perimeter(square)
    assert abs(area) == pytest.approx(21, abs=1e-9)


def test_three_implementations_agree():
    from shapely.geometry import Polygon, box

    from sitio.morphology import per_object, pure_python, to_rings, vectorized

    with_hole = Polygon(
        [(0, 0), (20, 0), (20, 20), (0, 20)], holes=[[(5, 5), (10, 5), (10, 10), (5, 10)]]
    )
    from shapely.geometry import MultiPolygon

    multi = MultiPolygon([box(0, 0, 10, 10), box(20, 0, 25, 5)])
    geoms = np.array([box(0, 0, 10, 10), box(0, 0, 100, 2), with_hole, multi])

    a_vec, p_vec, c_vec = vectorized(geoms)
    a_obj, p_obj, c_obj = per_object(geoms)
    pure = pure_python(to_rings(geoms))

    assert np.allclose(a_vec, a_obj) and np.allclose(a_vec, [r[0] for r in pure])
    assert np.allclose(p_vec, p_obj) and np.allclose(p_vec, [r[1] for r in pure])
    assert np.allclose(c_vec, c_obj) and np.allclose(c_vec, [r[2] for r in pure])
    assert a_vec[2] == 400 - 25
    assert a_vec[3] == 100 + 25


def test_compactness_square_vs_strip():
    from shapely.geometry import box

    from sitio.morphology import vectorized

    _, _, c = vectorized(np.array([box(0, 0, 10, 10), box(0, 0, 100, 1)]))
    assert c[0] == pytest.approx(math.pi / 4)
    assert c[1] < 0.05
