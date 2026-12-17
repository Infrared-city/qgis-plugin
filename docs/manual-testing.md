# Manual Testing Guide

A structured checklist for manually testing the **Infrared City GIS** QGIS
plugin against a running backend. Covers every function reachable from the
plugin's toolbar dialogs. Work top to bottom — later sections assume an API
key is set and building geometry exists.

> This is a **manual / exploratory** guide (there is no automated UI test).
> Tick each ☐ as you go; note the plugin version (`metadata.txt`) and QGIS
> version in your test report.

## Prerequisites

- **QGIS 3.44 – 3.x** with the plugin installed (from ZIP or the repo folder). This is the range `metadata.txt` declares (`qgisMaximumVersion=3.99`), and the Plugin Manager offers the plugin on that promise alone — so this round is the release gate.
- **QGIS 4.x** as well, whenever you can. The plugin's Qt6 support is finished and maintained, and this round is what lets the declared cap go back up once infrared-sdk-installer works on QGIS 4.x Windows. Until then a failure here is a bug to file, not a release blocker. Note the dependency install itself is the known broken step on Windows.
- An Infrared City API key with an active subscription.
- Test data:
  - A **building** layer or coordinates to download one.
  - A **tree** layer — use [`examples/osm-trees-sample.geojson`](examples/osm-trees-sample.geojson) (rename the loaded layer to contain `tree-`), or a real OSM export.
- Network access to `api.infrared.city`.

## Toolbar reference

The plugin adds these actions (left to right):

| # | Action | Opens |
|---|--------|-------|
| 1 | Save API Key | Auth dialog |
| 2 | Download building geometry | Download building geometry dialog |
| 3 | Download ground materials | Ground-materials download dialog |
| 4 | Select tile | Toggle: arms one 512 × 512 m tile; the next run is one job (§3) |
| 5 | Tree catalog | Tree-catalog dialog |
| 6 | Run simulation | Run-simulation dialog |

---

## 1. API key

- ☐ **Save a valid key** — Save API Key → paste key → save. Expect "verified and saved" success message, dialog closes, all toolbar icons enabled.
- ☐ **Change the key** — reopen Save API Key, paste a different valid key, save. Expect the new key to take effect (subsequent downloads/simulations use it). The registries are not re-fetched — they refresh at plugin start and need no key.
- ☐ **Invalid key** — save a bogus key (the API answers 401). Expect a rejection dialog referencing connectors@infrared.city, the key is NOT saved, and (if no valid key was stored before) the other toolbar icons stay greyed out.
- ☐ **Trial-plan key** — save a valid Trial-plan key. Expect the plain "verified and saved" success box (the key check answers 200 for any valid key) and all toolbar icons enabled. Restart QGIS: the toolbar stays enabled.
- ☐ **403 from the key check** — expect "API Key Not Saved (403)", the key is NOT saved, and a previously saved key still works (toolbar enabled, also after a restart). Hard to trigger on demand; check it only if you can get such a response.
- ☐ **Captive portal / proxy** — behind a captive portal or proxy that returns its own page or JSON (e.g. `{"message": "Blocked by policy"}`) instead of the API's answer. A proxy 403 shows "API Key Not Saved (403)"; a proxy 200 or any other page shows "Could Not Verify". Either way the key is NOT saved and the existing one is kept; the page's markup is never shown as the reason.
- ☐ **No key** — with no key saved, all toolbar icons except Save API Key are greyed out.
- ☐ **Offline save** — disconnect network, save a plausible key. Expect a "Could Not Verify" / NOT saved warning distinct from the invalid-key rejection; the key is not stored. A 5xx or a timeout behaves the same.
- ☐ **Startup with revoked saved key** — a bad stored key can no longer be *saved* (save validates first); it arises when a key is revoked/expires *after* saving, and only a 401 from the API locks the plugin. Setup: save a valid key, then revoke that key (delete it in the infrared.city dashboard) — or overwrite it unvalidated from the QGIS Python console: `QSettings().setValue("infrared_city/api_key", "bogus")`. Restart QGIS. Expect a message-bar warning, icons greyed out except Save API Key, and a hover tooltip on the greyed icons explaining a valid key is required.
- ☐ **Startup offline with good saved key** — restart QGIS with a valid key stored but no network. Expect icons to stay ENABLED (an outage must not lock the plugin); calls fail later with connection errors.

## 2. Download building geometry

