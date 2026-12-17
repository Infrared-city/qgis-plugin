"""A footprint drawn clockwise gives the same building mesh as its twin drawn
counter-clockwise.

A user's UTCI tile came back with values only on the streets although her
buildings layer held ordinary footprints. The layer came from a shapefile, whose
outer rings run CLOCKWISE. The extruders build each side wall facing the
right-hand side of its ring, so all her walls faced inward, the server read the
meshes as inside out, and whole blocks came back with no value (INF-1362).
GeoJSON footprints — outer ring counter-clockwise, as every platform download
is — had always worked, which is why nothing had caught it.

The rule these tests pin: whatever the rings' direction, the mesh is the one
the counter-clockwise (GeoJSON) order gives, which is what runs in prod for
every platform user. They do not judge the caps: earcut's caps face down on
that path, prod gives correct results with them, and changing them is a
separate, measured change.
"""

import pytest

pytestmark = pytest.mark.qgis

H = 9.0
CCW = [(0.0, 0.0), (20.0, 0.0), (20.0, 10.0), (0.0, 10.0)]
CW = list(reversed(CCW))
HOLE_CCW = [(5.0, 3.0), (15.0, 3.0), (15.0, 7.0), (5.0, 7.0)]
HOLE_CW = list(reversed(HOLE_CCW))
# An L shape, so earcut has a concave footprint to cut.
L_CCW = [(0.0, 0.0), (20.0, 0.0), (20.0, 5.0), (10.0, 5.0), (10.0, 10.0), (0.0, 10.0)]
L_CW = list(reversed(L_CCW))


def _triangles(coords, indices):
    """The mesh as a set of triangles, each a rotation-normalised tuple of
    vertex positions, so two meshes compare by geometry AND facing, not by
    vertex numbering."""
    p = [tuple(round(v, 6) for v in coords[i:i + 3]) for i in range(0, len(coords), 3)]
    out = []
    for t in range(0, len(indices), 3):
        tri = (p[indices[t]], p[indices[t + 1]], p[indices[t + 2]])
        k = tri.index(min(tri))
        out.append(tri[k:] + tri[:k])  # same cyclic order = same facing
    return sorted(out)


def _shape(coords, indices):
    """What a mesh presents to the server, independent of which diagonal earcut
    cut a cap along: its wall triangles (with facing), and per cap level the
    signed area seen from above (sign = which way the cap faces)."""
    walls, caps = [], {}
    for tri in _triangles(coords, indices):
        if tri[0][2] == tri[1][2] == tri[2][2]:
            (ax, ay, z), (bx, by, _), (cx, cy, _) = tri
            caps[z] = caps.get(z, 0.0) + ((bx - ax) * (cy - ay) - (cx - ax) * (by - ay)) / 2
        else:
            walls.append(tri)
    return walls, {z: round(a, 3) for z, a in caps.items()}


def _walls_face_outward(coords, indices, centre):
    """Every vertical face of a convex footprint points away from its centre."""
    p = [coords[i:i + 3] for i in range(0, len(coords), 3)]
    walls = 0
    for t in range(0, len(indices), 3):
        a, b, c = p[indices[t]], p[indices[t + 1]], p[indices[t + 2]]
        if a[2] == b[2] == c[2]:
            continue  # a cap
        u = [b[i] - a[i] for i in range(3)]
        v = [c[i] - a[i] for i in range(3)]
        nx, ny = u[1] * v[2] - u[2] * v[1], u[2] * v[0] - u[0] * v[2]
        mx = (a[0] + b[0] + c[0]) / 3 - centre[0]
        my = (a[1] + b[1] + c[1]) / 3 - centre[1]
        if nx * mx + ny * my <= 0:
            return False
        walls += 1
    return walls > 0


def test_rings_are_put_in_geojson_order(qgis_app):
    from infrared_city_gis.services.ring_orientation import orient_rings, signed_area

    assert signed_area(CCW) == pytest.approx(200.0)
    assert signed_area(CW) == pytest.approx(-200.0)
    assert signed_area(CCW + [CCW[0]]) == pytest.approx(200.0), "a closing vertex adds nothing"

    outer, hole = orient_rings([CW, HOLE_CCW])
    assert signed_area(outer) > 0 and signed_area(hole) < 0


