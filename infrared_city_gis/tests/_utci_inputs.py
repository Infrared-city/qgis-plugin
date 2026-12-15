"""Where each simulation input sits on a single-tile result grid, and what it did.

Helpers for ``test_e2e_utci_inputs.py``. A single-tile grid is 512 x 512 cells
of 1 m, row 0 = south, in the SDK's local frame: origin at the tile polygon's
WGS84 bbox south-west corner, ``111320 * cos(centre lat)`` metres per degree of
longitude and ``111320`` per degree of latitude (see
``sdk_runner._merged_grid_wgs84_bbox``, which inverts the same projection to
place the GeoTIFF). Geometries are projected into that frame and rasterised on
cell centres, so "the cells under this polygon" means the same cells the
renderer would draw under it.
"""

import json
import math
from pathlib import Path

import numpy as np
from _sim_runner import LAT, LON, TILE_SIZE_M, polygon

M_PER_DEG_LAT = 111_320.0

#: The synthetic trees: what the run sends, and the footprint the test reads.
TREE_HEIGHT_M = 12.0
TREE_CROWN_M = 10.0
#: Grid spacing, distance kept from any building, and margin from the tile edge.
TREE_SPACING_M = 16.0
TREE_CLEARANCE_M = 7.0
TREE_EDGE_MARGIN_M = 40.0


def tile_polygon() -> dict:
    return polygon(LON, LAT, TILE_SIZE_M)


def _frame():
    ring = tile_polygon()["coordinates"][0]
    west, south = ring[0]
    north = ring[2][1]
    mx = M_PER_DEG_LAT * math.cos(math.radians((south + north) / 2))
    return west, south, mx


def to_metres(geom):
    """WGS84 shapely geometry -> the grid's metre frame."""
    import shapely

    west, south, mx = _frame()
    return shapely.transform(
        geom, lambda xy: np.column_stack(((xy[:, 0] - west) * mx,
                                          (xy[:, 1] - south) * M_PER_DEG_LAT)))


def to_lonlat(x: float, y: float):
    west, south, mx = _frame()
    return west + x / mx, south + y / M_PER_DEG_LAT


def rasterise(geoms_m, shape) -> np.ndarray:
    """Boolean grid: True where a cell centre lies inside any of ``geoms_m``."""
    import shapely

    h, w = shape
    union = shapely.union_all([g for g in geoms_m if g is not None and not g.is_empty])
    union = union.intersection(shapely.box(0, 0, w, h))
    if union.is_empty:
        return np.zeros(shape, dtype=bool)
    shapely.prepare(union)
    xs, ys = np.meshgrid(np.arange(w) + 0.5, np.arange(h) + 0.5)
    return shapely.contains_xy(union, xs, ys)


def geoms_from_collection(collection: dict):
    """A GeoJSON FeatureCollection (WGS84) as metre-frame shapely geometries."""
    from shapely.geometry import shape

    return [to_metres(shape(f["geometry"])) for f in collection.get("features", [])
            if f.get("geometry")]


def _shift(mask, dy, dx):
    out = np.zeros_like(mask)
    h, w = mask.shape
    out[max(dy, 0):h + min(dy, 0), max(dx, 0):w + min(dx, 0)] = \
        mask[max(-dy, 0):h + min(-dy, 0), max(-dx, 0):w + min(-dx, 0)]
    return out


def _grow(mask, cells, keep):
    out = mask.copy()
    for _ in range(cells):
        step = out.copy()
        for dy, dx in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            step = keep(step, _shift(out, dy, dx))
        out = step
    return out


def erode(mask, cells):
    return _grow(mask, cells, np.logical_and)


def dilate(mask, cells):
    return _grow(mask, cells, np.logical_or)


def synthetic_trees(buildings_m, water_m, shape):
    """Tree points on open ground in the WEST half of the tile, as (lon, lat).

    Deterministic: a fixed grid, kept where a tree's clearance circle touches no
    building and its point is not in water. The east half stays tree-free, so
    it is the far-away control for the tree run.
    """
    import shapely
    from shapely.geometry import Point

    h, w = shape
    blocked = shapely.union_all(buildings_m)
    shapely.prepare(blocked)
    water = shapely.union_all(water_m) if water_m else shapely.Polygon()
    trees = []
    for y in np.arange(TREE_EDGE_MARGIN_M, h - TREE_EDGE_MARGIN_M, TREE_SPACING_M):
        for x in np.arange(TREE_EDGE_MARGIN_M, w / 2 - TREE_SPACING_M, TREE_SPACING_M):
            p = Point(float(x), float(y))
            if not blocked.intersects(p.buffer(TREE_CLEARANCE_M)) and not water.contains(p):
                trees.append((float(x), float(y)))
    return trees


def tree_layer(points_m):
    """A memory point layer (WGS84) holding the synthetic trees, sized."""
    from qgis.core import QgsFeature, QgsGeometry, QgsPointXY, QgsVectorLayer

    layer = QgsVectorLayer(
        "Point?crs=EPSG:4326&field=height:double&field=diameter_crown:double"
        "&field=leaf_type:string", "tree-synthetic", "memory")
    feats = []
    for x, y in points_m:
        f = QgsFeature(layer.fields())
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(*to_lonlat(x, y))))
        f.setAttributes([TREE_HEIGHT_M, TREE_CROWN_M, "broadleaved"])
        feats.append(f)
    layer.dataProvider().addFeatures(feats)
    layer.updateExtents()
    return layer


def crown_mask(points_m, shape):
    from shapely.geometry import Point

    return rasterise([Point(x, y).buffer(TREE_CROWN_M / 2) for x, y in points_m], shape)


def effect(base, run, mask, *, erode_cells=2, far_cells=30, threshold=0.1):
    """How much ``run`` differs from ``base`` on ``mask``, and far away from it.

    ``mask`` is eroded first, so a cell that the projection could put on either
    side of an edge does not count; "far" is everything more than
    ``far_cells`` metres from the mask. Cells without a value in either run
    (inside buildings) count in neither.
    """
    valid = ~np.isnan(base) & ~np.isnan(run)
    inner = erode(mask, erode_cells) & valid
    far = ~dilate(mask, far_cells) & valid
    delta = run - base

    def _stats(sel):
        if not sel.any():
            return {"cells": 0, "mean": None, "mean_abs": None, "share_moved": None}
        d = delta[sel]
        return {"cells": int(sel.sum()), "mean": round(float(d.mean()), 4),
                "mean_abs": round(float(np.abs(d).mean()), 4),
                "share_moved": round(float((np.abs(d) > threshold).mean()), 4)}

    return {"on_input": _stats(inner), "far_away": _stats(far)}


def save_grid(path: Path, grid, *, label: str):
    """Write a grid as a north-up WGS84 GeoTIFF, placed the way the plugin does."""
    from infrared_city_gis.services.geotiff import generate_geotiff
    from infrared_city_gis.services.sdk_runner import _merged_grid_wgs84_bbox

    bbox = _merged_grid_wgs84_bbox(tile_polygon(), grid.shape)
    generate_geotiff(np.flipud(np.asarray(grid, dtype=np.float32)), bbox, "EPSG:4326",
                     str(path), simulation_type=label)


def save_points(path: Path, points_m):
    feats = [{"type": "Feature", "properties": {"height": TREE_HEIGHT_M,
                                                 "diameter_crown": TREE_CROWN_M},
              "geometry": {"type": "Point", "coordinates": list(to_lonlat(x, y))}}
             for x, y in points_m]
    path.write_text(json.dumps({"type": "FeatureCollection", "features": feats}),
                    encoding="utf-8")
