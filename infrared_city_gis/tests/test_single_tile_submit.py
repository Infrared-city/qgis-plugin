"""A single-tile run is submitted only while its tile is still the armed one.

The Run dialog keeps the tile it opened on. If the tile is released while the
dialog is open (its box removed or hidden, another pick, a changed key), OK
used to still send one billable job for it (review of #81). Now it refuses,
and never falls back to an area run.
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
    from infrared_city_gis.services import single_tile_selection as sts
    from infrared_city_gis.services import single_tile_submit

    sts.clear()
    sent, warned = [], []
    monkeypatch.setattr(single_tile_submit, "run_sdk_single_tile_async",
                        lambda dlg, polygon, area: sent.append(polygon) or "poller")
    monkeypatch.setattr(single_tile_submit.QMessageBox, "warning",
                        lambda *args: warned.append(args[1]))
    yield sts, single_tile_submit.submit_single_tile, sent, warned
    sts.clear()


def test_the_armed_tile_is_submitted(submit):
    sts, submit_single_tile, sent, warned = submit
    armed = _arm(sts)
    assert submit_single_tile(None, armed.polygon, object(), armed) == "poller"
    assert sent == [armed.polygon] and warned == []


def test_a_tile_released_while_the_dialog_is_open_is_not_submitted(submit):
    sts, submit_single_tile, sent, warned = submit
    armed = _arm(sts)
    sts.clear()  # the box removed or hidden
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == [] and warned == ["Tile No Longer Selected"]


def test_a_tile_replaced_by_another_pick_is_not_submitted(submit):
    sts, submit_single_tile, sent, warned = submit
    armed = _arm(sts)
    _arm(sts, lon=LON + 0.01)
    assert submit_single_tile(None, armed.polygon, object(), armed) is None
    assert sent == []