- ☐ **Download by coordinates** — Download building geometry → enter coordinates → OK. Expect a buildings layer loaded over a ~1 km × 1 km area, with heights.
- ☐ **Empty area** — download over an area with no buildings. Expect a clear "nothing found" message (after the single-request + tile-fallback attempts), not a crash.
- ☐ **Rendering** — the buildings layer is styled and visible on the map.

## 3. Select tile (single-tile mode)

The toolbar button is a **toggle**. Pressed means a 512×512 m box is armed and
the next run is ONE job (~10 tokens) instead of the four the area tiler would
charge. Only the user ends the mode (the toggle, or deleting or unticking the box layer) — plus one safety exception, a changed API key; a run or a ground-material download does not.

- ☐ **Pick a tile** — Select tile → click on the map, with any layer active (a ground-material layer, a raster). Expect a dashed lemon-yellow box on a **Selected tile (512 m)** layer at the top of the panel **and the toolbar button pressed**.
- ☐ **A second pick replaces the box** — pick again elsewhere. Expect one box layer, at the new place.
- ☐ **Cancelling leaves it off** — press Select tile, close the dialog without picking. Expect the button released.
- ☐ **Run Simulation reads 1 tile** — with the button pressed, expect the title **1 tile · ~10 tokens**. This is the regression to watch: it must not say 4 or 9. The run is the picked BOX, not the hull of the highlighted buildings, which extends past it.
- ☐ **Download ground materials keeps the mode** — download with the button pressed, then reopen Run Simulation. Expect it **still** armed, so you can run on the materials you just downloaded without re-picking.
- ☐ **A run keeps the tile** — submit a simulation. Expect the yellow box **and** the pressed button to stay; reopening Run Simulation still reads **1 tile · ~10 tokens**, so a second analysis runs on the same tile without re-picking.
- ☐ **Re-saving the same API key keeps the tile** — save the same key again with a tile armed. Expect the box and the pressed button to stay.
- ☐ **Release returns to area mode** — click the pressed button. Expect a message-bar confirmation, the box layer removed, and the button released.
- ☐ **Release does not re-open the pick dialog** — clicking a pressed button only releases.
- ☐ **Deleting the box disarms** — with the button pressed, remove the *Selected tile (512 m)* layer from the panel. Expect the button released, and Run Simulation back in area mode.
- ☐ **Hiding the box disarms** — untick the *Selected tile (512 m)* layer in the panel (also after dragging it into a group, or by unticking that group). Expect the layer gone, the button released, and Run Simulation back in area mode: a hidden box must not keep steering runs.
- ☐ **The box cannot be edited** — select the *Selected tile (512 m)* layer and try Toggle Editing. Expect it to refuse (read-only layer): the run uses the stored tile, so the outline must not move.
- ☐ **Released while Run is open** — not testable by hand: the Run dialog is modal, so the Layers panel cannot be used while it is open. `tests/test_single_tile_submit.py` covers it (box removed, hidden, or hidden and shown again during preparation, a re-pick, Cancel): no job is submitted. By hand, check only that a normal tile run still submits.
- ☐ **A different API key releases it** — save a different (valid) key with a tile armed. Expect the box gone, the button released, and a message that the tile was cleared: a tile picked under one account must not carry into runs billed to another.

## 4. Download ground materials

