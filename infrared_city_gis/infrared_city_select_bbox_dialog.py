import os
from datetime import datetime

from qgis.core import (
    Qgis,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsProject,
    QgsRectangle,
)
from qgis.gui import QgsMapToolEmitPoint
from qgis.PyQt import QtWidgets, uic
from qgis.PyQt.QtWidgets import QLabel, QPushButton, QVBoxLayout
from qgis.utils import iface

from .infrared_logger import logger
from .services import single_tile_selection
from .services.geometry import get_bbox

FORM_CLASS, _ = uic.loadUiType(os.path.join(
    os.path.dirname(__file__), 'infrared_city_select_bbox_dialog.ui'))


class InfraredCitySelectBBoxDialog(QtWidgets.QDialog, FORM_CLASS):
    def __init__(self, parent=None):
        super().__init__(parent)
        try:
            self.setupUi(self)
        except Exception:
            self.setWindowTitle("Select bbox by center")
            layout = QVBoxLayout()
            self.info_label = QLabel("Click the button, then pick a center on the map to select a 512×512 m bbox")
            layout.addWidget(self.info_label)
            self.btn_select = QPushButton("Select bbox by center")
            layout.addWidget(self.btn_select)
            self.setLayout(layout)

        self.map_tool = None
        self.prev_map_tool = None

        try:
            btn = getattr(self, "btnSelect", None) or getattr(self, "btn_select", None) or getattr(self, "pushButton", None) or self.btn_select
            btn.clicked.connect(self.on_select_clicked)
        except Exception:
            self.btn_select.clicked.connect(self.on_select_clicked)

        self.geojson_path = None
        self.dotbim_path = None
        self.bbox = None
        self.crs = None
        self.date_now = datetime.now().strftime('%Y-%m-%d_%H-%M-%S')

    def on_select_clicked(self):
        canvas = iface.mapCanvas()
        self.prev_map_tool = canvas.mapTool()
        self.map_tool = QgsMapToolEmitPoint(canvas)
        self.map_tool.canvasClicked.connect(self._on_map_clicked)
        canvas.setMapTool(self.map_tool)
        iface.messageBar().pushMessage("InfraredCity", "Click on the map to choose bbox center.", level=Qgis.Info)

    def _on_map_clicked(self, point, button):
        logger.info("Map clicked at: %.6f, %.6f", point.x(), point.y())

        try:
            # --- Restore map tool ---
            try:
                canvas = iface.mapCanvas()
                if self.map_tool:
                    try:
                        self.map_tool.canvasClicked.disconnect(self._on_map_clicked)
                    except Exception as e:
                        # Qt raises when the signal was never connected — that is
                        # the normal case on a second close, not a failure.
                        logger.debug("canvasClicked was not connected: %s", e)
                if self.prev_map_tool:
                    canvas.setMapTool(self.prev_map_tool)
                else:
                    canvas.unsetMapTool(self.map_tool)
            except Exception as e:
                logger.warning("Failed to restore map tool: %s", e)

            # --- Transform click to WGS84 ---
            project_crs = QgsProject.instance().crs()
            wgs84 = QgsCoordinateReferenceSystem("EPSG:4326")
            transform_to_wgs84 = QgsCoordinateTransform(project_crs, wgs84, QgsProject.instance())

            try:
                lonlat = transform_to_wgs84.transform(point)
            except Exception as e:
                logger.error("Transform to WGS84 failed: %s", e, exc_info=True)
                iface.messageBar().pushMessage(
                    "InfraredCity",
                    "Could not convert the clicked point to WGS84 — check that "
                    "the project has a valid coordinate reference system.",
                    f"Details: {e}",
                    level=Qgis.Critical,
                )
                return

            center_lon, center_lat = lonlat.x(), lonlat.y()
            logger.info("Center (WGS84): %.6f, %.6f", center_lon, center_lat)

            # --- Compute bbox (in WGS84) ---
            try:
                xmin, ymin, xmax, ymax = get_bbox(center_lon, center_lat, 512)
                bbox_rect_wgs84 = QgsRectangle(xmin, ymin, xmax, ymax)
            except Exception as e:
                logger.error("get_bbox failed: %s", e, exc_info=True)
                iface.messageBar().pushMessage(
                    "InfraredCity",
                    "Could not build a 512×512 m tile around the clicked point.",
                    f"Details: {e}",
                    level=Qgis.Critical,
                )
                return

            # --- Arm single-tile mode with this 512×512 m box.
            #
            # The BOX is what is stored, and the map shows it on a layer of its
            # own (services/tile_box_layer), whatever layer is active. Which
            # layer holds the buildings is chosen in the Run dialog, which also
            # refuses a tile with no buildings layer under it.
            w = bbox_rect_wgs84.xMinimum()
            s = bbox_rect_wgs84.yMinimum()
            e = bbox_rect_wgs84.xMaximum()
            n = bbox_rect_wgs84.yMaximum()
            polygon = {
                "type": "Polygon",
                "coordinates": [[[w, s], [e, s], [e, n], [w, n], [w, s]]],
            }
            single_tile_selection.set_selection(
                polygon=polygon,
                center_lon=center_lon,
                center_lat=center_lat,
                bbox=(w, s, e, n),
                crs="EPSG:4326",
            )
            self.bbox = (w, s, e, n)
            self.crs = "EPSG:4326"
            iface.messageBar().pushMessage(
                "InfraredCity",
                "512×512 m tile selected — it is drawn on the "
                "'Selected tile (512 m)' layer. Open 'Run simulation' to run it.",
                level=Qgis.Info,
                duration=8,
            )

        except Exception as e:
            logger.error("Failed to select features: %s", e, exc_info=True)
            # Without a notice the click just does nothing visible.
            iface.messageBar().pushMessage(
                "InfraredCity",
                "Selecting the tile failed — please click on the map again.",
                f"Details: {e}",
                level=Qgis.Critical,
            )
            return

        self.accept()

    def closeEvent(self, event):
        try:
            if self.map_tool:
                try:
                    self.map_tool.canvasClicked.disconnect(self._on_map_clicked)
                except Exception as e:
                    # Not connected — normal when the dialog closes twice.
                    logger.debug("canvasClicked was not connected: %s", e)
            if self.prev_map_tool:
                iface.mapCanvas().setMapTool(self.prev_map_tool)
        except Exception as e:
            logger.error("Failed to restore map tool: %s", e, exc_info=True)

        super().closeEvent(event)
