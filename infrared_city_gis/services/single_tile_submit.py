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

from qgis.core import QgsProject
from qgis.PyQt.QtWidgets import QMessageBox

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
    box = tile_box_layer.box_layer()
    if box is not None:
        node = QgsProject.instance().layerTreeRoot().findLayer(box.id())
        if node is not None and not node.isVisible():
            return False
    return True


def submit_single_tile(dlg, polygon: dict, area, armed) -> Optional[SingleTilePoller]:
    """:func:`run_sdk_single_tile_async`, while *armed* is still the armed tile.

    Returns ``None`` (a message was shown, nothing submitted) when the tile was
    released or replaced since the dialog opened, also during the run's own
    preparation.
    """
    def still_armed() -> bool:
        if is_still_armed(armed):
            return True
        logger.warning("Single-tile run refused: the tile was released since the dialog opened")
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
