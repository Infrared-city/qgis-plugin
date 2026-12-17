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
    assert 'fill "height" with the height in metres' in note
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
    assert "no height or levels field" in note
    assert "building_height" in note and "building:levels" in note


def test_several_height_fields_are_all_named(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["building_levels:string", "height:string"], [{"height": None}])
    note = describe_heights(layer, AREA)
    # Listed in the order the resolver reads them, and only the first is the
    # one to fill: a value there always wins.
    assert '"height" or "building_levels"' in note
    assert 'fill "height" with the height in metres' in note


def test_a_zero_in_the_first_field_is_the_one_to_fix(project):
    """A 0 in "height" hides building_height from the resolver, so the note
    must not send the user to building_height (review P1)."""
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["building_height:double", "height:double"],
                   [{"height": 0.0, "building_height": 12.0}])
    note = describe_heights(layer, AREA)
    assert "1 of 1 buildings" in note
    assert 'fill "height"' in note and 'fill "building_height"' not in note


def test_a_levels_field_asks_for_floors(project):
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["building_levels:string", "building:string"], [{"building": "house"}])
    assert 'fill "building_levels" with the number of floors' in describe_heights(layer, AREA)


def test_a_top_elevation_field_is_not_offered_as_a_height(project):
    """BuildingTo holds an elevation, not a height: "fill it in metres" would
    still give an invalid top minus base (review P1). Such a layer is told to
    add a height field, which the resolver reads once top minus base fails."""
    from infrared_city_gis.services.building_layer_picker import describe_heights

    layer = _layer(["BuildingTo:double", "BuildingBo:double", "building:string"],
                   [{"BuildingTo": 0.0, "BuildingBo": 100.0, "building": "house"}])
    note = describe_heights(layer, AREA)
    assert "BuildingTo" not in note and "BuildingBo" not in note
    assert "no height or levels field" in note and "building_height" in note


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

    fields = ["fid", "building:levels", "Height", "ht_final", "BuildingTo", "BuildingBo"]
    # resolver order (height before levels), the layer's spelling, no elevations
    assert height_field_names(fields) == ["Height", "building:levels"]
