# -*- coding: utf-8 -*-
"""
/***************************************************************************
 InfraredCityFetchGroundMaterialsDialog
                                 A QGIS plugin
        copyright            : (C) 2026 by infrared.city
        email                : connectors@infrared.city
 ***************************************************************************/

 Download ground-material layers (asphalt, concrete, vegetation, soil, water)
 for the current building-layer selection and add them to the project as
 editable ``ground-<material>`` vector layers. Buildings are not downloaded
 here — they have their own download dialog.

 Flow mirrors the Run Simulation dialog's selection handling: the selection
 polygon comes from ``create_wgs84_geojson_polygon_from_selection`` and is
 previewed with ``client.preview_area`` so the user sees the tile count
 before committing; areas over the tile cap are rejected with a
 "select a smaller area" message (the SDK enforces the same 100-tile limit
 internally, so the two can never disagree).
"""

from qgis.PyQt import QtWidgets
from qgis.PyQt.QtCore import QElapsedTimer, QTimer
from qgis.PyQt.QtWidgets import (
    QDialogButtonBox,
    QLabel,
    QMessageBox,
    QVBoxLayout,
)

from .exceptions import IncompleteGroundDownload
from .infrared_logger import logger
from .services import single_tile_selection
from .services.ground_extent import ground_context_margin_m
from .services.ground_material_reader import GroundMaterialReader, read_in_progress
from .services.polygon_from_selection import (
    active_layer_note,
    create_wgs84_geojson_polygon_from_selection,
)
from .services.secret_manager import get_api_key
from .services.user_errors import show_error_dialog
from .utils.client_identity import make_client
from .visualization.layers import display_ground_materials

# Same cap as the Run Simulation dialog — and the SDK's own
# MAX_NON_EMPTY_TILES, so the plugin-side gate always fires first.
_MAX_TILES = 100

#: How far past the selection the download reaches, for the dialog text — the
#: tile's own read distance PLUS how far outside the selection a tile centre
#: can sit. The tile count and the cap above stay on the user's OWN selection:
#: that is the size of the simulation, and the context band is not theirs to
#: budget for.
_CONTEXT_M = ground_context_margin_m()


