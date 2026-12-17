"""The run dialog's "Buildings layer" dropdown: which layer becomes the buildings.

A run used to take its buildings from a layer it found on its own: the active
layer if its name held "building", otherwise the first layer in the project
whose name did. The user never saw which one. In a project with several layers
named like that (a LiDAR workflow keeps one per step), the run could extrude a
block, parcel or mask layer, and every cell under a "building" comes back with
no value. That looked like "UTCI only on the streets": the yards, the lawns and
everything else inside the blocks were blank, with or without ground materials.

So the layer is now chosen in the dialog, and only from layers that can be the
buildings of THIS run: polygon layers with "building" in their name and
features inside the run area. Each entry shows that count, so two layers with
the same name (two fetches) are told apart. When none qualifies, the dropdown
is empty and the dialog says what each layer lacks. The dialog also says how
much of the run area the chosen layer covers.
"""

from __future__ import annotations

from typing import List, Optional, Tuple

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
from . import tile_box_layer
from .feature_height import (
    ESTIMATED_SOURCES,
    height_field_names,
    resolve_feature_height_with_source,
)
from .ground_materials import GROUND_LAYER_PREFIX

#: Above this share of the run area under footprints, the dialog warns. Dense
#: city centres reach about half; a footprint layer above 60% is far more
#: likely to be blocks or parcels than buildings.
HIGH_COVERAGE = 0.6

_NAME_HINT = "building"


def polygon_layers() -> List[QgsVectorLayer]:
    """Every polygon vector layer, in the order of the Layers panel.

    Leaves out the plugin's own tile box: it always has one feature in the run
    area, so it would be listed in the "no buildings layer" note, and a user
    who renamed it to hold "building" would extrude the whole tile as one block.
    Matched by layer id, not name, for exactly that reason.
    """
    box = tile_box_layer.box_layer()
    box_id = box.id() if box is not None else None
    out: List[QgsVectorLayer] = []
    for node in QgsProject.instance().layerTreeRoot().findLayers():
        layer = node.layer()
        if not isinstance(layer, QgsVectorLayer) or layer.id() == box_id:
            continue
        if layer.geometryType() == QgsWkbTypes.PolygonGeometry:
            out.append(layer)
    return out


def _area_in_layer_crs(layer: QgsVectorLayer, polygon: dict) -> QgsGeometry:
    """The WGS84 *polygon* as a geometry in *layer*'s CRS."""
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    to_layer = QgsCoordinateTransform(wgs84, layer.crs(), QgsProject.instance())
    ring = [to_layer.transform(QgsPointXY(lon, lat))
            for lon, lat in polygon["coordinates"][0]]
    return QgsGeometry.fromPolygonXY([ring])


def features_in_area(layer: QgsVectorLayer, polygon: dict) -> int:
    """How many of *layer*'s features touch the WGS84 *polygon*."""
    try:
        area_geom = _area_in_layer_crs(layer, polygon)
        request = QgsFeatureRequest().setFilterRect(area_geom.boundingBox())
        request.setNoAttributes()
        return sum(1 for f in layer.getFeatures(request)
                   if f.hasGeometry() and f.geometry().intersects(area_geom))
    except Exception as e:  # noqa: BLE001 - an unreadable layer just does not qualify
        logger.warning("Counting features of %r failed: %s", layer.name(), e)
        return 0


def building_candidates(polygon: Optional[dict]) -> Tuple[List[Tuple[QgsVectorLayer, int]], List[str]]:
    """The layers that can be this run's buildings, and why the others cannot.

    A candidate is a polygon layer with "building" in its name and at least one
    feature in *polygon*; it comes with that count. The second list says, per
    layer named like buildings that did not qualify, what it lacks; other
    polygon layers are listed only when nothing qualifies, so the user sees
    where their buildings may be.
    """
    candidates: List[Tuple[QgsVectorLayer, int]] = []
    rejected: List[str] = []
    if polygon is None:
        return candidates, rejected
    unnamed: List[str] = []
    for layer in polygon_layers():
        name = layer.name().strip().lower()
        # A ground-* layer is a surface, never a building, whatever follows
        # the prefix (an old fetch made "ground-building"): extruded, it would
        # turn flat ground polygons into blocks. Skipped outright, so the
        # "no buildings layer" note does not suggest renaming it either.
        # strip() as the ground-layer reader does, so " ground-x" counts too.
        if name.startswith(GROUND_LAYER_PREFIX):
            continue
        named = _NAME_HINT in name
        count = features_in_area(layer, polygon)
        if named and count:
            candidates.append((layer, count))
        elif named:
            rejected.append(f"'{layer.name()}': no features in this area")
        elif count:
            unnamed.append(f"'{layer.name()}': {count} feature{'s' if count != 1 else ''} here, but no "
                           f'"{_NAME_HINT}" in its name')
    for layer in QgsProject.instance().mapLayers().values():
        if not isinstance(layer, QgsVectorLayer) or _NAME_HINT not in layer.name().lower():
            continue
        if layer.name().strip().lower().startswith(GROUND_LAYER_PREFIX):
            continue
        if layer.geometryType() != QgsWkbTypes.PolygonGeometry:
            rejected.append(f"'{layer.name()}': not a polygon layer")
    if not candidates:
        rejected.extend(unnamed)
    return candidates, rejected


