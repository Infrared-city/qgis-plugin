"""The armed tile's 512 m box, drawn on a layer of its own.

A tile pick used to show itself as the buildings it selected on the active
layer. That tied the pick to the active layer: with the wrong one active (a
second buildings fetch 2 km away, under the same name) every pick failed with
"no buildings", although the Run dialog lets the buildings layer be chosen
anyway. The box is now its own layer, at the top of the Layers panel, whatever
layer is active.

The layer mirrors :mod:`single_tile_selection`: :func:`sync` is subscribed to it,
so arming draws the box and disarming (the toolbar toggle, a changed API key)
removes it. The other way round, deleting the layer or unticking it in the
Layers panel disarms: a hidden box must not keep steering runs and downloads
from a tile the map no longer shows.
"""

from __future__ import annotations

from typing import Optional

from qgis.core import (
    QgsFeature,
    QgsFillSymbol,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
)
from qgis.PyQt.QtCore import QTimer

from ..infrared_logger import logger
from . import single_tile_selection

LAYER_NAME = "Selected tile (512 m)"

_layer_id: Optional[str] = None
_watching = False
#: Set the moment the box is hidden, before the deferred clear runs, so a box
#: shown again within the same turn still counts as released (review of #84).
_release_pending = False


def sync() -> None:
    """Draw the armed box, or remove it when nothing is armed."""
    _remove()
    armed = single_tile_selection.peek()
    if armed is not None:
        _show(armed.polygon)


def release_pending() -> bool:
    """Whether hiding the box already released the tile, its clear still queued."""
    return _release_pending


def box_layer() -> Optional[QgsVectorLayer]:
    """The box layer on the map, or ``None``."""
    return QgsProject.instance().mapLayer(_layer_id) if _layer_id else None


def unwatch() -> None:
    """Stop listening for layer removal and visibility (plugin unload)."""
    global _watching
    if _watching:
        project = QgsProject.instance()
        for signal, slot in ((project.layersWillBeRemoved, _on_layers_removed),
                             (project.layerTreeRoot().visibilityChanged, _on_visibility_changed)):
            try:
                signal.disconnect(slot)
            except (TypeError, RuntimeError) as e:
                logger.debug("tile box: signal was not connected: %s", e)
        _watching = False


def _show(polygon: dict) -> None:
    global _layer_id, _watching, _release_pending
    _release_pending = False  # a new box: a new pick, nothing queued for it
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", LAYER_NAME, "memory")
    feature = QgsFeature()
    feature.setGeometry(QgsGeometry.fromPolygonXY(
        [[QgsPointXY(lon, lat) for lon, lat in polygon["coordinates"][0]]]))
    layer.dataProvider().addFeatures([feature])
    # Read-only: a run uses the stored polygon, so an outline moved with the
    # editing tools would show a tile the run does not use (review of #81).
    layer.setReadOnly(True)
    layer.renderer().setSymbol(QgsFillSymbol.createSimple({
        "color": "0,0,0,0", "outline_color": "#fff44f",  # lemon yellow
        "outline_width": "0.8", "outline_style": "dash",
    }))
    project = QgsProject.instance()
    project.addMapLayer(layer, False)
    project.layerTreeRoot().insertLayer(0, layer)
    _layer_id = layer.id()
    if not _watching:
        project.layersWillBeRemoved.connect(_on_layers_removed)
        # The ROOT, not the box's own node: moving the box into a group makes
        # QGIS replace its node, and a handler on the old one went silent.
        project.layerTreeRoot().visibilityChanged.connect(_on_visibility_changed)
        _watching = True
    logger.info("Tile box drawn on layer %r", LAYER_NAME)


def _remove() -> None:
    global _layer_id
    # Forget the id first: our own removal must not read as the user's.
    layer_id, _layer_id = _layer_id, None
    if layer_id and QgsProject.instance().mapLayer(layer_id) is not None:
        QgsProject.instance().removeMapLayer(layer_id)


def _on_layers_removed(layer_ids) -> None:
    global _layer_id
    if _layer_id is not None and _layer_id in layer_ids:
        _layer_id = None
        logger.info("Tile box layer deleted — single-tile mode released")
        single_tile_selection.clear()


def _on_visibility_changed(_node) -> None:
    global _release_pending
    # Any node: unticking a group that holds the box hides it too.
    node = QgsProject.instance().layerTreeRoot().findLayer(_layer_id) if _layer_id else None
    if node is not None and not node.isVisible():
        logger.info("Tile box hidden — single-tile mode released")
        _release_pending = True
        # Deferred: disarming removes this very node, which must not happen
        # while it is still emitting the signal. Bound to the hidden pick, so
        # a newer pick armed before it runs is left alone (review of #84).
        hidden = single_tile_selection.peek()
        QTimer.singleShot(0, lambda: _clear_if(hidden))


def _clear_if(pick) -> None:
    """Disarm, if *pick* is still the armed tile."""
    if pick is not None and single_tile_selection.peek() is pick:
        single_tile_selection.clear()