class InfraredCityFetchGroundMaterialsDialog(QtWidgets.QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Download Ground Materials")
        self.setMinimumSize(460, 220)

        self.polygon = None
        self.tile_count = None
        self.is_single_tile = False
        # Live read state. `_reader` doubles as "a read is in flight".
        self._reader = None
        self._chunks = None
        self._elapsed = QElapsedTimer()
        self._ticker = QTimer(self)
        self._ticker.timeout.connect(self._tick)
        self.created_layers = {}
        self._init_ok = False

        layout = QVBoxLayout(self)
        self.info_label = QLabel("")
        self.info_label.setWordWrap(True)
        layout.addWidget(self.info_label)

        self.status_label = QLabel("")
        self.status_label.setWordWrap(True)
        self.status_label.setStyleSheet("color: #555;")
        layout.addWidget(self.status_label)

        self.button_box = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.button_box.button(QDialogButtonBox.StandardButton.Ok).setText("Download")
        self.button_box.accepted.connect(self.accept)
        self.button_box.rejected.connect(self.reject)
        layout.addWidget(self.button_box)

        self._prepare()

    # ------------------------------------------------------------------

    def _set_fetch_enabled(self, enabled: bool):
        self.button_box.button(QDialogButtonBox.StandardButton.Ok).setEnabled(enabled)

    def _prepare(self):
        """Validate API key + selection and preview the tile count."""
        self.api_key = get_api_key()
        if not self.api_key:
            logger.warning("Ground materials fetch refused: no API key saved")
            QMessageBox.warning(
                self, "No API Key",
                "Downloading ground materials requires an Infrared City API key.\n"
                "Please save your API key first (Save API Key).",
            )
            return

        # An armed tile takes precedence, and the fetch reads its BOX — the
        # same polygon the simulation will run on, so the materials cover
        # exactly that ground. A fetch never disarms: it is preparation for a
        # run on this tile, and ending the mode here would make the user
        # re-pick to use what they just fetched.
        _armed = single_tile_selection.current()
        self.is_single_tile = _armed is not None
        if self.is_single_tile:
            self.polygon = _armed.polygon
            self.tile_count = 1
        else:
            selection = create_wgs84_geojson_polygon_from_selection()
            if selection is None:
                # `note` is empty when the active layer really is a vector
                # layer with nothing selected. It is not empty when the
                # active layer cannot hold a selection at all — the result
                # raster of the last run, say, which QGIS made current when
                # it was added. Without naming that, "select a building area
                # first" reads as a lie: the user HAS a selection, just not
                # on the layer the plugin is looking at.
                note = active_layer_note()
                logger.info(
                    "Ground materials fetch refused: no selection%s",
                    f" — {note}" if note else "",
                )
                text = (
                    "Please select a building area first — select features on "
                    "your building layer, then reopen this dialog."
                )
                if note:
                    text = f"{text}\n\n{note}"
                QMessageBox.warning(self, "No selection", text)
                return
            self.polygon = selection
            try:
                client = make_client(self.api_key)
                preview = client.preview_area(self.polygon)
                self.tile_count = preview.tile_count
            except Exception as e:
                logger.exception("Ground materials: preview_area failed: %s", e)
                show_error_dialog(self, "Computing the selection area", e)
                return

        logger.info("Ground materials fetch: selection = %d tile(s)", self.tile_count)
        if self.tile_count > _MAX_TILES:
            self.info_label.setText(
                f"The selected area is too large (~{self.tile_count} tiles, "
                f"the maximum is {_MAX_TILES}). "
                f"Please select a smaller area and reopen this dialog."
            )
            self._set_fetch_enabled(False)
            self._init_ok = True
            return

        # Name the SOURCE of the area, not just its size. A forgotten tile
        # pick used to show a bare "Selected area: 1 tile" while the user was
        # looking at a far larger building selection, and nothing on screen
        # explained the gap.
        if self.is_single_tile:
            area_line = (
                "Selected area: the 512 x 512 m tile you picked "
                "('Select tile' is pressed in the toolbar).\n"
                "Release that button to use your QGIS feature selection "
                "instead."
            )
        else:
            area_line = (
                f"Selected area: {self.tile_count} tile"
                f"{'s' if self.tile_count != 1 else ''}, from your QGIS "
                f"feature selection."
            )

        self.info_label.setText(
            f"{area_line}\n\n"
            f"Downloading adds one editable 'ground-<material>' layer per "
            f"surface type (asphalt, concrete, vegetation, soil, water). "
            f"Note: 'ground-vegetation' is green surfaces (grass, "
            f"parks) — trees are separate 'tree-*' point layers.\n\n"
            f"The layers will cover about {_CONTEXT_M:.0f} m MORE than your "
            f"selection on every side: a simulation reads ground that far "
            f"around each tile, and without it the tiles at the edge of your "
            f"area run on default asphalt. That also makes the download "
            f"bigger than the selection alone — it reads Overture map data "
            f"and can take a few minutes on a slow connection."
        )
        self._init_ok = True

    # ------------------------------------------------------------------

    def accept(self):
        """Start the read on a worker thread and keep the dialog responsive.

        The read is one blocking SDK call that moves far more data than it
        returns, so it used to lock the whole application for as long as it ran
        — minutes on a slow link, with nothing on screen moving and no way to
        close the dialog. It now runs off the UI thread, so the dialog stays
        alive, reports elapsed time and can be closed. This dialog is modal,
        though, so QGIS itself is still out of reach until it is closed.
        """
        if self.polygon is None or self.tile_count is None:
            return
        if self._reader is not None:
            return  # already running; the button is disabled, but be certain
        if read_in_progress():
            # One left running by an earlier, closed dialog. It cannot be
            # stopped, and a second download beside it only slows both (#47).
            logger.info("Ground materials fetch refused: an earlier read is still running")
            QMessageBox.information(
                self, "Previous Download Still Running",
                "A ground-materials download you started earlier is still "
                "downloading in the background and cannot be stopped. Please "
                "wait a few minutes for it to finish, then try again.",
            )
            return

        self._set_fetch_enabled(False)
        self._elapsed.start()
        self._chunks = None
        self._tick()
        self._ticker.start(1000)

        # Deliberately UNPARENTED. Qt deletes a child with its parent, and the
        # worker thread outlives this dialog whenever the user closes it
        # mid-read — a deleted QObject with a running QThread behind it takes
        # QGIS down. `_ACTIVE_READERS` owns it instead, until it retires itself.
        self._reader = GroundMaterialReader(self.api_key, self.polygon)
        self._reader.chunk_done.connect(self._on_chunk_done)
        self._reader.finished.connect(self._on_read_finished)
        self._reader.failed.connect(self._on_read_failed)
        self._reader.start()

    # -- progress -------------------------------------------------------

    def _tick(self):
        """Elapsed time, once a second.

        The honest progress signal here: the SDK reports once per read CHUNK,
        and a site this size is ONE chunk, so a percentage would sit at zero
        for the whole run. A clock at least shows the plugin is alive.
        """
        seconds = int(self._elapsed.elapsed() / 1000)
        chunks = f" · chunk {self._chunks[0]}/{self._chunks[1]}" if self._chunks else ""
        self.status_label.setText(
            f"Reading ground materials from Overture… "
            f"{seconds // 60}:{seconds % 60:02d}{chunks}\n"
            f"This moves a lot of data and can take a few minutes on a slow "
            f"connection."
        )

    def _on_chunk_done(self, completed, total):
        self._chunks = (completed, total)
        self._tick()

    def _stop_progress(self):
        self._ticker.stop()
        self._reader = None
        self.status_label.setText("")

    # -- outcomes -------------------------------------------------------

    def _on_read_failed(self, message, user_error):
        # The reader already logged the traceback and classified the failure:
        # a timeout is about the connection (this read sends no API key at
        # all), a missing component is about the install, not the network.
        self._stop_progress()
        self._set_fetch_enabled(True)
        QMessageBox.critical(
            self, user_error.title, user_error.message("Downloading ground materials"),
        )

    def _on_read_finished(self, area_gm):
        self._stop_progress()

        if not area_gm.layers:
            self._set_fetch_enabled(True)
            QMessageBox.information(
                self, "No Ground Materials",
                "No ground material data was found for the selected area.",
            )
            return

        try:
            self.created_layers = display_ground_materials(area_gm.layers)
        except IncompleteGroundDownload as e:
            # The saved layers are in the project; the missing ones would run
            # as the default surface. Say so, and stay open for a retry.
            self.created_layers = e.created
            self._set_fetch_enabled(True)
            saved = ", ".join(sorted(e.created)) or "none"
            missing = "\n".join(f"• {name}: {why}" for name, why in sorted(e.failed.items()))
            QMessageBox.warning(
                self, "Download Incomplete",
                f"These ground material layers could not be saved:\n{missing}\n\n"
                f"Saved and added: {saved}.\n\n"
                "A simulation would treat the missing surfaces as the default "
                "material. Check the free disk space, then press Download to "
                "try again.",
            )
            return
        summary = ", ".join(
            f"{name}: {count}" for name, count in sorted(self.created_layers.items())
        )
        logger.info(
            "Ground materials fetched: %d features across %d layer(s) (%s)",
            area_gm.total_features, len(self.created_layers), summary,
        )
        QMessageBox.information(
            self, "Ground Materials Added",
            f"Added {len(self.created_layers)} ground material layer(s):\n\n"
            f"{summary}\n\n"
            "You can edit these layers before running a simulation.",
        )
        super().accept()

    def reject(self):
        """Closing mid-read gives up on the result, not on the download.

        The SDK cannot interrupt a read in flight, so the thread runs itself
        out in the background rather than being abandoned — dropping a live
        QThread takes QGIS with it.
        """
        if self._reader is not None:
            self._reader.detach()
            self._ticker.stop()
            self._reader = None
        super().reject()
