"""The armed tile's 512 m box, drawn on a layer of its own.

A tile pick used to show itself as the buildings it selected on the active
layer. That tied the pick to the active layer: with the wrong one active (a
second buildings fetch 2 km away, under the same name) every pick failed with
"no buildings", although the Run dialog lets the buildings layer be chosen
anyway. The box is now its own layer, at the top of the Layers panel, whatever
layer is active.

The layer mirrors :mod:`single_tile_selection`: :func:`sync` is subscribed to it,
so arming draws the box and disarming (a submitted run, the toolbar toggle, an
API-key change) removes it. The other way round, deleting the layer by hand
disarms, the way clearing the highlight used to.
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

from ..infrared_logger import logger
from . import single_tile_selection

LAYER_NAME = "Selected tile (512 m)"

_layer_id: Optional[str] = None
_watching = False


def sync() -> None:
    """Draw the armed box, or remove it when nothing is armed."""
    _remove()
    armed = single_tile_selection.peek()
    if armed is not None:
        _show(armed.polygon)


def box_layer() -> Optional[QgsVectorLayer]:
    """The box layer on the map, or ``None``."""
    return QgsProject.instance().mapLayer(_layer_id) if _layer_id else None


def unwatch() -> None:
    """Stop listening for layer removal (plugin unload)."""
    global _watching
    if _watching:
        try:
            QgsProject.instance().layersWillBeRemoved.disconnect(_on_layers_removed)
        except (TypeError, RuntimeError) as e:
            logger.debug("tile box: removal signal was not connected: %s", e)
        _watching = False


def _show(polygon: dict) -> None:
    global _layer_id, _watching
    layer = QgsVectorLayer("Polygon?crs=EPSG:4326", LAYER_NAME, "memory")
    feature = QgsFeature()
    feature.setGeometry(QgsGeometry.fromPolygonXY(
        [[QgsPointXY(lon, lat) for lon, lat in polygon["coordinates"][0]]]))
    layer.dataProvider().addFeatures([feature])
    layer.renderer().setSymbol(QgsFillSymbol.createSimple({
        "color": "0,0,0,0", "outline_color": "#fff44f",  # lemon yellow
        "outline_width": "1.2", "outline_style": "dash",
    }))
    project = QgsProject.instance()
    project.addMapLayer(layer, False)
    project.layerTreeRoot().insertLayer(0, layer)
    _layer_id = layer.id()
    if not _watching:
        project.layersWillBeRemoved.connect(_on_layers_removed)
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
