"""A tile pick is drawn as its own layer, and that layer and the armed mode go together.

The pick used to show itself as the buildings it selected on the active layer,
so with the wrong layer active every pick failed with "no buildings". Now the
box is a layer of its own, whatever is active: arming draws it, disarming
removes it, and deleting it by hand disarms. Also here: repeated building
fetches get numbered names, so two of them are told apart.
"""

import pytest

pytestmark = pytest.mark.qgis

LON, LAT, D = 16.373, 48.215, 0.003
BOX = {"type": "Polygon", "coordinates": [[[LON, LAT], [LON + D, LAT], [LON + D, LAT + D],
                                           [LON, LAT + D], [LON, LAT]]]}


@pytest.fixture
def box(qgis_app):
    from qgis.core import QgsProject

    from infrared_city_gis.services import single_tile_selection as sts
    from infrared_city_gis.services import tile_box_layer

    QgsProject.instance().clear()
    sts.clear()
    sts.subscribe(tile_box_layer.sync)
    yield sts, tile_box_layer
    sts.clear()
    sts._LISTENERS.clear()
    tile_box_layer.unwatch()
    QgsProject.instance().clear()


def _arm(sts):
    sts.set_selection(polygon=BOX, center_lon=LON + D / 2, center_lat=LAT + D / 2,
                      bbox=(LON, LAT, LON + D, LAT + D))


def test_arming_draws_the_box_on_top_whatever_layer_is_active(box):
    from qgis.core import QgsProject

    sts, tile_box_layer = box
    _arm(sts)

    layer = tile_box_layer.box_layer()
    assert layer is not None and layer.name() == tile_box_layer.LAYER_NAME
    assert layer.featureCount() == 1
    w, s, e, n = (layer.extent().xMinimum(), layer.extent().yMinimum(),
                  layer.extent().xMaximum(), layer.extent().yMaximum())
    assert (w, s, e, n) == pytest.approx((LON, LAT, LON + D, LAT + D))
    top = QgsProject.instance().layerTreeRoot().children()[0]
    assert top.layer() is layer


def test_a_second_pick_replaces_the_box(box):
    from qgis.core import QgsProject

    sts, tile_box_layer = box
    _arm(sts)
    _arm(sts)
    named = QgsProject.instance().mapLayersByName(tile_box_layer.LAYER_NAME)
    assert len(named) == 1 and sts.is_armed()


def test_disarming_removes_the_box(box):
    from qgis.core import QgsProject

    sts, tile_box_layer = box
    _arm(sts)
    sts.clear()
    assert tile_box_layer.box_layer() is None
    assert not QgsProject.instance().mapLayersByName(tile_box_layer.LAYER_NAME)


def test_deleting_the_box_layer_disarms(box):
    from qgis.core import QgsProject

    sts, tile_box_layer = box
    _arm(sts)
    QgsProject.instance().removeMapLayer(tile_box_layer.box_layer().id())
    assert not sts.is_armed()


def test_repeated_fetches_get_numbered_names(qgis_app):
    from qgis.core import QgsProject, QgsVectorLayer

    from infrared_city_gis.visualization.layers import (
        BUILDINGS_LAYER_NAME,
        unique_layer_name,
    )

    project = QgsProject.instance()
    project.clear()
    try:
        assert unique_layer_name(BUILDINGS_LAYER_NAME) == "Infrared City Buildings"
        for _ in range(3):
            name = unique_layer_name(BUILDINGS_LAYER_NAME)
            project.addMapLayer(QgsVectorLayer("Polygon?crs=EPSG:4326", name, "memory"))
        names = sorted(layer.name() for layer in project.mapLayers().values())
        assert names == ["Infrared City Buildings", "Infrared City Buildings 2",
                         "Infrared City Buildings 3"]
    finally:
        project.clear()


def test_the_run_dialog_opens_on_an_armed_tile_with_nothing_selected(box):
    """The pick selects nothing now; the dialog must not ask for a selection.

    The first rc3 refused every tile run with "Nothing is selected": the
    dialog read the active layer's selection before looking at the armed box.
    """
    from infrared_city_gis.infrared_city_run_multiple_simulation_dialog import (
        opening_bbox,
    )

    sts, _ = box
    assert opening_bbox() == (None, None)  # nothing armed, nothing selected
    _arm(sts)
    bbox, armed = opening_bbox()
    assert armed is sts.peek()
    assert bbox == pytest.approx((LON, LAT, LON + D, LAT + D))


def test_unticking_the_box_layer_disarms(box):
    """A hidden box must not keep steering runs from a tile the map no longer shows."""
    from qgis.core import QgsProject
    from qgis.PyQt.QtWidgets import QApplication

    sts, tile_box_layer = box
    _arm(sts)
    node = QgsProject.instance().layerTreeRoot().findLayer(tile_box_layer.box_layer().id())
    node.setItemVisibilityChecked(False)
    QApplication.processEvents()   # the disarm is deferred out of the signal

    assert not sts.is_armed()
    assert tile_box_layer.box_layer() is None


