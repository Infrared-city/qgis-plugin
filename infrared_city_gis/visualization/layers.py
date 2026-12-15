import json
import os
import tempfile
from datetime import datetime
from uuid import uuid4

from qgis.core import (
    Qgis,
    QgsApplication,
    QgsFeature,
    QgsGeometry,
    QgsPointXY,
    QgsProject,
    QgsVectorFileWriter,
    QgsVectorLayer,
)
from qgis.PyQt.QtGui import QColor

from ..exceptions import IncompleteGroundDownload
from ..infrared_logger import logger


def ground_package_path():
    """Where one ground-material fetch is saved: a new GeoPackage per fetch.

    Next to the fetched buildings (``fetch.py``) in the plugin's data folder,
    so both survive a QGIS restart and a saved project finds them again. The
    plugin never deletes them (``utils.helper`` prunes logs only): a saved
    project may load them at any time.
    """
    folder = os.path.join(QgsApplication.qgisSettingsDirPath(), "infrared_city_gis", "data")
    os.makedirs(folder, exist_ok=True)
    stamp = datetime.now().strftime("%Y-%m-%d-%H-%M-%S")

    # The stamp alone is unique only to the SECOND, and the write mode for the
    # second and later materials is CreateOrOverwriteLayer — so two saves
    # landing in the same second would take the same path and the second would
    # replace the first download's tables, in the one folder the plugin
    # promises never to delete from. One QGIS instance cannot do that to itself
    # (the dialog refuses a second download while one runs, and a read takes
    # minutes), but two instances sharing a profile can.
    #
    # The token makes the name unique BY CONSTRUCTION rather than by checking.
    # An `os.path.exists` loop here would be a time-of-check/time-of-use race,
    # not a fix: both instances can see the same name free before either
    # writes. Reserving it with an O_EXCL placeholder does not work either —
    # `_save_material_layer` picks CreateOrOverwriteFile vs
    # CreateOrOverwriteLayer by whether the path exists, so a 0-byte file would
    # send the first material down the append path and into a file that is not
    # a GeoPackage.
    token = uuid4().hex[:8]
    return os.path.join(
        folder, f"infrared_city_ground_materials_{stamp}-{token}.gpkg"
    )


def _save_material_layer(name, collection, gpkg_path):
    """Write one FeatureCollection as table ``name`` of ``gpkg_path``; load it back.

    Read through OGR rather than rebuilt point by point, so polygon holes
    survive (the old in-memory builder kept only each outer ring, which filled
    a courtyard or a pond with the surrounding material) and 2.5D coordinates
    need no special casing. Written 2D MultiPolygon with geometry only: the
    collector derives z and the material stamp itself, and a stray attribute
    would ride along into the payload.

    Returns the loaded, file-backed layer, or None for an empty collection
    (that material is simply absent). Raises ``RuntimeError`` with the reason
    when features were there but could not be read, written or loaded back.
    """
    if not isinstance(collection, dict) or not collection.get("features"):
        return None
    fd, tmp = tempfile.mkstemp(suffix=".geojson")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(collection, fh)
        source = QgsVectorLayer(tmp, name, "ogr")
        if not source.isValid() or source.featureCount() == 0:
            raise RuntimeError("the downloaded features could not be read")
        options = QgsVectorFileWriter.SaveVectorOptions()
        options.driverName = "GPKG"
        options.layerName = name
        options.fileEncoding = "UTF-8"
        options.overrideGeometryType = Qgis.WkbType.MultiPolygon
        options.forceMulti = True
        options.includeZ = False
        options.skipAttributeCreation = True
        options.actionOnExistingFile = (
            QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteLayer
            if os.path.exists(gpkg_path)
            else QgsVectorFileWriter.ActionOnExistingFile.CreateOrOverwriteFile
        )
        error, message = _write_table(source, gpkg_path, options)
        del source  # release the temp file before deleting it (Windows locks it)
        if error != QgsVectorFileWriter.WriterError.NoError:
            raise RuntimeError(f"could not be written ({message or error})")
    finally:
        try:
            os.remove(tmp)
        except OSError as e:
            logger.debug("could not remove the temporary file %s: %s", tmp, e)
    layer = QgsVectorLayer(f"{gpkg_path}|layername={name}", name, "ogr")
    if not layer.isValid():
        raise RuntimeError("was written but could not be loaded back")
    return layer


def _write_table(source, gpkg_path, options):
    """``(error, message)`` of writing *source* as one table (a seam for tests)."""
    error, message, _path, _layer = QgsVectorFileWriter.writeAsVectorFormatV3(
        source, gpkg_path, QgsProject.instance().transformContext(), options,
    )
    return error, message


