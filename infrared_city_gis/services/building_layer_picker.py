"""The run dialog's "Buildings layer" dropdown: which layer becomes the buildings.

A run used to take its buildings from a layer it found on its own: the active
layer if its name held "building", otherwise the first layer in the project
whose name did. The user never saw which one. In a project with several layers
named like that (a LiDAR workflow keeps one per step), the run could extrude a
block, parcel or mask layer, and every cell under a "building" comes back with
no value. That looked like "UTCI only on the streets": the yards, the lawns and
everything else inside the blocks were blank, with or without ground materials.

So the layer is now chosen in the dialog, and the dialog says how much of the
run area that layer covers. The default is the layer the selection was made on:
the tile pick's reference layer, or the active layer for an area selection.
"""

from __future__ import annotations

from typing import List, Optional

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDistanceArea,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorLayer,
    QgsWkbTypes,
)

from ..infrared_logger import logger

#: Above this share of the run area under footprints, the dialog warns. Dense
#: city centres reach about half; a footprint layer above 60% is far more
#: likely to be blocks or parcels than buildings.
HIGH_COVERAGE = 0.6

_NAME_HINT = "building"


def polygon_layers() -> List[QgsVectorLayer]:
    """Every polygon vector layer, in the order of the Layers panel."""
    out: List[QgsVectorLayer] = []
    for node in QgsProject.instance().layerTreeRoot().findLayers():
        layer = node.layer()
        if not isinstance(layer, QgsVectorLayer):
            continue
        if layer.geometryType() == QgsWkbTypes.PolygonGeometry:
            out.append(layer)
    return out


def default_building_layer(
    layers: List[QgsVectorLayer], preferred: Optional[QgsVectorLayer],
) -> Optional[QgsVectorLayer]:
    """The layer to preselect: *preferred*, else the first named like buildings."""
    if preferred is not None and preferred in layers:
        return preferred
    for layer in layers:
        if _NAME_HINT in layer.name().lower():
            return layer
    return layers[0] if layers else None


def populate_building_layer_dropdown(
    combo, preferred: Optional[QgsVectorLayer] = None,
) -> Optional[QgsVectorLayer]:
    """Fill *combo* with the polygon layers and select the default one.

    Returns the selected layer, or ``None`` when the project has no polygon
    layer at all.
    """
    combo.clear()
    layers = polygon_layers()
    for layer in layers:
        combo.addItem(layer.name(), layer)
    chosen = default_building_layer(layers, preferred)
    if chosen is not None:
        combo.setCurrentIndex(layers.index(chosen))
    logger.info(
        "Buildings layer dropdown: %d polygon layer(s); preselected %r "
        "(preferred %r)",
        len(layers), chosen.name() if chosen else None,
        preferred.name() if preferred else None,
    )
    return chosen


def selected_building_layer(combo) -> Optional[QgsVectorLayer]:
    """The layer chosen in *combo*, or ``None``."""
    data = combo.currentData()
    return data if isinstance(data, QgsVectorLayer) else None


def footprint_coverage(layer: QgsVectorLayer, polygon: dict):
    """``(features, share)`` of *layer* inside the WGS84 *polygon*.

    *share* is the part of the polygon's area under the layer's footprints,
    0..1. Overlapping footprints count once per feature, so the value is capped
    at 1. Returns ``(0, None)`` when it cannot be measured.
    """
    try:
        wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
        to_layer = QgsCoordinateTransform(wgs84, layer.crs(), QgsProject.instance())
        ring = [to_layer.transform(QgsPointXY(lon, lat))
                for lon, lat in polygon["coordinates"][0]]
        area_geom = QgsGeometry.fromPolygonXY([ring])

        measure = QgsDistanceArea()
        measure.setSourceCrs(layer.crs(), QgsProject.instance().transformContext())
        measure.setEllipsoid(QgsProject.instance().ellipsoid() or "EPSG:7030")
        total = measure.measureArea(area_geom)
        if total <= 0:
            return 0, None

        count, covered = 0, 0.0
        request = QgsFeatureRequest().setFilterRect(area_geom.boundingBox())
        request.setNoAttributes()
        for feat in layer.getFeatures(request):
            geom = feat.geometry()
            if geom is None or geom.isEmpty() or not geom.intersects(area_geom):
                continue
            count += 1
            covered += measure.measureArea(geom.intersection(area_geom))
        return count, min(1.0, covered / total)
    except Exception as e:  # noqa: BLE001 - a hint, never a reason to fail
        logger.warning("Footprint coverage of %r failed: %s", layer.name(), e)
        return 0, None


def describe_coverage(layer: Optional[QgsVectorLayer], polygon: Optional[dict]) -> str:
    """The one-line note shown under the dropdown (and logged)."""
    if layer is None:
        return ("No polygon layer in the project. Add your buildings layer "
                "before running.")
    if polygon is None:
        return ""
    count, share = footprint_coverage(layer, polygon)
    if share is None:
        return f"{count} features in the run area."
    note = f"{count} features cover {share:.0%} of the run area."
    if share > HIGH_COVERAGE:
        note += (
            " That is more than buildings usually cover. Every cell under "
            "this layer comes back without a value, so check that it holds "
            "building footprints, not blocks or parcels."
        )
    logger.info("Buildings layer %r: %s", layer.name(), note)
    return note
