"""A single-tile result is legended over its own grid, like an area run (INF-1328).

An area run's legend is the range the SDK measured over the merged grid (SDK
1.0, DEVIATIONS D214). The single-tile path used to read the backend's per-job
``min-legend``/``max-legend`` instead: a display recommendation that started
degrees below the data (21-30 C over a 23.5-30.4 C grid). On the binned ramp
the top band takes everything above the maximum, so a park at 29 C and its
paths at 29.5 C shared one colour and the paths vanished, while the same
scenario run as an area showed them.
"""

import numpy as np
import pytest

from infrared_city_gis.models.analysis import AnalysisType
from infrared_city_gis.services import sdk_single_tile
from infrared_city_gis.services.render_state import AreaRenderState

POLYGON = {"type": "Polygon", "coordinates": [[
    [16.349, 48.214], [16.356, 48.214], [16.356, 48.219], [16.349, 48.219], [16.349, 48.214],
]]}


@pytest.fixture
def applied(monkeypatch, tmp_path):
    """The legend bounds the render hands to the result layer."""
    seen = {}
    monkeypatch.setattr(sdk_single_tile, "generate_geotiff", lambda *a, **k: None)
    monkeypatch.setattr(sdk_single_tile, "clear_layer_selections", lambda: None)
    monkeypatch.setattr(sdk_single_tile, "_status", lambda *a, **k: None)
    monkeypatch.setattr(
        sdk_single_tile, "add_result_raster",
        lambda **k: seen.update(low=k["min_legend_value"], high=k["max_legend_value"]),
    )
    monkeypatch.setattr(sdk_single_tile.tempfile, "mkdtemp", lambda prefix: str(tmp_path))

    def render(low=None, high=None):
        grid = np.full((512, 512), 29.0, dtype=np.float32)
        grid[0, 0], grid[1, 1], grid[2, 2] = 23.5, 30.4, np.nan
        state = AreaRenderState(AnalysisType.THERMAL_COMFORT_INDEX, None, low, high)
        sdk_single_tile.render_single_tile_result(state, POLYGON, None, grid)
        return seen["low"], seen["high"]

    return render


def test_the_legend_is_the_grids_own_range(applied):
    low, high = applied()

    assert low == pytest.approx(23.5) and high == pytest.approx(30.4)


def test_manual_values_still_win_bound_by_bound(applied):
    low, high = applied(low=25.0)

    assert low == 25.0 and high == pytest.approx(30.4)