def test_the_box_is_never_a_building_candidate(box):
    """Renamed to hold "building", it would extrude the whole tile as one block."""
    from infrared_city_gis.services.building_layer_picker import building_candidates

    sts, tile_box_layer = box
    _arm(sts)
    tile_box_layer.box_layer().setName("building tile")

    candidates, rejected = building_candidates(BOX)
    assert candidates == []
    assert not any("building tile" in r for r in rejected)


class _SavedKeyDialog:
    """Stands in for the API-key dialog: accepting it saves ``new_key``."""

    new_key = ""

    def __init__(self, *args, **kwargs):
        pass

    def show(self):
        pass

    def exec(self):
        _SavedKeyDialog.saved = _SavedKeyDialog.new_key
        return 1


@pytest.mark.parametrize("new_key, stays_armed", [("key-B", False), ("key-A", True)])
def test_a_different_api_key_releases_the_tile(box, monkeypatch, new_key, stays_armed):
    """A key change is an account change: an armed tile must not carry into it."""
    from unittest.mock import MagicMock

    from infrared_city_gis import infrared_city_gis as plugin

    sts, _ = box
    _arm(sts)
    _SavedKeyDialog.saved, _SavedKeyDialog.new_key = "key-A", new_key
    monkeypatch.setattr(plugin, "InfraredCitySaveAuthDialog", _SavedKeyDialog)
    monkeypatch.setattr(plugin, "get_api_key", lambda: _SavedKeyDialog.saved)
    fake = MagicMock()

    plugin.InfraredCityGIS.save_api_key(fake)

    assert sts.is_armed() is stays_armed


@pytest.mark.parametrize("untick", ["box", "group"])
def test_a_box_moved_into_a_group_still_disarms_when_hidden(box, untick):
    """Moving the box makes QGIS replace its node; hiding it must still disarm."""
    from qgis.core import QgsProject
    from qgis.PyQt.QtWidgets import QApplication

    sts, tile_box_layer = box
    _arm(sts)
    root = QgsProject.instance().layerTreeRoot()
    node = root.findLayer(tile_box_layer.box_layer().id())
    group = root.addGroup("my group")
    group.addChildNode(node.clone())
    root.removeChildNode(node)
    moved = root.findLayer(tile_box_layer.box_layer().id())
    assert moved is not None and moved.parent() is group

    (moved if untick == "box" else group).setItemVisibilityChecked(False)
    QApplication.processEvents()

    assert not sts.is_armed()


def test_a_tile_picked_under_another_key_is_released(box, monkeypatch):
    """However the key changed, a dialog that runs or bills must not see the old tile."""
    from infrared_city_gis.services import secret_manager

    sts, _ = box
    monkeypatch.setattr(secret_manager, "get_api_key", lambda: "key-A")
    _arm(sts)
    assert sts.current() is not None

    monkeypatch.setattr(secret_manager, "get_api_key", lambda: "key-B")
    assert sts.current() is None
    assert not sts.is_armed()


def test_the_key_never_shows_in_the_selection_repr(box, monkeypatch):
    """The tile keeps the key it was picked under; a log line must never print it."""
    from infrared_city_gis.services import secret_manager

    sts, _ = box
    monkeypatch.setattr(secret_manager, "get_api_key", lambda: "secret-key-A")
    _arm(sts)
    assert "secret-key-A" not in repr(sts.peek())


def test_run_refuses_when_the_key_changed_while_the_dialog_was_open(monkeypatch):
    """The dialog reads the key when it opens; a run must not bill a different one."""
    from unittest.mock import MagicMock

    from infrared_city_gis import (
        infrared_city_run_multiple_simulation_dialog as run_dialog,
    )

    warned, reached = [], []
    monkeypatch.setattr(run_dialog, "get_api_key", lambda: "key-B")
    monkeypatch.setattr(run_dialog.QMessageBox, "warning", lambda *a: warned.append(a[1]))
    monkeypatch.setattr(run_dialog, "selected_building_layer", lambda *a: reached.append(a))
    dialog = MagicMock(api_key="key-A")

    run_dialog.InfraredCityRunMultipleSimulationDialog._accept(dialog)

    assert warned == ["API Key Changed"]
    assert reached == []   # refused before collecting any input


def test_the_box_cannot_be_edited(box):
    """A run uses the stored polygon, so an outline moved on the map would show
    a tile the run does not use (review of #81)."""
    sts, tile_box_layer = box
    _arm(sts)
    layer = tile_box_layer.box_layer()
    assert layer.readOnly()
    assert not layer.startEditing()
