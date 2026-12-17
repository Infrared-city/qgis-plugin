"""An area run is submitted only while its dialog is open and its key unchanged.

AreaPoller.start flushes events (_status) before run_area, so an Escape or
Cancel queued while the run was prepared closed the dialog there, and the
billable jobs still went out (review of #81, P0). The same flush could deliver
a key change, and run_area would bill the client's old key. The check is asked
after that flush, right before run_area.
"""

from types import SimpleNamespace

import pytest

pytestmark = pytest.mark.qgis


def _poller(may_submit, calls):
    from infrared_city_gis.services.area_poller import AreaPoller

    def run_area(*args, **kwargs):
        calls.append("run_area")
        return SimpleNamespace(jobs=["j1"])

    return AreaPoller(
        client=SimpleNamespace(run_area=run_area), polygon={}, area=SimpleNamespace(buildings={}),
        payload=object(), render_state=SimpleNamespace(label="x"), on_render=lambda *a: None,
        may_submit=may_submit,
    )


@pytest.fixture
def flushed(qgis_app, monkeypatch):
    """_status records the flush, so the test sees the order of events."""
    from infrared_city_gis.services import area_poller

    calls = []
    monkeypatch.setattr(area_poller, "_status", lambda msg, **kw: calls.append("status"))
    return calls


def test_a_withdrawn_run_sends_nothing(flushed):
    from infrared_city_gis.exceptions import SubmissionWithdrawn

    def may_submit():
        flushed.append("asked")
        return "the Run dialog was closed"

    poller = _poller(may_submit, flushed)
    with pytest.raises(SubmissionWithdrawn):
        poller.start()
    assert flushed == ["status", "asked"], "asked after the flush, and run_area never reached"


def test_an_allowed_run_is_submitted(flushed):
    poller = _poller(lambda: None, flushed)
    poller.start()
    poller._timer.stop()
    assert "run_area" in flushed


def test_the_check_is_required(qgis_app):
    """No default: a caller that forgets it fails at once, it does not submit
    unchecked."""
    from infrared_city_gis.services.area_poller import AreaPoller

    with pytest.raises(TypeError):
        AreaPoller(client=None, polygon={}, area=None, payload=None,
                   render_state=None, on_render=lambda *a: None)


@pytest.mark.parametrize("visible,key,reason", [
    (True, "k", None),
    (False, "k", "the Run dialog was closed"),
    (True, "other", "the API key changed"),
])
def test_dialog_may_submit(qgis_app, monkeypatch, visible, key, reason):
    from infrared_city_gis.services import area_poller, secret_manager

    monkeypatch.setattr(secret_manager, "get_api_key", lambda: key)
    dlg = SimpleNamespace(api_key="k", isVisible=lambda: visible)
    assert area_poller.dialog_may_submit(dlg) == reason
