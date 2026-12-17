# Architecture
_Last updated: 2026-11-11_

## Overview

QGIS plugin that exposes the Infrared City simulation platform inside QGIS. Users authenticate, define an area of interest, download building geometry (and optionally ground-material surface layers) from the Infrared City platform, run a microclimate simulation — with trees from a `tree-*` point layer and surface materials from `ground-*` polygon layers — and visualize the result raster, all from QGIS dialogs.

## Structure

```
infrared_city_gis/
├── infrared_city_gis.py     # Main plugin class (QGIS lifecycle, menu, toolbar)
├── infrared_city_save_auth.{py,ui}
├── infrared_city_fetch_geometry_dialog.{py,ui}
├── infrared_city_fetch_ground_materials_dialog.py  # Fetch ground-* surface layers
├── infrared_city_select_bbox_dialog.{py,ui}
├── infrared_city_run_multiple_simulation_dialog.{py,ui}  # "Run simulation" (single-tile + area)
├── infrared_city_tree_catalog_dialog.{py,ui}
├── constants.py             # Endpoints, defaults
├── exceptions.py            # Domain exceptions
├── infrared_logger.py       # structlog setup
├── services/                # API + I/O helpers
│   ├── fetch.py             # Building fetch (Infrared City /v2/buildings)
│   ├── fetch_from_registry.py # Registry fetch on startup (models, vegetation, materials)
│   ├── key_check.py         # Verifies an API key (GET /v2/binary/v1/capabilities)
│   ├── sdk_runner.py        # Area simulation via SDK run_area (+ area_poller, merge_area_jobs)
│   ├── sdk_payloads.py      # Builds the typed SDK payload from the dialog state
│   ├── sdk_single_tile.py   # Single-tile simulation via SDK analyses.execute
│   ├── single_tile_submit.py # Submits a tile run only while its tile is still armed
│   ├── single_tile_selection.py # The armed 512 m box; the toolbar toggle mirrors it
│   ├── tile_box_layer.py        # Draws the armed box as the read-only 'Selected tile (512 m)' layer
│   ├── area_poller.py       # Long-poll job status; submits only while the Run dialog is open and the key unchanged
│   ├── render_state.py      # Run label + render snapshot taken from the dialog (both pollers)
│   ├── qgis_area_buildings.py   # Collect buildings from the Run dialog's chosen Buildings layer (area + 100 m context)
│   ├── building_context.py      # The collector's area + 100 m rule, for the height note
│   ├── qgis_area_vegetation.py  # Collect trees (OSM species/genus → registry modelId or archetype)
│   ├── tree_validation.py   # Tree-layer validation against the registry
│   ├── ground_materials.py  # Ground-material catalog, ground-* discovery/collect/validate
│   ├── ground_extent.py     # How far past the selection a download must reach (read margin + grid overhang) and what the collector may keep
│   ├── ground_zorder.py     # Canonical Z stacking of overlapping ground materials
│   ├── ground_material_reader.py # Overture read on a worker thread, with a time budget
│   ├── user_errors.py       # Failure → title / summary / advice / tokens charged
│   ├── qgis_http.py         # Direct HTTP through QGIS's network stack (proxy settings apply)
│   ├── secret_manager.py    # API key storage (QSettings, env override)
│   ├── converter.py         # Geometry conversion
│   ├── ring_orientation.py  # Footprint rings put in GeoJSON order before extrusion, so shapefile-order buildings are not inside out (INF-1362)
│   ├── feature_height.py    # Building height heuristics
│   ├── building_layer_picker.py # Run dialog's Buildings layer dropdown + coverage and height notes
│   ├── epw_query.py         # Weather data via SDK weather client (+ epw_parser.py for local EPW upload)
│   └── _geometry_io.py      # Geometry serialization helpers
├── models/                  # Domain models
│   ├── analysis.py          # Simulation request/response shapes
│   ├── timeframes_parser.py # Time-period inputs
│   └── vegetation_types.py  # Tree catalog
├── visualization/           # Raster rendering / styles + ground-* layer display
├── utils/                   # Shared utilities
│   ├── deps_bootstrap.py    # Installs requirements.txt into the profile's deps-<hash> folder at plugin load
│   └── host_libs.py         # Prefers QGIS's own numpy/pyarrow/shapely over the deps copies; refuses an incomplete one before import
└── i18n/                    # Translations (Qt .ts files)
```

