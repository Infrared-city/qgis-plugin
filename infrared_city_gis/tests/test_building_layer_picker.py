"""The run's buildings come from a layer the user can see and change.

A run used to find its buildings layer by name, unseen: the active layer if it
held "building", otherwise the first layer in the project that did. With a block
layer among several "building" layers, every cell inside the blocks came back
without a value and the UTCI map showed only the streets. Then the dropdown that
replaced it offered every polygon layer, and a tile pick could fail on the wrong
active layer although the right one was in the project.

These tests pin the rules: only polygon layers with "building" in the name AND
features in the run area are offered, each with its count; with none, the note
says what every layer lacks; and a layer covering far more ground than
buildings do gets a warning.
"""

import pytest

pytestmark = pytest.mark.qgis

LON, LAT = 16.373, 48.215
D = 0.001  # ~111 m north-south, ~74 m east-west at this latitude


def _square(x0, y0, x1, y1):
    return [[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]


def _layer(name, rings):
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", name, "memory")
    feats = []
    for ring in rings:
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromPolygonXY([[QgsPointXY(x, y) for x, y in ring]]))
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    return layer


@pytest.fixture
def project(qgis_app):
    from qgis.core import QgsProject

    proj = QgsProject.instance()
    proj.clear()
    yield proj
    proj.clear()


def _run_area():
    return {"type": "Polygon",
            "coordinates": [_square(LON, LAT, LON + D, LAT + D)]}


INSIDE = _square(LON + D / 4, LAT + D / 4, LON + D / 2, LAT + D / 2)
FAR = _square(LON + 20 * D, LAT, LON + 21 * D, LAT + D)  # ~1.5 km east


def test_a_candidate_needs_the_name_the_polygons_and_features_in_the_area(project):
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

    from infrared_city_gis.services.building_layer_picker import building_candidates

    here = _layer("Infrared City Buildings", [INSIDE, INSIDE])
    elsewhere = _layer("Infrared City Buildings 2", [FAR])
    unnamed = _layer("footprints", [INSIDE])
    points = QgsVectorLayer("Point?crs=EPSG:4326", "building_entrances", "memory")
    f = QgsFeature()
    f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(LON + D / 3, LAT + D / 3)))
    points.dataProvider().addFeatures([f])
    project.addMapLayers([elsewhere, unnamed, points, here])

    candidates, rejected = building_candidates(_run_area())
    assert candidates == [(here, 2)]
    assert "'Infrared City Buildings 2': no features in this area" in rejected
    assert "'building_entrances': not a polygon layer" in rejected
    # A layer without the name is only pointed at when nothing qualifies.
    assert not any("footprints" in r for r in rejected)


def test_with_no_candidate_the_note_says_what_each_layer_lacks(project):
    from infrared_city_gis.services.building_layer_picker import (
        building_candidates,
        no_candidate_note,
    )

    project.addMapLayers([_layer("Infrared City Buildings", [FAR]),
                          _layer("footprints", [INSIDE])])

    candidates, rejected = building_candidates(_run_area())
    note = no_candidate_note(rejected)
    assert candidates == []
    assert note.startswith("No buildings layer for this area.")
    assert "'Infrared City Buildings': no features in this area" in note
    assert "'footprints': 1 feature here, but no \"building\" in its name" in note


def test_an_empty_project_gets_the_note_too(project):
    from infrared_city_gis.services.building_layer_picker import (
        building_candidates,
        no_candidate_note,
    )

    candidates, rejected = building_candidates(_run_area())
    assert candidates == []
    assert "no polygon layer" in no_candidate_note(rejected)


def test_the_default_is_the_preferred_candidate_else_the_fullest(project):
    from infrared_city_gis.services.building_layer_picker import (
        building_candidates,
        default_building_layer,
    )

    few = _layer("buildings_lidar_2m", [INSIDE])
    many = _layer("buildings_osm", [INSIDE, INSIDE, INSIDE])
    elsewhere = _layer("buildings_far", [FAR])
    project.addMapLayers([few, many, elsewhere])

    candidates, _ = building_candidates(_run_area())
    assert default_building_layer(candidates, few) is few
    assert default_building_layer(candidates, None) is many
    # A preferred layer that is not a candidate (no features here) is passed over.
    assert default_building_layer(candidates, elsewhere) is many


def test_the_dropdown_shows_each_count_so_same_names_differ(project):
    from qgis.PyQt.QtWidgets import QComboBox

    from infrared_city_gis.services.building_layer_picker import (
        populate_building_layer_dropdown,
        selected_building_layer,
    )

    one = _layer("Infrared City Buildings", [INSIDE])
    three = _layer("Infrared City Buildings", [INSIDE, INSIDE, INSIDE])
    project.addMapLayers([one, three])

    combo = QComboBox()
    chosen, _ = populate_building_layer_dropdown(combo, _run_area())
    labels = sorted(combo.itemText(i) for i in range(combo.count()))
    assert labels == ["Infrared City Buildings — 1 in area",
                      "Infrared City Buildings — 3 in area"]
    assert chosen is three and selected_building_layer(combo) is three


