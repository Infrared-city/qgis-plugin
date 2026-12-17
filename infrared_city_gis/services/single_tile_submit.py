"""Submit a single-tile run only while its tile is still the armed one.

The Run dialog reads the armed tile when it opens and keeps its polygon. The
tile can be released while the dialog is open: its box layer removed or
hidden, or another tile picked. Pressing OK then still sent one billable job
for a tile the map no longer showed as picked (review of #81). So the tile is
checked once before the run is prepared, and again as the very last step
before ``analyses.execute``, after the runner's last event flush, since a
queued box removal is processed there (review of #84). A released tile
refuses the run; it never falls back to an area run, which would bill a
different selection.
"""

from __future__ import annotations

from typing import Optional

from qgis.core import Qgis, QgsProject
from qgis.PyQt.QtWidgets import QMessageBox
from qgis.utils import iface

from ..infrared_logger import logger
from . import single_tile_selection, tile_box_layer
from .sdk_single_tile import SingleTilePoller, run_sdk_single_tile_async


def is_still_armed(armed) -> bool:
    """Whether *armed* is still the armed pick and its box is still shown.

    The same pick, by identity: a new pick of the very same tile is a new
    choice and must not authorise a dialog opened on the old one. A hidden
    box counts as released at once, because the visibility handler clears
    the selection only on the next event-loop turn.
    """
    if armed is None or single_tile_selection.current() is not armed:
        return False
    if tile_box_layer.release_pending():  # hidden this turn, its clear still queued
        return False
    # The plugin draws a box for every armed tile (initGui subscribes
    # tile_box_layer.sync), so a tile is runnable only with its box on the map:
    # in the registry AND visible in the layer tree. No node means the box is
    # leaving the tree while still registered (review of #84).
    box = tile_box_layer.box_layer()
    if box is None:
        return False
    node = QgsProject.instance().layerTreeRoot().findLayer(box.id())
    return node is not None and node.isVisible()


def submit_single_tile(dlg, polygon: dict, area, armed) -> Optional[SingleTilePoller]:
    """:func:`run_sdk_single_tile_async`, while *armed* is still the armed tile.

    Returns ``None`` (nothing submitted) when the tile was released or replaced
    since the dialog opened, also during the run's own preparation, or when
    the dialog was closed (Cancel) before the submission.
    """
    def still_armed() -> bool:
        if dlg is not None and not dlg.isVisible():
            # Cancelled during preparation: the user closed the dialog, so
            # no run, and no message either (review of #84).
            logger.warning("Single-tile run refused: the dialog was closed before submission")
            _not_submitted()
            return False
        # And picked under the key the client bills: a key changed and changed
        # back during the dialog passes current(), not this (review of #84).
        if is_still_armed(armed) and armed.api_key == getattr(dlg, "api_key", armed.api_key):
            return True
        logger.warning("Single-tile run refused: the tile was released since the dialog opened")
        _not_submitted()
        QMessageBox.warning(
            dlg, "Tile No Longer Selected",
            "The tile picked for this run is no longer selected: its box was "
            "removed or hidden, or another tile was picked. Nothing was "
            "submitted. Pick the tile again, then open Run simulation again.",
        )
        return False

    if not still_armed():
        return None
    return run_sdk_single_tile_async(dlg, polygon, area, still_armed=still_armed)


def _not_submitted() -> None:
    """Replace the runner's "submitting…" message: no job went out (review of #84)."""
    if iface is not None:
        iface.messageBar().clearWidgets()
        iface.messageBar().pushMessage("InfraredCity", "single-tile run not submitted",
                                       level=Qgis.Warning, duration=10)