## Key Components

| Module | Role |
|---|---|
| `infrared_city_gis.py` | QGIS plugin lifecycle — registers menu/toolbar entries, opens dialogs |
| `services/qgis_http.py` | Every direct HTTP call the plugin makes, routed through QGIS's network stack so the user's QGIS proxy settings apply |
| `services/fetch.py` | Pulls building footprints from the Infrared City buildings API (`POST /v2/buildings`, GeoJson), single request with a 512 m-tile fallback |
| `services/sdk_runner.py` | Submits area simulations through the SDK (`client.run_area`; `area_poller` then polls `check_area_state` and merges with `merge_area_jobs`), passing buildings + trees + ground materials |
| `services/sdk_single_tile.py` | Single-tile simulation (`analyses.execute`) with the same inputs embedded in the payload |
| `services/building_layer_picker.py` | The Run dialog's **Buildings layer** dropdown: only polygon layers with "building" in the name and features in the run area, each labelled with that count (and, where two read the same, with the source), preselected on the active layer (area mode) or the fullest candidate; with none, Run is disabled and a red note lists what each layer lacks (a remote layer without "building" in its name, database or web, is named but not read for it; a layer named like buildings is always read, to count its features in the area). Also a note on how much of the run area the footprints cover, overlaps counted once (a warning above 60%, since every cell under a footprint comes back without a value). Also an orange warning as soon as one building the run sends (the area plus the collector's 100 m context, `building_context.py`) has an estimated height (building type or 6 m): it names the one height or levels field the resolver reads first as the field to fill (never a top/base elevation field), or says the layer has neither, and names features under 0.5 m, which the collector leaves out (INF-1365). `collect_qgis_area_buildings` gets the chosen layer |
| `services/ground_materials.py` | Material catalog (registry-driven, hardcoded fallback), `ground-*` layer discovery, collect + validate for simulation |
| `services/ground_extent.py` | The three margins that decide how far past the user's selection a ground download reaches — `ground_read_margin_m()` (how far a tile reads beyond its centre), `ground_grid_overhang_m()` (how far outside the selection a tile centre can sit) and their sum `ground_context_margin_m()` — plus `fetch_polygon_with_context()` (what we ask the SDK to download) and `ground_envelope()` (what the collector may keep). The two must agree or the context is clipped before the run. Belongs in the SDK: infrared-core#1652 |
| `services/ground_zorder.py` | `MATERIAL_Z_ORDER` and the per-material Z offsets, mirroring the platform's canonical stacking — the UTCI model raycasts downward with `multiple_hits=False`, so the highest surface wins where layers overlap |
| `services/area_poller.py` | Polls long-running simulation job status until done |
| `services/ground_material_reader.py` | Runs the Overture ground-material read (`ground_materials.get_area`) on a worker thread, with an explicit time budget; refuses a second read while one still runs |
| `services/user_errors.py` | Turns any failure into what the user sees: title, plain summary, advice, and whether tokens were charged |
| `utils/deps_bootstrap.py` + `utils/host_libs.py` | At plugin load: `adopt_host_libs` imports QGIS's own numpy, pyarrow (with `dataset`) and shapely (a pyarrow whose `_dataset`/`_compute`/`_fs` modules are missing on disk is refused without being imported, and the import check then counts it missing without importing it, so its libarrow never loads next to the pinned one) and keeps each that meets the SDK's minimums, **before** the `deps-<hash>` folder goes first on `sys.path`; then pip installs what is missing (every `==` pin included) and `release_rejected` drops any refused host copy the import check pulled in again. Windows QGIS's GDAL loads its own arrow.dll, so a deps pyarrow cannot load next to it (INF-1312) |
| `models/analysis.py` | Request/response shapes for each simulation type |
| `visualization/` | Converts raw simulation arrays → QGIS-styled raster layers; renders downloaded `ground-*` layers with registry colors |

