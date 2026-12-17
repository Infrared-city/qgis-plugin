"""A single-tile run is submitted only while its tile is still the armed one.

The Run dialog keeps the tile it opened on. If the tile is released while the
dialog is open (its box removed or hidden, another pick), OK used to still send
one billable job for it (review of #81). The check is repeated as the last
step before ``analyses.execute``, after the runner's event flushes (review of
#84), and it compares the pick itself, not its coordinates.
"""

import pytest

pytestmark = pytest.mark.qgis

LON, LAT, D = 16.373, 48.215, 0.003


def _arm(sts, lon=LON):
    sts.set_selection(
        polygon={"type": "Polygon", "coordinates": [[[lon, LAT], [lon + D, LAT], [lon + D, LAT + D],
                                                     [lon, LAT + D], [lon, LAT]]]},
        center_lon=lon + D / 2, center_lat=LAT + D / 2, bbox=(lon, LAT, lon + D, LAT + D))
    return sts.current()


@pytest.fixture
def submit(qgis_app, monkeypatch):
    """The real armed tile and box; the runner replaced by *runner*, which gets
    the still_armed callback and returns a poller only if it says yes."""
    from qgis.core import QgsProject

    from infrared_city_gis.services import single_tile_selection as sts
    from infrared_city_gis.services import single_tile_submit, tile_box_layer

    QgsProject.instance().clear()
    sts.clear()
    sts.subscribe(tile_box_layer.sync)
    sent, warned = [], []
    during = []  # steps the fake runner takes while "preparing", before execute

    def runner(dlg, polygon, area, still_armed):
        for step in during:
            step()
        if not still_armed():
            return None
        sent.append(polygon)
        return "poller"

    monkeypatch.setattr(single_tile_submit, "run_sdk_single_tile_async", runner)
    monkeypatch.setattr(single_tile_submit.QMessageBox, "warning",
                        lambda *args: warned.append(args[1]))
    yield sts, single_tile_submit.submit_single_tile, sent, warned, during
    sts.clear()
    sts._LISTENERS.clear()
    tile_box_layer.unwatch()
    QgsProject.instance().clear()


def test_the_armed_tile_is_submitted(submit):
    sts, submit_single_tile, sent, warned, _ = submit
    armed = _arm(sts)
    assert submit_single_tile(None, armed.polygon, object(), armed) == "poller"
    assert sent == [armed.polygon] and warned == []


def test_a_tile_released_before_ok_is_not_submitted(submit):
    sts, submit_single_tile, sent, warned, _ = submit
    armed = _arm(sts)
    sts.clear()
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == [] and warned == ["Tile No Longer Selected"]


def test_a_tile_released_while_the_run_is_prepared_is_not_submitted(submit):
    """The box removal is processed during the runner's own event flush, after
    the first check: the last check, right before execute, must catch it."""
    from qgis.core import QgsProject

    from infrared_city_gis.services import tile_box_layer

    sts, submit_single_tile, sent, warned, during = submit
    armed = _arm(sts)
    during.append(lambda: QgsProject.instance().removeMapLayer(tile_box_layer.box_layer().id()))
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == [] and warned == ["Tile No Longer Selected"]


def test_a_hidden_box_counts_as_released_before_its_deferred_clear(submit):
    from qgis.core import QgsProject

    from infrared_city_gis.services import tile_box_layer

    sts, submit_single_tile, sent, warned, during = submit
    armed = _arm(sts)
    node = QgsProject.instance().layerTreeRoot().findLayer(tile_box_layer.box_layer().id())
    during.append(lambda: node.setItemVisibilityChecked(False))  # clear() is only queued
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == []


def test_a_new_pick_of_the_same_tile_does_not_authorise_the_old_dialog(submit):
    sts, submit_single_tile, sent, warned, _ = submit
    armed = _arm(sts)
    sts.clear()
    again = _arm(sts)  # same coordinates, same key: equal fields, a new pick
    assert again == armed and again is not armed
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == []


def test_a_tile_replaced_by_another_pick_is_not_submitted(submit):
    sts, submit_single_tile, sent, warned, _ = submit
    armed = _arm(sts)
    _arm(sts, lon=LON + 0.01)
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == []


@pytest.mark.parametrize("armed", [False, True])
def test_the_runner_asks_right_before_execute(qgis_app, monkeypatch, armed):
    """The real runner: execute() is reached only when still_armed says yes,
    and still_armed is asked after the last status flush."""
    from types import SimpleNamespace

    from infrared_city_gis.services import sdk_single_tile as st

    calls = []

    class _Payload:
        def model_copy(self, **_kw):
            return self

    def _execute(payload):
        calls.append("execute")
        raise RuntimeError("stop here")

    monkeypatch.setattr(st, "_prepare_run", lambda dlg: _Payload())
    monkeypatch.setattr(st, "_single_tile_geometries", lambda area: ["mesh"])
    monkeypatch.setattr(st, "has_ground_material_support", lambda analysis: False)
    monkeypatch.setattr(st.AreaRenderState, "from_dialog", staticmethod(lambda dlg: SimpleNamespace(label="x")))
    monkeypatch.setattr(st, "make_client", lambda key: SimpleNamespace(analyses=SimpleNamespace(execute=_execute)))
    monkeypatch.setattr(st, "_status", lambda msg, **kw: calls.append("status"))
    monkeypatch.setattr(st, "show_error_dialog", lambda *a: None)

    def still_armed():
        calls.append("asked")
        return armed

    dlg = SimpleNamespace(api_key="k", analysis_type="utci")
    assert st.run_sdk_single_tile_async(dlg, {}, object(), still_armed=still_armed) is None
    assert calls[:2] == ["status", "asked"]
    assert ("execute" in calls) is armed


def test_a_box_gone_from_the_tree_but_not_the_registry_counts_as_released(submit):
    from qgis.core import QgsProject

    from infrared_city_gis.services import tile_box_layer

    sts, submit_single_tile, sent, warned, during = submit
    armed = _arm(sts)
    box = tile_box_layer.box_layer()
    during.append(lambda: QgsProject.instance().layerTreeRoot().removeLayer(box))
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == [] and QgsProject.instance().mapLayer(box.id()) is not None


def test_cancel_during_preparation_submits_nothing(submit):
    """OK, then Cancel before the last flush: the dialog is closed, the tile
    still armed, and no job may go out (review of #84)."""
    from types import SimpleNamespace

    sts, submit_single_tile, sent, warned, during = submit
    armed = _arm(sts)
    dlg = SimpleNamespace(visible=True)
    dlg.isVisible = lambda: dlg.visible
    during.append(lambda: setattr(dlg, "visible", False))
    assert submit_single_tile(dlg, armed.polygon, object(), armed) is None
    assert sent == [] and warned == [], "the user cancelled: no message"


def test_an_armed_tile_without_its_box_is_not_submitted(submit):
    """Every armed tile has a box on the map; without one, the map does not
    show what the run would bill, so nothing is sent."""
    from infrared_city_gis.services import tile_box_layer

    sts, submit_single_tile, sent, warned, _ = submit
    sts._LISTENERS.remove(tile_box_layer.sync)  # arm without drawing the box
    armed = _arm(sts)
    assert tile_box_layer.box_layer() is None
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == []


def test_a_box_hidden_and_shown_again_before_its_clear_counts_as_released(submit):
    """The visibility handler queues an unconditional clear; showing the box
    again in the same turn must not let the run through (review of #84)."""
    from qgis.core import QgsProject

    from infrared_city_gis.services import tile_box_layer

    sts, submit_single_tile, sent, warned, during = submit
    armed = _arm(sts)
    node = QgsProject.instance().layerTreeRoot().findLayer(tile_box_layer.box_layer().id())
    during.append(lambda: (node.setItemVisibilityChecked(False), node.setItemVisibilityChecked(True)))
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == []


def test_a_new_pick_after_a_hidden_box_runs_again(submit):
    from qgis.core import QgsProject

    from infrared_city_gis.services import tile_box_layer

    sts, submit_single_tile, sent, warned, _ = submit
    _arm(sts)
    QgsProject.instance().layerTreeRoot().findLayer(tile_box_layer.box_layer().id()).setItemVisibilityChecked(False)
    assert tile_box_layer.release_pending()
    sts.clear()  # what the queued clear does
    again = _arm(sts)
    assert not tile_box_layer.release_pending(), "a new box starts clean"
    assert submit_single_tile(None, again.polygon, object(), again) == "poller"


def test_a_tile_picked_under_another_key_than_the_dialog_bills_is_not_submitted(submit):
    """Key A at pick, B cached by the dialog, A back at OK: current() passes,
    but the client would bill B (review of #84)."""
    from types import SimpleNamespace

    sts, submit_single_tile, sent, warned, _ = submit
    armed = _arm(sts)
    dlg = SimpleNamespace(api_key=armed.api_key + "-other", isVisible=lambda: True)
    assert submit_single_tile(dlg, armed.polygon, object(), armed) is None
    assert sent == []


def test_the_deferred_clear_of_a_hidden_box_leaves_a_newer_pick_armed(submit, qgis_app):
    """Hide tile A, arm tile B before the queued clear runs: the real timer
    must not disarm B (review of #84)."""
    from qgis.core import QgsProject
    from qgis.PyQt.QtWidgets import QApplication

    from infrared_city_gis.services import tile_box_layer

    sts, submit_single_tile, sent, warned, _ = submit
    _arm(sts)
    QgsProject.instance().layerTreeRoot().findLayer(tile_box_layer.box_layer().id()).setItemVisibilityChecked(False)
    newer = _arm(sts, lon=LON + 0.01)
    for _ in range(5):
        QApplication.processEvents()
    assert sts.current() is newer