- ☐ **Requires a building selection** — release the **Select tile** toolbar button first (an armed tile takes precedence over the feature selection, and then the dialog does not ask for one), click your building layer in the Layers panel, and with nothing selected open Download ground materials. Expect *"Please select a building area first"*.
- ☐ **Active layer that cannot hold a selection** — click a result raster (or any non-vector layer) in the Layers panel, then open Download ground materials. Expect the same message plus a line naming that layer, **not** a QGIS Python error box. Worth doing right after a simulation: QGIS makes the result raster the active layer when it is added.
- ☐ **Tile-count preview** — select building features, open the dialog. Expect the selection size shown in tiles.
- ☐ **>100 tiles rejected** — select a large area (> 100 tiles). Expect a "select a smaller area" message and the download **blocked**.
- ☐ **Download succeeds** — select a reasonable area → Download. Expect one editable `ground-<material>` layer **per material** (asphalt, concrete, vegetation, soil, water — no building layer; buildings come from the Download building geometry dialog), added to the project.
- ☐ **The layers are BIGGER than the selection, on purpose** — the dialog says the layers will cover about **800 m more** than your selection, and they do: zoom out and check a `ground-*` layer's extent against the selection on all four sides, **corners included**. 800 m = 544 m (how far a tile reads ground beyond its centre) + 256 m (how far outside the selection a tile centre can sit). It is not cosmetic: where that band is missing the server composes its default asphalt and the edge of the result comes out as if the surfaces had been ignored (#55, and the ground/edges entry in `battle-scars.md`). It also means the download reads several times the selection's area and takes correspondingly longer.
- ☐ **Result dialog** — a summary lists the created layers **by layer name** with feature counts.
- ☐ **Repeated download numbers layers** — download again (different/overlapping area). Expect `ground-asphalt-2`, etc. — no overwrite, both sets present.
- ☐ **No data** — download over an area with no ground-material data. Expect *"No ground material data was found"*, not a crash.
- ☐ **Editable and saved to disk** — the `ground-*` layers have no "Temporary scratch layer only!" icon, their source is `…/infrared_city_gis/data/infrared_city_ground_materials_<date-time>.gpkg`, and an edit (move a vertex, save) is kept after a QGIS restart and reopening the project.
- ☐ **Downloads are never auto-deleted** — the files in `…/infrared_city_gis/data/` (buildings GeoJSON, ground-material GeoPackages) stay after a restart, however old; only the plugin's logs are pruned (30 days).
- ☐ **Nothing dropped** — the result dialog's per-layer counts match the download (no "unreadable coordinates" warning in the plugin log), and a polygon with a hole (e.g. a courtyard) keeps it.

