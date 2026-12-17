"""Which features of a buildings layer a run sends: the area plus its context.

``collect_qgis_area_buildings`` does not stop at the run polygon. It keeps
every polygon part whose outer ring's bounding box reaches into the polygon's
bounding box grown by ``DEFAULT_CONTEXT_MARGIN_M`` (100 m), measured in the
run's own metre frame, because buildings just outside the area still shade it
and steer its wind. A check that counted only the features inside the polygon
would miss a building 20 m past the edge that the run extrudes at a guessed
6 m (INF-1365, review of #81).

:func:`context_filter` gives that same rule for the Run dialog's height note.
``tests/test_building_context.py`` pins it to the collector's own output, so
the two cannot drift apart unnoticed.
"""

from __future__ import annotations

from typing import Callable, List, Tuple

from qgis.core import (
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsGeometry,
    QgsProject,
    QgsRectangle,
    QgsVectorLayer,
)

from ._buildings_compare_helpers import make_xy_converters
from .qgis_area_buildings import (
    DEFAULT_CONTEXT_MARGIN_M,
    _all_polygon_parts,
    _feature_bbox_intersects,
    _polygon_meter_bbox,
)

#: How far past the context the provider filter reads, in metres (see below).
FILTER_REACH_M = 250.0


def context_filter(
    layer: QgsVectorLayer, polygon: dict, margin_m: float = DEFAULT_CONTEXT_MARGIN_M,
) -> Tuple[QgsRectangle, Callable[[QgsGeometry], bool]]:
    """``(rect, sent)`` for *layer* and the WGS84 run *polygon*.

    *rect* is a filter rectangle in the layer's CRS that holds every feature
    the run can send; *sent(geom)* says whether the collector keeps at least
    one part of *geom*, by the collector's own test.
    """
    wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
    crs = layer.crs()
    to_wgs84 = (QgsCoordinateTransform(crs, wgs84, QgsProject.instance())
                if crs.isValid() and crs != wgs84 else None)
    to_meters, to_lonlat = make_xy_converters(polygon)
    bbox = _polygon_meter_bbox(polygon, margin_m)

    # The provider filter only narrows the read; sent() decides. It reaches
    # FILTER_REACH_M further, because the collector compares bounding boxes in
    # the run's frame: a long diagonal footprint just past a corner of *bbox*
    # is kept there, while in a rotated layer CRS its own bbox can miss the
    # transformed rectangle's (review of #81). A footprint would have to be
    # far longer than FILTER_REACH_M to slip past.
    reach = FILTER_REACH_M
    lon0, lat0 = to_lonlat(bbox[0] - reach, bbox[1] - reach)
    lon1, lat1 = to_lonlat(bbox[2] + reach, bbox[3] + reach)
    rect = QgsRectangle(lon0, lat0, lon1, lat1)
    if to_wgs84 is not None:
        to_layer = QgsCoordinateTransform(wgs84, crs, QgsProject.instance())
        rect = to_layer.transformBoundingBox(rect)

    def _project(ring) -> List[Tuple[float, float]]:
        out = []
        for p in ring:
            lon, lat = to_wgs84.transform(p.x(), p.y()) if to_wgs84 is not None else (p.x(), p.y())
            out.append(to_meters(lon, lat))
        return out

    def sent(geom: QgsGeometry) -> bool:
        for rings in _all_polygon_parts(geom):
            if rings and len(rings[0]) >= 3 and _feature_bbox_intersects(_project(rings[0]), bbox):
                return True
        return False

    return rect, sent