def default_building_layer(
    candidates: List[Tuple[QgsVectorLayer, int]], preferred: Optional[QgsVectorLayer],
) -> Optional[QgsVectorLayer]:
    """*preferred* if it is a candidate, else the candidate with most features."""
    layers = [layer for layer, _ in candidates]
    if preferred is not None and preferred in layers:
        return preferred
    return max(candidates, key=lambda c: c[1])[0] if candidates else None


def populate_building_layer_dropdown(
    combo, polygon: Optional[dict], preferred: Optional[QgsVectorLayer] = None,
) -> Tuple[Optional[QgsVectorLayer], List[str]]:
    """Fill *combo* with this run's candidate layers and select the default.

    Returns the selected layer (``None`` when nothing qualifies) and the
    reasons the other layers were left out.
    """
    combo.clear()
    candidates, rejected = building_candidates(polygon)
    for layer, count in candidates:
        combo.addItem(f"{layer.name()} — {count} in area", layer)
    chosen = default_building_layer(candidates, preferred)
    if chosen is not None:
        combo.setCurrentIndex([layer for layer, _ in candidates].index(chosen))
    logger.info(
        "Buildings layer dropdown: %d candidate(s) %s; preselected %r; left out: %s",
        len(candidates), [(layer.name(), n) for layer, n in candidates],
        chosen.name() if chosen else None, rejected,
    )
    return chosen, rejected


def no_candidate_note(rejected: List[str]) -> str:
    """The red note shown when no layer can be the buildings of this run."""
    note = ('No buildings layer for this area. It must be a polygon layer, have '
            f'"{_NAME_HINT}" in its name, and have features inside the selected area.')
    if rejected:
        note += "\nFound: " + " · ".join(rejected)
    else:
        note += "\nThe project has no polygon layer."
    return note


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
        area_geom = _area_in_layer_crs(layer, polygon)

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
    if layer is None or polygon is None:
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


def estimated_heights(layer: QgsVectorLayer, polygon: dict):
    """``(buildings, estimated, height_fields)`` for *layer* inside the WGS84
    *polygon*, resolved exactly as the run resolves them.

    *estimated* counts buildings whose height is a guess (building type, or the
    6 m default); *height_fields* names the layer's fields that could have held
    a height. Returns ``None`` when it cannot be measured.
    """
    try:
        area_geom = _area_in_layer_crs(layer, polygon)
        names = [f.name() for f in layer.fields()]
        request = QgsFeatureRequest().setFilterRect(area_geom.boundingBox())
        count = estimated = 0
        for feat in layer.getFeatures(request):
            geom = feat.geometry()
            if geom is None or geom.isEmpty() or not geom.intersects(area_geom):
                continue
            count += 1
            _h, source = resolve_feature_height_with_source(
                feat, names, geom=geom, permissive=True)
            if source in ESTIMATED_SOURCES:
                estimated += 1
        return count, estimated, height_field_names(names)
    except Exception as e:  # noqa: BLE001 - a hint, never a reason to fail
        logger.warning("Height check of %r failed: %s", layer.name(), e)
        return None


def describe_heights(layer: Optional[QgsVectorLayer], polygon: Optional[dict]) -> str:
    """A warning when ANY building in the run area has an estimated height.

    One guessed height already makes the result inexact, so there is no
    threshold (decided 2026-12-17). Empty when every height is read from data.
    The text tells apart a layer with no height field from one whose field is
    there but empty, zero or not a number, and names what to fill (INF-1365).
    """
    if layer is None or polygon is None:
        return ""
    measured = estimated_heights(layer, polygon)
    if measured is None or measured[1] == 0:
        return ""
    count, estimated, fields = measured
    guess = "estimated from the building type, or 6 m"
    if fields:
        # Fill THAT field: the resolver takes the first height field that has
        # a number, so a 0 in "height" would hide a new building_height.
        quoted = " or ".join(f'"{name}"' for name in fields)
        which = "it" if len(fields) == 1 else "one of them"
        floors = any("level" in name.lower() for name in fields)
        tail = " (a levels field takes floors)." if floors else "."
        note = (
            f"Heights: {estimated} of {count} buildings have no usable value in "
            f"{quoted} (empty, zero or not a number), so their height is {guess}. "
            f"For exact results, fill {which} with the height in metres{tail}"
        )
    else:
        note = (
            f"Heights: {estimated} of {count} buildings are {guess}: the layer "
            "has no height field. For exact results, add a numeric field named "
            "height or building_height (metres), or building:levels (floors)."
        )
    logger.warning("Buildings layer %r: %s", layer.name(), note)
    return note