def test_a_ring_already_in_order_is_not_touched(qgis_app):
    """GeoJSON footprints must give exactly the mesh they gave before the fix."""
    from infrared_city_gis.services.ring_orientation import orient_rings

    assert orient_rings([CCW, HOLE_CW]) == [CCW, HOLE_CW]
    flat = [(0.0, 0.0), (1.0, 1.0), (2.0, 2.0)]
    assert orient_rings([flat]) == [flat], "a zero-area ring is left alone"


@pytest.mark.parametrize("outer", [CCW, CW], ids=["ccw", "cw"])
def test_walls_face_outward_whichever_way_the_ring_runs(qgis_app, outer):
    from infrared_city_gis.services.geojson2dotbim import HAS_EARCUT, triangulate_volume

    if not HAS_EARCUT:
        pytest.skip("mapbox_earcut is not installed")
    coords, indices = triangulate_volume([outer], H)
    assert _walls_face_outward(coords, indices, (10.0, 5.0))


@pytest.mark.parametrize(
    "rings, twin",
    [
        ([CW], [CCW]),
        ([L_CW], [L_CCW]),
        ([CW, HOLE_CCW], [CCW, HOLE_CW]),  # shapefile order -> GeoJSON order
        ([CW, HOLE_CW], [CCW, HOLE_CW]),
        ([CCW, HOLE_CCW], [CCW, HOLE_CW]),
    ],
    ids=["box", "concave", "courtyard-shapefile", "courtyard-both-cw", "courtyard-both-ccw"],
)
def test_the_earcut_mesh_does_not_depend_on_ring_direction(qgis_app, rings, twin):
    from infrared_city_gis.services.geojson2dotbim import HAS_EARCUT, triangulate_volume

    if not HAS_EARCUT:
        pytest.skip("mapbox_earcut is not installed")
    assert _triangles(*triangulate_volume(rings, H)) == _triangles(*triangulate_volume(twin, H))


def test_the_fan_fallback_does_not_depend_on_ring_direction(qgis_app):
    from infrared_city_gis.services.geojson2dotbim import create_building_extrusion

    cw = create_building_extrusion([list(p) for p in CW], H)
    ccw = create_building_extrusion([list(p) for p in CCW], H)
    assert _triangles(*cw) == _triangles(*ccw)
    assert _walls_face_outward(*cw, (10.0, 5.0))


def _layer_mesh(ring):
    from qgis.core import (
        QgsFeature,
        QgsGeometry,
        QgsPointXY,
        QgsProject,
        QgsVectorLayer,
    )

    from infrared_city_gis.services.qgis_area_buildings import (
        collect_qgis_area_buildings,
    )

    layer = QgsVectorLayer("Polygon?crs=EPSG:4326&field=height:double", "buildings", "memory")
    feat = QgsFeature(layer.fields())
    feat.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in ring]]))
    feat["height"] = H
    layer.dataProvider().addFeatures([feat])
    QgsProject.instance().addMapLayer(layer)
    try:
        lon, lat, d = ring[0][0], ring[0][1], 0.0002
        area = {"type": "Polygon", "coordinates": [[
            [lon - d, lat - d], [lon + 2 * d, lat - d], [lon + 2 * d, lat + 2 * d],
            [lon - d, lat + 2 * d], [lon - d, lat - d],
        ]]}
        (mesh,) = collect_qgis_area_buildings(area, layer=layer).buildings.values()
        return mesh
    finally:
        QgsProject.instance().removeMapLayer(layer.id())


def test_a_shapefile_order_layer_gives_the_geojson_mesh(qgis_app):
    """End to end through the collector the run uses, from a QGIS layer."""
    lon, lat, d = 16.373, 48.215, 0.0002
    ccw = [(lon, lat), (lon + d, lat), (lon + d, lat + d), (lon, lat + d), (lon, lat)]
    cw = list(reversed(ccw))

    a, b = _layer_mesh(ccw), _layer_mesh(cw)
    # The reversed QGIS ring starts at another vertex, so earcut may cut the
    # caps along the other diagonal: compare what the server sees instead.
    assert _shape(a.coordinates, a.indices) == _shape(b.coordinates, b.indices)