def test_with_no_candidate_the_dropdown_is_empty(project):
    from qgis.PyQt.QtWidgets import QComboBox

    from infrared_city_gis.services.building_layer_picker import (
        populate_building_layer_dropdown,
        selected_building_layer,
    )

    project.addMapLayer(_layer("Infrared City Buildings", [FAR]))
    combo = QComboBox()
    chosen, rejected = populate_building_layer_dropdown(combo, _run_area())
    assert chosen is None and combo.count() == 0
    assert selected_building_layer(combo) is None
    assert rejected


def test_coverage_of_footprints(project):
    from infrared_city_gis.services.building_layer_picker import footprint_coverage

    # One footprint over the south-west quarter of the run area, one outside.
    quarter = _square(LON, LAT, LON + D / 2, LAT + D / 2)
    outside = _square(LON + 2 * D, LAT, LON + 3 * D, LAT + D)
    layer = _layer("buildings_site", [quarter, outside])
    project.addMapLayer(layer)

    count, share = footprint_coverage(layer, _run_area())
    assert count == 1
    assert share == pytest.approx(0.25, abs=0.01)


def test_a_block_layer_gets_a_warning(project):
    from infrared_city_gis.services.building_layer_picker import describe_coverage

    blocks = _layer("buildings_blocks", [_square(LON, LAT, LON + D, LAT + 0.9 * D)])
    houses = _layer("buildings_site", [_square(LON, LAT, LON + D / 4, LAT + D / 4)])
    project.addMapLayers([blocks, houses])

    assert "blocks or parcels" in describe_coverage(blocks, _run_area())
    assert "blocks or parcels" not in describe_coverage(houses, _run_area())


def test_a_ground_layer_is_never_a_candidate(project):
    """A ground-* layer is a surface: "ground-building" must not be extruded as buildings."""
    from infrared_city_gis.services.building_layer_picker import building_candidates

    project.addMapLayer(_layer("ground-building", [INSIDE, INSIDE, INSIDE]))
    project.addMapLayer(_layer(" ground-building", [INSIDE, INSIDE, INSIDE]))
    real = _layer("Infrared City Buildings", [INSIDE])
    project.addMapLayer(real)

    candidates, rejected = building_candidates(_run_area())
    assert [layer.id() for layer, _ in candidates] == [real.id()]
    assert not any("ground-building" in r for r in rejected)

    # With no real buildings layer, the note must not tell the user to rename it.
    project.removeMapLayer(real.id())
    candidates, rejected = building_candidates(_run_area())
    assert candidates == []
    assert not any("ground-building" in r for r in rejected)


def test_same_name_and_count_still_differ_in_the_dropdown(project):
    """Two versions of one layer, same name and same count, with different
    heights: the entries must not look alike, since the pick changes a paid
    result (review of #81)."""
    from qgis.PyQt.QtWidgets import QComboBox

    from infrared_city_gis.services.building_layer_picker import (
        populate_building_layer_dropdown,
    )

    a = _layer("Infrared City Buildings", [INSIDE])
    b = _layer("Infrared City Buildings", [INSIDE])
    project.addMapLayers([a, b])

    combo = QComboBox()
    populate_building_layer_dropdown(combo, _run_area())
    labels = [combo.itemText(i) for i in range(combo.count())]
    assert len(set(labels)) == 2, labels
    assert all(label.startswith("Infrared City Buildings — 1 in area · temporary layer")
               for label in labels)


class _Stub:
    def __init__(self, source, provider="ogr"):
        self._source, self._provider = source, provider

    def name(self):
        return "buildings"

    def providerType(self):
        return self._provider

    def source(self):
        return self._source


def test_same_labels_are_told_apart_by_file_name(qgis_app, tmp_path):
    from infrared_city_gis.services.building_layer_picker import candidate_labels

    for name in ("lidar.gpkg", "osm.gpkg"):
        (tmp_path / name).write_bytes(b"")
    labels = candidate_labels([(_Stub(f"{tmp_path / 'lidar.gpkg'}|layername=b"), 5),
                               (_Stub(f"{tmp_path / 'osm.gpkg'}|layername=b"), 5),
                               (_Stub(str(tmp_path / "x.gpkg")), 7)])
    assert labels == ["buildings — 5 in area · lidar.gpkg",
                      "buildings — 5 in area · osm.gpkg",
                      "buildings — 7 in area"]