## External Dependencies

- **Infrared City API** (`api.infrared.city/v2`) — simulation backend and building geometry source (`/v2/buildings`, Mapbox-backed core-geometries-service; subscription required)
- **Registry mirror** (`registry.infrared.city`) — the public models / vegetation / materials documents, served without credentials. Read on startup; these used to come from the utilities service (`/v2/utils/registry/*`), which is being retired.
- **Overture Maps** (public bucket `overturemaps-us-west-2`) — ground-material source, read in-process by the SDK with no API key, over plain HTTPS range requests on every platform (`INFRARED_OVERTURE_TRANSPORT=https`, set with `setdefault` so an exported value still wins). The S3 transport is not used: pyarrow's `S3FileSystem` starts an AWS event loop whose asynchronous shutdown segfaulted QGIS on quit, and Windows' bundled Arrow has no S3 support at all. See [`ground-materials.md`](ground-materials.md).
- **QGIS / PyQGIS** — host application
- **`infrared-sdk`** (==1.0.0, `[geodata]` extra) — Python SDK; pinned EXACTLY in `requirements.txt`, so a new SDK reaches users only through a new plugin release (a `>=` floor let fresh installs of v1.1.3 pull 1.0.0, which it cannot load). `scripts/preflight.sh` refuses a non-exact pin. The extra brings pyarrow + shapely, which `ground_materials.get_area` needs to read Overture parquet in-process.
- **shapely**, **pyproj**, **mapbox_earcut**, **numpy**, **structlog**, **requests**

## Data Flow

```
Plugin start → registries fetched from the public mirror
                (models, vegetation, materials — no key needed)

User → Auth Dialog → key VERIFIED against the API before saving
                     (GET /v2/binary/v1/capabilities: 401 →
                      not saved + "contact connectors@infrared.city";
                      2xx with the capabilities document → saved;
                      any 403 → NOT saved, "API Key Not Saved (403)" with
                      the server's reason; a key saved earlier is kept;
                      anything else (unreachable, 5xx, 404, other 4xx,
                      a 2xx that is not the capabilities document,
                      proxy/portal page or JSON) → not saved,
                      "Could Not Verify")
                   → API key stored in QGIS settings
     → Select bbox / Select tile → Download buildings (POST /v2/buildings, GeoJson)
       (optional) Download ground materials → editable ground-* layers
     → Configure simulation (analysis, time frame, EPW, Buildings layer —
       chosen in the dialog, footprint coverage shown — tree-* layer,
       ticked ground-* layers)
     → SDK run_area + poll + merge_area_jobs (area) / analyses.execute (single tile)
       → poll job status → download result → render as raster layer
```

All toolbar actions except **Save API Key** are greyed out (with an
explanatory tooltip) until a key is stored and not known-bad. A startup
`key_check.saved_key_rejected` (a wrapper over `verify_api_key`) re-checks a
saved key: a confirmed 401 locks the actions and pushes a message-bar
warning; a 403 or a mere outage does NOT — an already-saved key stays
usable, and keeps working offline. (This check used to be a
side effect of the registry refresh, back when the registries were read from
the utilities service with the key attached.)