- ☐ **The dialog stays alive during the read** — start a download and watch: the clock keeps ticking and the window repaints. It must be possible to close the dialog mid-read. (The dialog is modal, so QGIS itself is out of reach until it closes — what is being checked is that nothing is frozen, not that you can work meanwhile.)
- ☐ **The status line counts up** — expect `Reading ground materials from Overture… m:ss`, ticking once a second, with a note that it can take minutes on a slow connection.
- ☐ **A timeout says what to do** — if the read times out (limit: 5 min per read, 10 min in total), expect a "Download Timed Out" dialog naming the connection, NOT the API key (this read sends no key).
- ☐ **A failed download is named** — block `overturemaps-us-west-2.s3.us-west-2.amazonaws.com` (hosts file or firewall) and download. Expect *Ground Materials Could Not Be Read* with "No tokens were charged" and a proxy/firewall hint — NOT *Unexpected Error*, and NOT an API-key message.
- ☐ **Closing mid-read is safe** — close the dialog while a read is running. Expect no crash and no result appearing later; the download finishes in the background and its result is dropped (it cannot be cancelled).
- ☐ **A second download waits for the first** — close the dialog mid-read, reopen it and press Download straight away. Expect *Previous Download Still Running* and no second download. Once the first read has finished, a download works again.
- ☐ **QGIS quits cleanly after a download** — this is the one that keeps coming back (SIGSEGV in Arrow's AWS cleanup, 2026-09-29 and again 2026-10-16). Do a real ground-material download, then **quit QGIS normally** and check the OS did not report a crash. Then open the plugin log for that session and confirm it contains `Arrow S3 finalization hooked to aboutToQuit` (from startup) and an `aboutToQuit: …` line (from the quit) — the hook silently not running is exactly how this bug hid before. Reads go over HTTPS on every platform now, so `S3FileSystem` should never be constructed; a log line mentioning S3 transport is itself a finding.
- ☐ **After a plugin reload** — reload the plugin (Plugin Reloader), then download and quit again. The startup log line may read *"could not hook Arrow S3 finalization: connection is not unique"* — that is the **success** case on a reload (the hook from the first load is still connected), not a failure.

## 5. Run simulation

- ☐ **No selection** — with nothing selected and no tile picked, open Run Simulation. Expect a *No Selection* notice saying what to select, and no error traceback in the plugin log.

### 5a. Single tile

- ☐ Arm a tile with **Select tile**, then Run Simulation. Expect the title to read **1 tile · ~10 tokens**, and no area tiling.
- ☐ Run it through: expect a result raster loaded and styled.


### 5b. Area (multiple tiles)

- ☐ Without a tile pick, select an area, Run Simulation. Expect a tile-count preview and a multi-tile area run.
- ☐ Run it through: expect the merged result raster.

### 5c. Area too large

- ☐ Select an area **> 100 tiles**. Expect a clear error / "select a smaller area" and the run **blocked** (same 100-tile cap as the ground-material download).

### 5c2. Buildings layer

- ☐ **Only buildings layers with features here** — download buildings twice, the second time ~2 km away. Expect the layers named *Infrared City Buildings* and *Infrared City Buildings 2*. Pick a tile on the first; the dropdown lists only *Infrared City Buildings — N in area*, not the far one. A `ground-*` layer is never listed.
- ☐ **Same name, told apart** — rename both layers to the same name and download over the same area. Expect two entries with different counts. Then duplicate one layer (Duplicate Layer, same name and count): expect the two entries to still differ, by source (`· temporary layer (1)` / `(2)`, or the file name).
- ☐ **None qualifies** — pick a tile where no layer named like buildings has features (or rename your buildings layer to `footprints`). Expect an empty dropdown, **Run disabled**, and a red note listing the three conditions and what each layer lacks (e.g. *'footprints': 663 features here, but no "building" in its name*).
- ☐ **Remote layer not read** — with no qualifying layer, add a WFS or PostGIS polygon layer without "building" in its name (Layer → Add WFS Layer…). Open Run simulation: the red note names it as *remote, not counted*, and the dialog opens without waiting on the server.
- ☐ **Footprints drawn clockwise** — save the downloaded buildings as an ESRI Shapefile (Export → Save Features As…, which writes outer rings clockwise), rename the copy to `buildings_shp`, and run a single-tile UTCI with it. Expect values between the buildings, not only on the streets, and the same picture as with the original layer (INF-1362: shapefile-order footprints used to go out inside out).
- ☐ **Estimated heights warning** — choose the downloaded *Infrared City Buildings*: expect no height warning. Then open its attribute table, empty `height` on one building in the run area, and choose it again. Expect an orange note "Heights: 1 of N buildings in or within 100 m of the run area have no usable value in `height` …" that says to fill it. Undo, and empty `height` on a building just outside the tile instead (under 100 m away): the warning still shows, since the run sends that building too. Delete the `height` field: the note says the layer has no height field and lists `height`, `building_height`, `building:levels` (INF-1365).
- ☐ **Low buildings left out** — set `height` to `0.3` on one building in the run area and choose the layer again. Expect the orange note to say *1 feature is lower than 0.5 m and left out of the run*, and that building not counted among the buildings.
- ☐ **Block layer warning** — with a parcel or block layer named like buildings (`buildings_blocks`), choose it. Expect the note to warn that the coverage is more than buildings usually cover (above 60%). Switch back and run: the log line `collect_qgis_area_buildings: layer='…'` names the chosen layer, and the result has values on open ground between buildings, not only on the streets.
- ☐ Area mode: select buildings on a buildings layer, open Run Simulation. Expect that layer preselected.

### 5d. Analysis-type option visibility (important)

Change the **analysis type** and confirm the **Tree layer** and **Ground
materials** sections appear/hide per this matrix. Also confirm the **weather /
Upload EPW** control shows only on weather-based analyses.

The matrix mirrors what the backend models actually consume (lambda-models):
wind models do no vegetation meshing and read no materials; only UTCI/TCS
use ground materials — the solar/daylight family and SVF accept but ignore
them.

| Analysis type | Tree option | Ground materials | Weather / EPW |
|---|:--:|:--:|:--:|
| Wind Speed | ✗ | ✗ | ✗ |
| Pedestrian Wind Comfort (PWC) | ✗ | ✗ | ✓ |
| Thermal Comfort Index (UTCI) | ✓ | ✓ | ✓ |
| Thermal Comfort Statistics (TCS) | ✓ | ✓ | ✓ |
| Solar Radiation | ✓ | ✗ | ✓ |
| Daylight Availability | ✓ | ✗ | ✗ |
| Direct Sun Hours | ✓ | ✗ | ✗ |
| Sky View Factors | ✓ | ✗ | ✗ |

- ☐ **Wind Speed / PWC** — no Tree section, no Ground-materials section.
- ☐ **Sky View Factors** — Tree section **shown**, Ground-materials section **hidden** (the one case where they differ).
- ☐ **UTCI / TCS / Solar / Daylight / Direct Sun Hours** — both sections shown.
- ☐ **Weather-based (PWC / UTCI / TCS / Solar Radiation)** — a weather-file selector + **Upload EPW…** control is present; other analyses have none.
- ☐ Switching analysis type updates the sections live (no stale widgets).

### 5e. Trees

Pick a `tree-*` layer on a tree-supporting analysis (e.g. UTCI):

- ☐ **Breakdown reported** — the dialog shows a breakdown, e.g. *"N tree point(s) detected — X as a catalog species (…); Y by their OSM type as an archetype; Z as the default broadleaf."*
- ☐ **OSM sample** — load `examples/osm-trees-sample.geojson`: expect precise species (Quercus robur, Pinus pinea), archetypes (Acer, Picea, needleleaved), and the bare default to be counted correctly.
- ☐ **No blocking** — a layer where **no** tree resolves to a registry species still submits (they run as archetypes). The run is never blocked for "no tree type".
- ☐ **Untagged trees** — a layer of bare `natural=tree` points (no species/genus) submits and runs (broadleaf default).
- ☐ **Catalog override** — tick *"Use tree catalog tree type"*: the label switches to "using the tree catalog tree type for all of them", and every tree uses the selected catalog species.
- ☐ **No tree layer** — with no `tree-*` layer, the tree section is empty/quiet and the run proceeds without vegetation.

### 5f. Ground materials

On a ground-supporting analysis (e.g. UTCI), with `ground-*` layers present:

- ☐ **Opt-in list** — the Ground materials list opens with **nothing ticked**; one row per `ground-*` layer (`material — layer name`).
- ☐ **One per material** — ticking a second `asphalt` layer unticks the first (radio-like).
- ☐ **Validation (ticked only)** — a ticked layer with no features in the selection is reported (*"Not found on the selected area: …"*); silence otherwise.
- ☐ **No download at submit** — the section has no checkbox to download ground materials at submit; a run never downloads ground materials itself.
- ☐ **No layers** — with no `ground-*` layers, the list is hidden and the section says to download them with the *Download ground materials* dialog first.

### 5g. Combined / negative runs

- ☐ **Trees + ground materials** — UTCI run with a `tree-*` layer selected **and** a `ground-*` layer ticked. Expect both included; result raster reflects them.
- ☐ **Without trees, without ground materials** — same analysis, no tree layer, nothing ticked. Expect a clean run using server defaults (surfaces at default emissivity, no vegetation).
- ☐ **Trees only** / **ground only** — each independently included when the other is absent.

## 6. Tree catalog

- ☐ **Lists species** — Tree catalog shows the registry species with default height / crown (refreshed at plugin start).
- ☐ **Info label** — selecting a species shows its Latin name + dimensions (Small/Medium/Large changes the dimensions).
- ☐ **Override wiring** — a selection here is applied only when *"Use tree catalog tree type"* is ticked in Run Simulation (see §5e).
- ☐ **Doc link** — the "vegetation input guide" link opens.

## 7. Results

- ☐ Each completed simulation loads a **result raster** styled for its analysis type.
- ☐ **The layer name says what the run was** — `IC result - <analysis> · <inputs>`, e.g. `IC result - thermal-comfort-index · July, Afternoon`. Run the same analysis twice with different inputs and expect two distinguishable names. Sky-view-factors has no inputs, so it keeps the bare name.
- ☐ **A run adds only its raster** — no extra building-outline layer appears after a single-tile or area run; the only buildings layer is the one the Download building geometry dialog created.
- ☐ **Nothing falls off the top of the legend** — on a UTCI run, check the hottest areas (open sun, water) are coloured rather than white/transparent. Values above a manual max must take the top colour.
- ☐ **Wind speed keeps 0-20 m/s** — run wind speed twice (single tile and area). Both legend 0-20 m/s, and faster cells take the top colour. A manual min/max set in the dialog wins.
- ☐ **The legend follows the run, not the full scale** — a UTCI run is coloured over its own grid's range (e.g. 23.5–30.4 °C), not the registry's full −40…46 °C scale, and each band is labelled with its own value. Set a manual min/max in the dialog and expect it to win over both.
- ☐ **The same scenario legends the same in both modes** — run one tile, then the same ground as an area, and expect comparable colour scales. With all ground materials on, the paths inside a park show in both (INF-1328: the single tile used to fold them into the park's colour).
- ☐ Area runs merge tiles into one coherent raster (no gaps/seams beyond expected tile edges).
- ☐ Re-running overwrites/adds results without corrupting existing layers.

---

## Quick regression pass

A fast smoke test after a change:

1. ☐ Save API key.
2. ☐ Download buildings for a small area.
3. ☐ Single-tile UTCI run with the OSM tree sample → result raster + correct tree breakdown.
4. ☐ Download ground materials for the same area → `ground-*` layers.
5. ☐ Area UTCI run with trees + one ground layer ticked → result raster.
6. ☐ Switch analysis to Wind Speed → tree + ground sections disappear.
