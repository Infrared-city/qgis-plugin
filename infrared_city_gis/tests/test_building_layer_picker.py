"""The run's buildings come from a layer the user can see and change.

A run used to find its buildings layer by name, unseen: the active layer if it
held "building", otherwise the first layer in the project that did. With a block
layer among several "building" layers, every cell inside the blocks came back
without a value and the UTCI map showed only the streets. These tests pin the
replacement: which layer is preselected, and the coverage note that flags a
layer covering far more ground than buildings do.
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


def test_preferred_layer_wins_over_the_name(project):
    from infrared_city_gis.services.building_layer_picker import (
        default_building_layer,
        polygon_layers,
    )

    blocks = _layer("buildings_blocks", [])
    site = _layer("site_footprints", [])
    project.addMapLayers([blocks, site])

    layers = polygon_layers()
    assert default_building_layer(layers, site) is site
    # Without a preference the name hint still applies, as before.
    assert default_building_layer(layers, None) is blocks


def test_only_polygon_layers_are_offered(project):
    from qgis.core import QgsVectorLayer

    from infrared_city_gis.services.building_layer_picker import polygon_layers

    trees = QgsVectorLayer("Point?crs=EPSG:4326", "buildings_trees", "memory")
    site = _layer("buildings_site", [])
    project.addMapLayers([trees, site])

    assert polygon_layers() == [site]


def test_a_preferred_non_polygon_layer_is_ignored(project):
    from qgis.core import QgsVectorLayer

    from infrared_city_gis.services.building_layer_picker import (
        default_building_layer,
        polygon_layers,
    )

    trees = QgsVectorLayer("Point?crs=EPSG:4326", "tree_tops", "memory")
    site = _layer("buildings_site", [])
    project.addMapLayers([trees, site])

    assert default_building_layer(polygon_layers(), trees) is site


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
    assert "No polygon layer" in describe_coverage(None, _run_area())


def test_the_pick_remembers_its_layer():
    from infrared_city_gis.services import single_tile_selection as sts

    sts.clear()
    try:
        sts.set_selection(polygon=_run_area(), center_lon=LON, center_lat=LAT,
                          bbox=(LON, LAT, LON + D, LAT + D), layer_id="abc")
        assert sts.peek().layer_id == "abc"
    finally:
        sts.clear()