def test_every_one_of_several_identical_labels_is_numbered(qgis_app):
    from infrared_city_gis.services.building_layer_picker import candidate_labels

    labels = candidate_labels([(_Stub("Polygon", "memory"), 2)] * 3)
    assert labels == [f"buildings — 2 in area · temporary layer ({n})" for n in (1, 2, 3)]


def test_a_connection_string_never_reaches_the_label(qgis_app):
    """A database or web source can hold a password or token (review of #82)."""
    from infrared_city_gis.services.building_layer_picker import candidate_labels

    pg = "dbname='city' host=db.example port=5432 user='u' password='s3cret' table=\"public\".\"b\" (geom)"
    wfs = "url='https://example.org/wfs?token=abc123' typename='b'"
    labels = candidate_labels([(_Stub(pg, "postgres"), 4), (_Stub(pg, "postgres"), 4),
                               (_Stub(wfs, "WFS"), 4)])
    assert not any("s3cret" in label or "abc123" in label for label in labels), labels
    assert labels[:2] == ["buildings — 4 in area · postgres (1)", "buildings — 4 in area · postgres (2)"]


def test_layers_without_the_name_are_not_counted_when_one_qualifies(project, monkeypatch):
    """A slow remote polygon layer that can never be the buildings must not be
    queried on the UI thread while a named layer qualifies (review of #81)."""
    from infrared_city_gis.services import building_layer_picker as picker

    project.addMapLayers([_layer("Infrared City Buildings", [INSIDE]), _layer("parcels", [INSIDE])])
    counted = []
    real = picker.features_in_area
    monkeypatch.setattr(picker, "features_in_area",
                        lambda layer, polygon: counted.append(layer.name()) or real(layer, polygon))

    candidates, _ = picker.building_candidates(_run_area())
    assert [layer.name() for layer, _ in candidates] == ["Infrared City Buildings"]
    assert counted == ["Infrared City Buildings"]

    project.removeMapLayers([layer.id() for layer, _ in candidates])
    counted.clear()
    _, rejected = picker.building_candidates(_run_area())
    assert counted == ["parcels"], "with no candidate, the others are counted to explain why"
    assert any("'parcels': 1 feature here" in r for r in rejected)


def test_overlapping_footprints_cover_the_area_once(project):
    from infrared_city_gis.services.building_layer_picker import footprint_coverage

    quarter = _square(LON, LAT, LON + D / 2, LAT + D / 2)
    layer = _layer("buildings_site", [quarter, quarter])
    project.addMapLayer(layer)

    count, share = footprint_coverage(layer, _run_area())
    assert count == 2
    assert share == pytest.approx(0.25, abs=0.01), "two coincident footprints are not 50%"


def test_a_remote_layer_is_not_read_to_explain_why_nothing_qualifies(project, monkeypatch):
    """With no candidate, the note explains the other layers, but must not wait
    on a server to do it (review of #81)."""
    from infrared_city_gis.services import building_layer_picker as picker

    local = _layer("parcels", [INSIDE])
    project.addMapLayer(local)
    monkeypatch.setattr(picker, "_is_remote", lambda layer: layer.name() == "parcels_wfs")
    remote = _layer("parcels_wfs", [INSIDE])
    project.addMapLayer(remote)
    counted = []
    real = picker.features_in_area
    monkeypatch.setattr(picker, "features_in_area",
                        lambda layer, polygon: counted.append(layer.name()) or real(layer, polygon))

    candidates, rejected = picker.building_candidates(_run_area())
    assert candidates == [] and counted == ["parcels"]
    assert any("'parcels_wfs'" in r and "remote, not counted" in r for r in rejected)


@pytest.mark.parametrize("provider,source,remote", [
    ("memory", "Polygon?crs=EPSG:4326", False),
    ("ogr", "C:/data/b.gpkg|layername=b", False),
    ("ogr", "https://example.org/b.geojson", True),
    ("postgres", "dbname='x' table=\"b\"", True),
    ("WFS", "url='https://example.org/wfs'", True),
    ("virtual", "?query=SELECT * FROM parcels", True),
    ("ogr", "/vsizip//vsicurl/https://example.org/data.zip/b.shp", True),
    ("ogr", "/vsizip/C:/data/b.zip/b.shp", False),
    ("ogr", "/vsis3/bucket/b.gpkg", True),
    ("delimitedtext", "file:///C:/data/b.csv?type=csv", False),
])
def test_which_layers_count_as_remote(qgis_app, provider, source, remote):
    from infrared_city_gis.services.building_layer_picker import _is_remote

    class _L:
        def providerType(self):
            return provider

        def source(self):
            return source

    assert _is_remote(_L()) is remote
