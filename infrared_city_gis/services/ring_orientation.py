"""Put polygon rings in the order the building extruders need.

The extruders in :mod:`geojson2dotbim` build each side wall to face the
right-hand side of its ring's direction, which is outward only when the outer
ring runs counter-clockwise and holes clockwise — the GeoJSON (RFC 7946)
order. Shapefiles, and the GeoPackages QGIS writes from them, draw outer rings
CLOCKWISE. Extruded as they came, every wall faced inward, the server read the
meshes as inside out, and whole blocks came back with no value: UTCI showed
only on the streets (INF-1362).
"""

from typing import List, Sequence


def signed_area(ring: Sequence[Sequence[float]]) -> float:
    """Shoelace area of a ring in an x-east / y-north frame.

    Positive when the ring runs counter-clockwise. A closing duplicate vertex
    adds nothing, so open and closed rings give the same value.
    """
    area = 0.0
    n = len(ring)
    for i in range(n):
        x1, y1 = ring[i][0], ring[i][1]
        x2, y2 = ring[(i + 1) % n][0], ring[(i + 1) % n][1]
        area += x1 * y2 - x2 * y1
    return area / 2.0


def orient_rings(rings: Sequence[Sequence[Sequence[float]]]) -> List[list]:
    """``[outer, hole, ...]`` with the outer ring counter-clockwise and every
    hole clockwise.

    A ring already in that order is returned unchanged, so GeoJSON footprints
    give exactly the mesh they gave before; a zero-area ring is left alone.
    Only the direction changes, never the vertices.
    """
    out = []
    for i, ring in enumerate(rings):
        ring = list(ring)
        area = signed_area(ring)
        want_ccw = i == 0
        if area != 0.0 and (area > 0.0) != want_ccw:
            ring.reverse()
        out.append(ring)
    return out