Only a verified answer saves a key: a 2xx that carries the capabilities
document (`inputFormat` and `resultFormat` both `"irbf"`, an integer
`wireVersion` — the shape the SDK checks before every run). A 403 proves
nothing about the key — a proxy or firewall can send one, whatever its
body — so it is never saved and never locks the toolbar: the dialog says
"API Key Not Saved (403)" with the server's reason, and any key saved
earlier is unchanged. Any other 2xx body (a captive-portal or proxy page,
or a middlebox's own JSON) is "Could Not Verify", not saved, so a key
already saved is never overwritten by an unverified one. A 401 is a
rejection whatever the body. The server's reason is masked, capped at 200
characters, and dropped if it contains `<` or `>`.

Weather comes from the SDK weather client's static public catalog
(`geo.infrared.city/weather`, no API key sent) — both the station list for
the dropdown (`services/fetch.fetch_weather_file_names`) and the hourly data
(`services/epw_query.py`). Neither touches the retiring utilities service;
nothing in the plugin may call `/v2/utils` (#47), and
`tests/test_no_utilities_calls.py` fails if a URL for it comes back. (The
data query previously hit a legacy `app.infrared.city` endpoint with a
separate key registry, then `/v2/utils/weather/…`; see battle-scars.) The
half-open plugin `TimeFrame` → inclusive SDK
`TimePeriod` translation, including the multi-month / year-wrap splitting
rules, is documented in `epw_query._time_periods_from_time_frame`.

The area path goes through `services/sdk_runner.py`, the single-tile path
through `services/sdk_single_tile.py`. The legacy raw-REST simulation path
(`client.py` and its `RUN_ANALYSIS_ENDPOINT`) lost its last caller when both
moved to the SDK, and was removed on `feat/qgis4-qt6-compat` (after
v1.1.4).
### Single-tile mode

**Select tile** is a toolbar TOGGLE over one piece of state,
`services/single_tile_selection.py`: pressed means a 512 × 512 m box is armed.

- **Picking** (`infrared_city_select_bbox_dialog.py`): the click is transformed
  to WGS84 and becomes the centre of a 512 × 512 m box. The module stores the
  **box** (a selection's hull reaches past it, 617 × 586 m measured, which the
  area tiler would charge nine jobs for; battle-scars 2026-09-29), and
  `services/tile_box_layer.py` draws it on a *Selected tile (512 m)* layer at
  the top of the panel. The pick does not read the active layer; the buildings
  are chosen in the Run dialog, which refuses a tile no buildings layer covers.
- **Readers**: the run dialog submits an armed box through
  `services/sdk_single_tile.py` as ONE `analyses.execute` job, with buildings,
  trees and ground materials embedded in the payload, instead of the area tiler,
  which steps every 256 m and would make four jobs of it. The Download ground
  materials dialog downloads exactly the box.
- **Lifecycle**: only the user ends the mode, by clicking the pressed button,
  deleting the box layer (`layersWillBeRemoved`) or unticking it
  (`visibilityChanged`); plugin unload clears it too. One safety exception: a
  saved API key that differs from the previous one releases it, so a tile
  cannot carry into runs billed to another account. The tile also keeps the
  key it was picked under (in memory, `repr=False`; not hashed — CodeQL flags a
  fast hash of a credential), and the Run and Download dialogs read it through
  `current()`, which releases it when the key in use differs — a key can change
  outside the plugin (env var, profile settings) too. Run re-checks the key
  before it submits.
  A run or a ground download does not, so several analyses run on one tile
  without re-picking. The toggle and the box layer follow through `subscribe()`,
  so an armed tile is never invisible (that is why it used to end at every run).
- **Legend**: both paths legend a result over its own grid (an area run's
  `min_legend`/`max_legend` is measured over the merged grid since SDK 1.0; a
  single tile uses its grid's min/max, never the backend's per-job
  recommendation), with the manual min/max over both and wind speed on its
  fixed 0-20 m/s, so a tile and the same ground run as an area are comparable
  (battle-scars 2026-12-15, INF-1328).

Trees and ground materials are documented in
[`vegetation-input.md`](vegetation-input.md) and
[`ground-materials.md`](ground-materials.md).

## Building Height Resolution

When you run a simulation from your own QGIS layer, every building polygon needs a height in metres. The plugin resolves this automatically using the following priority order (first match wins):

| Tier | Source | Precision |
|------|--------|-----------|
| 1 | Top-elevation field minus base-elevation field (e.g. `BuildingTo - BuildingBo`, `abs_hmax - abs_hmin`) | Exact |
| 2 | Single height field (e.g. `height`, `building:height`, `hoehe`, `hauteur`, `measuredHeight`) | Exact |
| 3 | Floor-count field × 3 m/floor (e.g. `building:levels`, `levels`, `floors`, `stories`) | Estimate |
| 4 | Z-range of 3D geometry (LoD1/LoD2 CityGML, 3D Shapefile) | Exact |
| 5 | OSM `building=*` type lookup (e.g. `house` → 6 m, `apartments` → 12 m) | Rough estimate |
| 6 | Generic fallback of 6 m — only used when no other tier matched | Last resort |

Buildings that reach neither tier 1–5 nor the generic fallback are **skipped** (logged as a warning). The resolved source tier is stored in the `height_source` property of the exported GeoJSON, which you can inspect in the QGIS attribute table.

### Recognized field names

The lookup is **case-insensitive** and normalises separators (`:` and space become `_`), so `building:height`, `Building Height`, and `building_height` are all equivalent.

**Height fields (tier 2):** `height`, `h`, `bldg_height`, `building_height`, `measuredHeight`, `hoehe`, `h_geb`, `hauteur`, `h_dak_max`, `pand_hoogte`, `z_max`, `max_height`

**Level/floor fields (tier 3):** `building:levels`, `levels`, `floors`, `stories`, `etagen`

**Top/base elevation pairs (tier 1):** `BuildingTo`/`BuildingBo`, `abs_hmax`/`abs_hmin`, `h_top`/`h_base`

### How to control height from your layer

Name your height attribute using any of the recognized field names above and the plugin will pick it up automatically (tier 2). No configuration needed.

If your attribute has a non-standard name, the code supports an `override_field` parameter internally — a future UI release will expose this as a dropdown in the simulation dialog.

### Download building geometry dialog path

The **Download building geometry** dialog (`services/fetch.py:fetch_geometry_from_infrared`) pulls footprints from the Infrared City buildings API (`POST /v2/buildings`, `outputFormat=GeoJson`) over a fixed **1 km × 1 km** area (1024 m) centred on the entered coordinates, writes a `FeatureCollection`, and loads it as a layer. Heights come from the API response, not from local tag parsing. It tries one request for the whole area first; if that returns nothing it falls back to fetching 512 m tiles (a 2×2 grid for 1024 m) and merging + de-duplicating them, and surfaces a clear error if both paths fail. The tier table above applies to the **separate** path where you run a simulation from your own QGIS buildings layer (`collect_qgis_area_buildings` + `feature_height.py`). Which layer that is, the user chooses in the Run dialog's **Buildings layer** dropdown (`services/building_layer_picker.py`): only polygon layers with "building" in the name (never a `ground-*` layer) and features in the run area, each with its count; preselected with the active layer of an area selection if it qualifies, else the one with the most features; with a note on how much of the run area its footprints cover (INF-1323). The run no longer picks a layer by name on its own.

## Why This Shape

- **Plugin = `infrared_city_gis/` folder.** The repo root is just metadata/CI; the QGIS-shipped artifact is the inner folder. This is forced by the QGIS plugin format.
- **`pb_tool` config exists but is currently stale.** Release builds use a plain `zip` step in CI (see `.github/workflows/release.yml`). `pb_tool.cfg` references files that have moved; update it before relying on `pb_tool zip` again.
- **Logic split into `services/` and `models/`.** Keeps dialog files focused on UI only — easier to test the non-UI bits in isolation later.