def display_route_and_points(route, points):
    line_layer = QgsVectorLayer("LineString?crs=EPSG:4326", "route_line", "memory")
    provider = line_layer.dataProvider()
    line_feature = QgsFeature()
    line_feature.setGeometry(
        QgsGeometry.fromPolylineXY([QgsPointXY(x, y) for x, y in route])
    )
    provider.addFeatures([line_feature])
    QgsProject.instance().addMapLayer(line_layer)

    points_layer = QgsVectorLayer("Point?crs=EPSG:4326", "route_points", "memory")
    prov_points = points_layer.dataProvider()
    features = []
    for x, y in points:
        f = QgsFeature()
        f.setGeometry(QgsGeometry.fromPointXY(QgsPointXY(x, y)))
        features.append(f)
    prov_points.addFeatures(features)
    QgsProject.instance().addMapLayer(points_layer)
    logger.info("✅ Polyline and points added to map.")


BUILDINGS_LAYER_NAME = "Infrared City Buildings"


def unique_layer_name(base):
    """*base*, or "*base* 2", "*base* 3"… — the first name no layer has yet.

    Two fetches used to give two layers called "Infrared City Buildings", and
    nothing in the Layers panel or the Run dialog told them apart.
    """
    taken = {layer.name() for layer in QgsProject.instance().mapLayers().values()}
    if base not in taken:
        return base
    n = 2
    while f"{base} {n}" in taken:
        n += 1
    return f"{base} {n}"


def display_geojson(geojson_path):
    layer = QgsVectorLayer(geojson_path, unique_layer_name(BUILDINGS_LAYER_NAME), "ogr")
    if layer.isValid():
        symbol = layer.renderer().symbol()
        symbol.setColor(QColor("#555555"))
        symbol.symbolLayer(0).setStrokeColor(QColor("black"))
        symbol.symbolLayer(0).setStrokeWidth(0.5)
        QgsProject.instance().addMapLayer(layer)
        logger.info("Layer loaded successfully: %r", layer.name())
    else:
        logger.error("Layer could not be loaded")


def display_ground_materials(ground_materials):
    """Save one editable ``ground-<material>`` layer per material, and add them.

    All layers of one fetch go into one GeoPackage in the plugin's data folder
    (:func:`ground_package_path`), so they are files, not QGIS scratch layers:
    they survive a restart, a saved project reopens them, and edits are written
    straight back to the file.

    ``ground_materials`` is the SDK's ``AreaGroundMaterials.layers`` mapping
    (``{material_name: FeatureCollection}``). Layer names follow the
    ``ground-*`` convention the simulation dialog collects by, and colors come
    from the materials registry (with hardcoded fallbacks). Materials are
    keyed by whatever the server returned — the old hardcoded list looked up a
    "grass" key the server never emits (the material is "vegetation"), which
    is why this helper previously produced no green layer.

    Returns ``{layer_name: feature_count}`` for the layers created — keyed
    by the actual (possibly numbered) layer name so repeated fetches report
    ``ground-asphalt-2`` etc. in summaries. When any material fails to save,
    the others are still added and :class:`IncompleteGroundDownload` is
    raised, so the download cannot be shown as complete.
    """
    from ..services.ground_materials import (
        GROUND_LAYER_PREFIX,
        material_color,
        material_opacity,
    )

    logger.info("Displaying ground material layers")
    # Number repeated fetches (ground-asphalt, ground-asphalt-2, …) so the
    # user can tell downloads over different areas apart. The simulation
    # dialog strips the trailing -N when resolving the material.
    existing = {
        ly.name().strip().lower()
        for ly in QgsProject.instance().mapLayers().values()
    }
    created: dict = {}
    failed: dict = {}
    gpkg_path = ground_package_path()
    for material, collection in sorted((ground_materials or {}).items()):
        base = f"{GROUND_LAYER_PREFIX}{material}"
        name = base
        n = 2
        while name.lower() in existing:
            name = f"{base}-{n}"
            n += 1
        existing.add(name.lower())
        try:
            layer = _save_material_layer(name, collection, gpkg_path)
        except Exception as e:
            logger.error("%s: not saved to %s: %s", name, gpkg_path, e, exc_info=True)
            failed[name] = str(e)
            continue
        if layer is not None:
            try:
                layer.renderer().symbol().setColor(QColor(*material_color(material)))
            except Exception as e:
                # Styling is cosmetic — a layer with default symbology still works.
                logger.debug("could not set the symbol color on %r: %s", name, e)
            # Styling comes from the materials registry (diffuseColor +
            # opacity), scaled by a 0.55 display factor: the asphalt layer
            # carries a bbox-covering background polygon (the server's
            # gap-fill default, near-black per its registry diffuseColor)
            # that would otherwise paint a solid box over the whole map.
            layer.setOpacity(0.55 * material_opacity(material))
            layer.triggerRepaint()
            logger.info(
                "Ground material layer created: %s (%d features)",
                name, layer.featureCount(),
            )
            QgsProject.instance().addMapLayer(layer)
            created[name] = layer.featureCount()
    if created:
        logger.info("Ground materials saved to %s", gpkg_path)
    if failed:
        raise IncompleteGroundDownload(created, failed, gpkg_path)
    if not created:
        logger.warning("No ground material layers were created (no features in response)")
    return created


def deselect_all():
    """Remove selection from all vector layers in the current QGIS project."""
    for layer in QgsProject.instance().mapLayers().values():
        if isinstance(layer, QgsVectorLayer):
            layer.removeSelection()
