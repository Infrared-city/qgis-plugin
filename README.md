# Infrared City GIS — QGIS Plugin

QGIS plugin that connects to the [Infrared City](https://infrared.city) simulation platform for urban climate analysis.

Download building geometry with the help of Infrared City platform, run microclimate simulations, and visualize results as raster layers — all without leaving QGIS.

**An Infrared City subscription is required to run simulations.** [Get access →](https://infrared.city)

## Features

- Download building geometry for a 1 km × 1 km area with the help of Infrared City platform
- Run climate simulations: wind speed, pedestrian wind comfort (PWC), thermal comfort (UTCI/TCS), solar radiation, daylight availability, direct sun hours, sky view factors
- Upload a local EPW weather file for weather-based analyses (PWC / UTCI / TCS / solar radiation), or use the built-in weather lookup
- Vegetation from a tree point layer — any OpenStreetMap tree layer works as-is: trees are typed from their own `species` / `genus` / `leaf_type` tags (matching a registry species for an exact mesh, otherwise a broadleaf/conifer/columnar/palm archetype; untagged → broadleaf). Nothing is mandatory but the point geometry. See [`docs/vegetation-input.md`](docs/vegetation-input.md)
- Ground materials — download editable surface layers (asphalt, concrete, water, soil, vegetation) for a selected area and include them in the thermal comfort simulations (UTCI, TCS). See [`docs/ground-materials.md`](docs/ground-materials.md)
- Results visualized as raster layers in QGIS

## Requirements

- **QGIS 3.44 – 3.x.** The plugin's own code also runs on QGIS 4 (Qt6) — one package serves both — but the declared range stops at 3.x, and the Plugin Manager will not offer it on QGIS 4. Two things have to be fixed first: the dependency installer does not work on QGIS 4 on **Windows**, and on QGIS 4 **macOS** the QGIS bundle's own `pyarrow` takes precedence over ours and cannot read ground materials. Use QGIS 3.44 LTR until then.
- An Infrared City API key

## Installation

**From ZIP:**
1. Download `infrared-city-qgis.zip` from [Releases](https://github.com/Infrared-city/qgis-plugin/releases)
2. In QGIS: **Plugins → Manage and Install Plugins → Install from ZIP**
3. Select the downloaded ZIP and click **Install Plugin**
4. Enable the plugin in the plugin manager

## Usage

1. Open the plugin from the QGIS toolbar or **Plugins** menu
2. **Save API Key** — your Infrared City API key is verified against the server, then saved locally for future sessions; the other toolbar actions stay disabled until a valid key is saved
3. **Download building geometry** — enter the centre coordinates; a 1 km × 1 km area of buildings is added as a layer
4. Choose what to simulate: **select buildings** on that layer (an area), or press **Select tile** and click the map (one 512 × 512 m tile) — see *Area or single tile* below
5. Optional, for thermal comfort (UTCI, TCS): **Download ground materials** for the same selection, and add a `tree-*` point layer for trees
6. **Run simulation** — choose the analysis and its parameters (for weather-based analyses you can **Upload EPW…** to use a local weather file instead of the built-in lookup), then run; the result appears as a raster layer

## Area or single tile

Simulations run on 512 × 512 m tiles. You choose what to run in one of two ways:

- **Area (the default)** — select buildings on your buildings layer with any
  QGIS selection tool, then open **Run simulation**. The plugin covers the
  selection with tiles and runs each one as a separate job; the dialog title
  shows how many (*Run Simulation — 4 tiles selected*). The tiles overlap — they
  step every 256 m — so even a selection 512 m across needs four of them. Up to
  100 tiles.
- **Single tile** — press **Select tile** in the toolbar, then
  *Select bbox by center*, and click the map. A 512 × 512 m tile centred on your
  click is picked and drawn on a *Selected tile (512 m)* layer, whatever layer
  is active. The run is **one job**: the dialog title reads
  *single tile (512×512 m) · 1 tile · ~10 tokens*.

Either way, the **Buildings layer** dropdown in *Run simulation* decides
which layer is extruded as buildings. It lists only polygon layers with
**"building" in their name** and **features inside the run area**, each with
that count (*Infrared City Buildings — 663 in area*). If none qualifies, the
list is empty, Run is disabled, and a red note says what each layer lacks;
rename your footprint layer if its name has no "building". The note under the
dropdown says how much of the run area the footprints cover. Every cell under
a footprint comes back without a value, so a block or parcel layer there
leaves results only on the streets. If any building the run sends (the
area and 100 m around it) has no usable height, the note warns before the run: its height is then estimated
from the building type, or 6 m. Heights are read from a numeric `height` or
`building_height` field (metres) or `building:levels` (floors), and from the
other inputs listed in [docs/architecture.md](docs/architecture.md) (more
names, top and base elevations, 3D geometry); the note names the field to
fill, or says the layer has none. Downloading buildings
more than once numbers the layers: *Infrared City Buildings*,
*Infrared City Buildings 2*, …

While a tile is picked, the **Select tile** button stays pressed, the yellow
box stays on the map, and every simulation and **Download ground materials**
uses exactly that tile — run several analyses on it without picking again. It
stays picked until you click the pressed button again, or delete or untick the
*Selected tile (512 m)* layer; then the plugin is back in area mode. A different
API key also releases it, so a tile never carries into runs billed to another
account.

See [`infrared_city_gis/README.md`](infrared_city_gis/README.md) for the in-plugin documentation.

## Development

```bash
pip install -r infrared_city_gis/requirements.txt
```

Plugin packaging is configured in `infrared_city_gis/pb_tool.cfg`.

Tests, and the paid UTCI input check to run before a PR that changes plugin
code: [`CONTRIBUTING.md`](CONTRIBUTING.md#utci-input-e2e-before-a-pr).

## License

GPL-2.0-or-later — see [LICENSE](LICENSE).

QGIS plugins must be GPL-compatible because they link against PyQGIS (itself GPL-licensed). The plugin code is open source; access to the Infrared City simulation backend requires a subscription.
