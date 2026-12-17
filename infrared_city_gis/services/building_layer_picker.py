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
features inside the run area. Each entry shows that count, and where two
entries would still read the same, the layer's source, so they are told apart. When none qualifies, the dropdown
is empty and the dialog says what each layer lacks. The dialog also says how
much of the run area the chosen layer covers.
"""

from __future__ import annotations

import os
from collections import Counter
from typing import List, Optional, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsDistanceArea,
    QgsFeatureRequest,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsProviderRegistry,
    QgsVectorLayer,
    QgsWkbTypes,
)

from ..infrared_logger import logger
from . import tile_box_layer
from .building_context import context_filter
from .feature_height import (
    ESTIMATED_SOURCES,
    height_field_names,
    is_levels_field,
    resolve_feature_height_with_source,
)
from .ground_materials import GROUND_LAYER_PREFIX
from .qgis_area_buildings import MIN_USABLE_HEIGHT_M

#: Above this share of the run area under footprints, the dialog warns. Dense
#: city centres reach about half; a footprint layer above 60% is far more
#: likely to be blocks or parcels than buildings.
HIGH_COVERAGE = 0.6

_NAME_HINT = "building"

#: Said after the building count of the height note: the count is not only the
#: run area, and the user would otherwise look for them inside it.
_NEAR = " in or within 100 m of the run area"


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
    unnamed: List[QgsVectorLayer] = []
    for layer in polygon_layers():
        name = layer.name().strip().lower()
        # A ground-* layer is a surface, never a building, whatever follows
        # the prefix (an old fetch made "ground-building"): extruded, it would
        # turn flat ground polygons into blocks. Skipped outright, so the
        # "no buildings layer" note does not suggest renaming it either.
        # strip() as the ground-layer reader does, so " ground-x" counts too.
        if name.startswith(GROUND_LAYER_PREFIX):
            continue
        if _NAME_HINT not in name:
            # Counted only if nothing qualifies, below: a slow remote layer
            # that can never be the buildings must not hold up the dialog.
            unnamed.append(layer)
            continue
        count = features_in_area(layer, polygon)
        if count:
            candidates.append((layer, count))
        else:
            rejected.append(f"'{layer.name()}': no features in this area")
    for layer in QgsProject.instance().mapLayers().values():
        if not isinstance(layer, QgsVectorLayer) or _NAME_HINT not in layer.name().lower():
            continue
        if layer.name().strip().lower().startswith(GROUND_LAYER_PREFIX):
            continue
        if layer.geometryType() != QgsWkbTypes.PolygonGeometry:
            rejected.append(f"'{layer.name()}': not a polygon layer")
    if not candidates:
        for layer in unnamed:
            if _is_remote(layer):
                # Explaining must not freeze the dialog on a slow server, and
                # without the name the layer could not qualify anyway.
                rejected.append(f"'{layer.name()}': no \"{_NAME_HINT}\" in its name (remote, not counted)")
                continue
            count = features_in_area(layer, polygon)
            if count:
                rejected.append(f"'{layer.name()}': {count} feature{'s' if count != 1 else ''} here, "
                                f'but no "{_NAME_HINT}" in its name')
    return candidates, rejected


#: Providers that read local data. Not "virtual": a virtual layer can query a
#: PostGIS or WFS layer underneath (review of #83).
_LOCAL_PROVIDERS = {"memory", "ogr", "spatialite", "delimitedtext"}

#: A local provider still reads over the network when its source holds one of
#: these: a URL, or a GDAL network file system.
_NETWORK_TOKENS = ("http://", "https://", "ftp://", "/vsicurl", "/vsis3", "/vsigs", "/vsiaz",
                   "/vsiadls", "/vsioss", "/vsiswift", "/vsiwebhdfs", "/vsihdfs")


def _is_remote(layer: QgsVectorLayer) -> bool:
    """Whether reading *layer* may wait on a server (database, WFS, a URL)."""
    if layer.providerType() not in _LOCAL_PROVIDERS:
        return True
    source = layer.source().lower()
    # Anywhere in the source, not only at its start: GDAL chains paths, as in
    # /vsizip//vsicurl/https://example.org/data.zip (review of #83).
    return source.startswith(("wfs:", "pg:")) or any(tok in source for tok in _NETWORK_TOKENS)


def _source_hint(layer: QgsVectorLayer) -> str:
    """A short word on where *layer* comes from: its file name, or that it is
    a temporary layer."""
    provider = layer.providerType()
    if provider == "memory":
        return "temporary layer"
    # Only a local file's name: a database or web source is a connection
    # string that can hold a password or token, never shown (review of #82).
    try:
        path = QgsProviderRegistry.instance().decodeUri(provider, layer.source()).get("path") or ""
    except Exception:  # noqa: BLE001 - a label hint, never a reason to fail
        path = ""
    name = os.path.basename(str(path).rstrip("/\\"))
    return name if name and os.path.isfile(str(path)) else provider


def candidate_labels(candidates: List[Tuple[QgsVectorLayer, int]]) -> List[str]:
    """The dropdown text per candidate: name and in-area count, and where two
    would read the same, the source, then the position, so no two entries look
    alike (review of #81: two versions of one layer, same name and count)."""
    plain = [f"{layer.name()} — {count} in area" for layer, count in candidates]
    labels = [f"{label} · {_source_hint(layer)}" if plain.count(label) > 1 else label
              for (layer, _count), label in zip(candidates, plain)]
    counts = Counter(labels)
    seen: Counter = Counter()
    numbered = []
    for label in labels:
        if counts[label] > 1:
            seen[label] += 1
            label = f"{label} ({seen[label]})"
        numbered.append(label)
    return numbered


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
    for (layer, _count), label in zip(candidates, candidate_labels(candidates)):
        combo.addItem(label, layer)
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
    0..1. Overlapping footprints count once. Returns ``(0, None)`` when it cannot be measured.
    """
    try:
        area_geom = _area_in_layer_crs(layer, polygon)

        measure = QgsDistanceArea()
        measure.setSourceCrs(layer.crs(), QgsProject.instance().transformContext())
        measure.setEllipsoid(QgsProject.instance().ellipsoid() or "EPSG:7030")
        total = measure.measureArea(area_geom)
        if total <= 0:
            return 0, None

        parts = []
        request = QgsFeatureRequest().setFilterRect(area_geom.boundingBox())
        request.setNoAttributes()
        for feat in layer.getFeatures(request):
            geom = feat.geometry()
            if geom is None or geom.isEmpty() or not geom.intersects(area_geom):
                continue
            parts.append(geom.intersection(area_geom))
        # The union: overlapping footprints count once (review of #81).
        covered = measure.measureArea(QgsGeometry.unaryUnion(parts)) if parts else 0.0
        return len(parts), min(1.0, covered / total)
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
    """``(buildings, estimated, height_fields, low)`` for the features of *layer*
    that a run over the WGS84 *polygon* sends, resolved as the run resolves them.

    That is the area plus the collector's 100 m context, not the area alone: a
    building just past the edge is extruded too, and its guessed height changes
    the result as well (review of #81). *estimated* counts buildings whose
    height is a guess (building type, or the 6 m default); *height_fields*
    names the layer's fields that could have held a height. *low* counts
    features under 0.5 m, which the collector leaves out of the run, so they
    are not among the buildings. Returns ``None`` when it cannot be measured.
    """
    try:
        rect, sent = context_filter(layer, polygon)
        names = [f.name() for f in layer.fields()]
        request = QgsFeatureRequest().setFilterRect(rect)
        count = estimated = low = 0
        for feat in layer.getFeatures(request):
            geom = feat.geometry()
            if geom is None or geom.isEmpty() or not sent(geom):
                continue
            h, source = resolve_feature_height_with_source(
                feat, names, geom=geom, permissive=True)
            if h is not None and float(h) < MIN_USABLE_HEIGHT_M:
                low += 1  # the collector leaves it out: not a building of the run
                continue
            count += 1
            if source in ESTIMATED_SOURCES:
                estimated += 1
        return count, estimated, height_field_names(names), low
    except Exception as e:  # noqa: BLE001 - a hint, never a reason to fail
        logger.warning("Height check of %r failed: %s", layer.name(), e)
        return None


def describe_heights(layer: Optional[QgsVectorLayer], polygon: Optional[dict]) -> str:
    """A warning when ANY building the run sends has an estimated height.

    One guessed height already makes the result inexact, so there is no
    threshold (decided 2026-12-17). Empty when every height is read from data.
    The text tells apart a layer with no height field from one whose field is
    there but empty, zero or not a number, and names what to fill (INF-1365).
    """
    if layer is None or polygon is None:
        return ""
    measured = estimated_heights(layer, polygon)
    if measured is None:
        return ""
    count, estimated, fields, low = measured
    dropped = (f"{low} feature{'s are' if low != 1 else ' is'} lower than 0.5 m "
               "and left out of the run." if low else "")
    if estimated == 0:
        if dropped:
            logger.warning("Buildings layer %r: %s", layer.name(), dropped)
        return f"Heights: {dropped}" if dropped else ""
    guess = "estimated from the building type, or 6 m"
    if fields:
        # Name the ONE field the resolver reads first: a value there always
        # wins, while a 0 in it would hide a value put into any later field.
        quoted = " or ".join(f'"{name}"' for name in fields)
        first = fields[0]
        unit = "the number of floors" if is_levels_field(first) else "the height in metres"
        note = (
            f"Heights: {estimated} of {count} buildings{_NEAR} have no usable value in "
            f"{quoted} (empty, zero or not a number), so their height is {guess}. "
            f'For exact results, fill "{first}" with {unit}.'
        )
    else:
        note = (
            f"Heights: {estimated} of {count} buildings{_NEAR} are {guess}: the layer "
            "has no height or levels field. For exact results, add a numeric "
            "field named height or building_height (metres), or "
            "building:levels (floors)."
        )
    note = f"{note} {dropped}" if dropped else note
    logger.warning("Buildings layer %r: %s", layer.name(), note)
    return note
