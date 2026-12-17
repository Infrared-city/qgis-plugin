"""The height note counts exactly the buildings a run sends.

The collector sends buildings up to 100 m past the run area as context. A note
that counted only the area missed a building just past the edge, extruded at a
guessed 6 m (review of #81). These tests pin the note's rule to the collector's
own output, so the two cannot drift apart.
"""

import pytest

pytestmark = pytest.mark.qgis

LON, LAT = 16.373, 48.215
D = 0.001  # ~111 m north-south, ~74 m east-west here
M = 1 / 74000  # about one metre east-west, in degrees
AREA = {"type": "Polygon", "coordinates": [[
    [LON, LAT], [LON + D, LAT], [LON + D, LAT + D], [LON, LAT + D], [LON, LAT],
]]}


def _box(x, y, s=8 * M):
    return [(x, y), (x + s, y), (x + s, y + s), (x, y + s), (x, y)]


def _layer(rows, crs="EPSG:4326"):
    """Memory layer of (ring, attrs) rows, with a `height` and `building` field."""
    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsFeature,
        QgsGeometry,
        QgsPointXY,
        QgsProject,
        QgsVectorLayer,
    )

    layer = QgsVectorLayer(f"Polygon?crs={crs}&field=height:double&field=building:string",
                           "buildings", "memory")
    to_layer = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"),
                                      layer.crs(), QgsProject.instance())
    feats = []
    for ring, attrs in rows:
        f = QgsFeature(layer.fields())
        geom = QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in ring]])
        geom.transform(to_layer)
        f.setGeometry(geom)
        for k, v in attrs.items():
            f[k] = v
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    QgsProject.instance().addMapLayer(layer)
    return layer


@pytest.fixture
def project(qgis_app):
    from qgis.core import QgsProject

    QgsProject.instance().clear()
    yield
    QgsProject.instance().clear()


GUESS = {"building": "house"}
KNOWN = {"height": 12.0}


def test_a_guessed_building_just_past_the_edge_is_warned_about(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    inside = (_box(LON + D / 4, LAT + D / 4), KNOWN)
    past_edge = (_box(LON + D + 20 * M, LAT + D / 4), GUESS)  # 20 m east of the area
    note = describe_heights(_layer([inside, past_edge]), AREA)
    assert "1 of 2 buildings in or within 100 m of the run area" in note


def test_a_building_beyond_the_context_is_not_counted(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    inside = (_box(LON + D / 4, LAT + D / 4), KNOWN)
    beyond = (_box(LON + D + 300 * M, LAT + D / 4), GUESS)  # 300 m east
    assert describe_heights(_layer([inside, beyond]), AREA) == ""


@pytest.mark.parametrize("crs", ["EPSG:4326", "EPSG:32633"])
def test_the_note_counts_what_the_collector_sends(project, crs):
    """Same features, by the collector's own output, in a geographic and a
    projected layer CRS."""
    from qgis.core import QgsFeatureRequest

    from infrared_city_gis.services.building_context import context_filter
    from infrared_city_gis.services.qgis_area_buildings import (
        collect_qgis_area_buildings,
    )

    rows = [(_box(LON + dx * M, LAT + D / 2), GUESS)
            for dx in (-150, -105, -95, -40, 10, 60, 80, 170, 185, 300)]
    layer = _layer(rows, crs)
    rect, sent = context_filter(layer, AREA)
    counted = {f.id() for f in layer.getFeatures(QgsFeatureRequest().setFilterRect(rect))
               if sent(f.geometry())}
    collected = set(collect_qgis_area_buildings(AREA, layer=layer).building_ids)
    assert counted == collected
    assert 0 < len(collected) < len(rows), "the rows must straddle the context edge"


def test_a_long_diagonal_footprint_past_a_corner_is_counted(project, monkeypatch):
    """The collector keeps a part whose bbox reaches the context in the run's
    frame, even when the footprint itself passes outside the corner. In a
    rotated layer CRS that footprint's own bbox misses the transformed
    context's, so a provider filter without reach would drop it first.

    EPSG:32630 is about 15 degrees rotated here. The sliver runs along the
    layer's own x axis, 2 m above the topmost corner of the context, so in the
    layer CRS it lies wholly above that corner while in the run frame its bbox
    overlaps the context.
    """
    import math

    from qgis.core import (
        QgsCoordinateReferenceSystem,
        QgsCoordinateTransform,
        QgsFeatureRequest,
        QgsPointXY,
        QgsProject,
    )

    from infrared_city_gis.services import building_context
    from infrared_city_gis.services._buildings_compare_helpers import make_xy_converters
    from infrared_city_gis.services.qgis_area_buildings import (
        _polygon_meter_bbox,
        collect_qgis_area_buildings,
    )

    crs = "EPSG:32630"
    to_meters, to_lonlat = make_xy_converters(AREA)
    to_layer = QgsCoordinateTransform(QgsCoordinateReferenceSystem("EPSG:4326"),
                                      QgsCoordinateReferenceSystem(crs), QgsProject.instance())

    def layer_xy(x, y):
        p = to_layer.transform(QgsPointXY(*to_lonlat(x, y)))
        return p.x(), p.y()

    x0, y0, x1, y1 = _polygon_meter_bbox(AREA, 100.0)
    top = max([(x0, y0), (x0, y1), (x1, y0), (x1, y1)], key=lambda c: layer_xy(*c)[1])
    (ax, ay), (bx, by) = layer_xy(*top), layer_xy(top[0] + 100, top[1])
    theta = math.atan2(by - ay, bx - ax)
    assert abs(math.degrees(theta)) > 10, "the test needs a clearly rotated CRS"

    u = (math.cos(theta), -math.sin(theta))  # along the layer's x axis
    n = (math.sin(theta), math.cos(theta))   # along the layer's y axis

    def at(t, k):
        x, y = top[0] + k * n[0] + t * u[0], top[1] + k * n[1] + t * u[1]
        return to_lonlat(x, y)

    sliver = [at(-60, 2), at(60, 2), at(60, 3), at(-60, 3), at(-60, 2)]
    layer = _layer([(sliver, GUESS)], crs)

    def counted():
        rect, sent = building_context.context_filter(layer, AREA)
        return {f.id() for f in layer.getFeatures(QgsFeatureRequest().setFilterRect(rect))
                if sent(f.geometry())}

    collected = set(collect_qgis_area_buildings(AREA, layer=layer).building_ids)
    assert collected, "the collector keeps the sliver: its bbox reaches the context"
    assert counted() == collected

    monkeypatch.setattr(building_context, "FILTER_REACH_M", 0.0)
    assert counted() == set(), "without reach the provider filter drops it: the case is real"


def test_a_building_lower_than_half_a_metre_is_not_among_the_buildings(project):
    """The collector leaves out a footprint under 0.5 m: the note must not
    count it as a building of the run, and says it is left out."""
    from infrared_city_gis.services.building_layer_picker import describe_heights

    rows = [(_box(LON + D / 4, LAT + D / 4), {"height": 12.0}),
            (_box(LON + D / 2, LAT + D / 4), {"height": 0.3})]
    note = describe_heights(_layer(rows), AREA)
    assert note == "Heights: 1 feature is lower than 0.5 m and left out of the run."
