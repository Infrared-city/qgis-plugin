"""Submit a single-tile run only while its tile is still the armed one.

The Run dialog reads the armed tile when it opens and keeps its polygon. The
tile can be released while the dialog is open: its box layer removed or
hidden, or the API key changed. Pressing OK then still sent one billable job
for a tile the map no longer showed as picked (review of #81). So the tile is
checked again right before submission. A released tile refuses the run; it
never falls back to an area run, which would bill a different selection.
"""

from __future__ import annotations

from typing import Optional

from qgis.PyQt.QtWidgets import QMessageBox

from ..infrared_logger import logger
from . import single_tile_selection
from .sdk_single_tile import SingleTilePoller, run_sdk_single_tile_async


def submit_single_tile(dlg, polygon: dict, area, armed) -> Optional[SingleTilePoller]:
    """:func:`run_sdk_single_tile_async`, if *armed* is still the armed tile.

    Returns ``None`` (a message was shown, nothing submitted) when the tile was
    released or replaced since the dialog opened.
    """
    if armed is None or single_tile_selection.current() != armed:
        logger.warning("Single-tile run refused: the tile was released since the dialog opened")
        QMessageBox.warning(
            dlg, "Tile No Longer Selected",
            "The tile picked for this run is no longer selected: its box was "
            "removed or hidden, another tile was picked, or the API key "
            "changed. Nothing was submitted. Pick the tile again, then open "
            "Run simulation again.",
        )
        return None
    return run_sdk_single_tile_async(dlg, polygon, area)
