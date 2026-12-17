"""The Run dialog warns before a run when any building height is a guess.

A user's 666 buildings were all given heights guessed from their OSM building
type (3 to 12 m), because their `height` field was empty text and the real
LiDAR heights sat in a field the plugin does not read. Nothing told her: the
run path only logged it (INF-1365).

The rule pinned here, decided 2026-12-17: one estimated height is enough for a
warning, since only data-read heights make the result exact; and the note tells
apart a layer with no height field from one whose field is empty or not a
number, naming that field.
"""

import pytest

pytestmark = pytest.mark.qgis

LON, LAT = 16.373, 48.215
D = 0.001
AREA = {"type": "Polygon", "coordinates": [[
    [LON, LAT], [LON + D, LAT], [LON + D, LAT + D], [LON, LAT + D], [LON, LAT],
]]}


def _box(i):
    x, y = LON + D * (0.1 + 0.2 * i), LAT + D / 4
    s = D / 10
    return [(x, y), (x + s, y), (x + s, y + s), (x, y + s), (x, y)]


def _layer(fields, rows):
    """A memory polygon layer: *fields* is the URI field spec, *rows* one dict
    of attributes per building."""
    from qgis.core import (
        QgsFeature,
        QgsGeometry,
        QgsPointXY,
        QgsProject,
        QgsVectorLayer,
    )

    uri = "Polygon?crs=EPSG:4326" + "".join(f"&field={f}" for f in fields)
    layer = QgsVectorLayer(uri, "buildings", "memory")
    feats = []
    for i, attrs in enumerate(rows):
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in _box(i)]]))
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


def test_no_note_when_every_height_is_read_from_data(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["height:double"], [{"height": 12.0}, {"height": 7.5}])
    assert describe_heights(layer, AREA) == ""


def test_levels_count_as_data(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    # building_levels is how the resolver spells OSM's building:levels
    layer = _layer(["building_levels:integer"], [{"building_levels": 4}])
    assert describe_heights(layer, AREA) == ""


def test_one_guessed_height_is_enough_for_a_warning(project):
    """The North Tonawanda case: a text `height` field, empty on a building."""
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["height:string", "building:string"],
                   [{"height": "12"}, {"height": "12"}, {"height": "", "building": "house"}])
    note = describe_heights(layer, AREA)
    assert "1 of 3 buildings" in note
    assert '"height"' in note and "not a number" in note
    assert "fill it" in note
    assert "building_height" not in note, "a new field would not help: fill the one that is there"


def test_a_zero_height_counts_as_missing(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["height:double"], [{"height": 0.0}, {"height": 8.0}])
    note = describe_heights(layer, AREA)
    assert "1 of 2 buildings" in note and "zero" in note


def test_a_value_that_is_not_a_number_counts_as_missing(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["height:string"], [{"height": "35 ft"}])
    assert "1 of 1 buildings" in describe_heights(layer, AREA)


def test_a_layer_without_a_height_field_says_what_to_add(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["building:string"], [{"building": "house"}, {"building": "yes"}])
    note = describe_heights(layer, AREA)
    assert "2 of 2 buildings" in note
    assert "no height field" in note
    assert "building_height" in note and "building:levels" in note


def test_several_height_fields_are_all_named(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["height:string", "building_levels:string"], [{"height": None}])
    note = describe_heights(layer, AREA)
    assert '"height" or "building_levels"' in note and "fill one of them" in note


def test_buildings_outside_the_run_area_are_not_counted(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    # An estimated building: if the area filter broke, it would be counted.
    layer = _layer(["building:string"], [{"building": "house"}])
    assert describe_heights(layer, AREA) != "", "inside the area it is counted"
    far = {"type": "Polygon", "coordinates": [[
        [LON + 1, LAT], [LON + 1 + D, LAT], [LON + 1 + D, LAT + D], [LON + 1, LAT + D], [LON + 1, LAT],
    ]]}
    assert describe_heights(layer, far) == ""


def test_height_field_names_keep_the_layers_spelling(qgis_app):
    from infrared_city_gis.services.feature_height import height_field_names

    assert height_field_names(["fid", "Height", "building:levels", "ht_final", "BuildingBo"]) == [
        "Height", "building:levels",
    ]
