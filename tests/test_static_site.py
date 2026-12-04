from sitio.static_site import split_hexes


def _fc():
    def feature(h3, value):
        return {
            "type": "Feature",
            "id": h3,
            "geometry": {"type": "Polygon", "coordinates": [[[0, 0], [1, 0], [0, 1], [0, 0]]]},
            "properties": {"h3_index": h3, "share_inside": 1.0, "pobtot": value},
        }

    return {"type": "FeatureCollection", "features": [feature("a", 10), feature("b", None)]}


def test_split_keeps_geometry_once_and_values_per_cell():
    grid, values = split_hexes(_fc())
    assert [f["id"] for f in grid] == ["a", "b"]
    assert grid[0]["properties"] == {"h3_index": "a", "share_inside": 1.0}
    assert "geometry" in grid[0]
    assert values == {"a": {"pobtot": 10}, "b": {"pobtot": None}}
