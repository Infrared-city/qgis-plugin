# Infrared City GIS — QGIS Plugin

A QGIS plugin that connects to the [Infrared City](https://infrared.city) simulation platform, enabling urban planners and climate consultants to run climate analyses directly inside QGIS.

## Features

- Download building geometry (1 km × 1 km) with the help of Infrared City platform for any location
- Run climate simulations:
  - Wind Speed
  - Pedestrian Wind Comfort (PWC)
  - Thermal Comfort Index (UTCI)
  - Thermal Comfort Statistics (TCS)
  - Solar Radiation
  - Daylight Availability
  - Direct Sun Hours
  - Sky View Factors
- Upload a local EPW weather file for weather-based analyses (PWC / UTCI / TCS / Solar Radiation), or use the built-in weather lookup
- Visualize results as raster layers in QGIS
- Vegetation from a tree point layer — any OpenStreetMap tree layer works as-is: trees are typed from their own `species` / `genus` / `leaf_type` tags (registry species → exact mesh, otherwise a broadleaf/conifer/columnar/palm archetype; untagged → broadleaf). Only the point geometry is mandatory
- Ground materials — download editable surface layers (asphalt, concrete, water, soil, vegetation) for a selected area and include them in the thermal comfort simulations (UTCI, TCS)

## Requirements

- QGIS 3.44 – 3.x and QGIS 4.x
- An Infrared City API key ([infrared.city](https://infrared.city))

## Installation

1. Download `infrared-city-qgis.zip`
2. Open QGIS → **Plugins** → **Manage and Install Plugins** → **Install from ZIP**
3. Select the downloaded zip file and click **Install Plugin**
4. Enable the plugin from the plugin manager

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
`building_height` field (metres) or `building:levels` (floors), and from
other common height names, top and base elevations or 3D geometry; the note
names the field to fill, or says the layer has none. Downloading buildings
more than once numbers the layers: *Infrared City Buildings*,
*Infrared City Buildings 2*, …

While a tile is picked, the **Select tile** button stays pressed, the yellow
box stays on the map, and every simulation and **Download ground materials**
uses exactly that tile — run several analyses on it without picking again. It
stays picked until you click the pressed button again, or delete or untick the
*Selected tile (512 m)* layer; then the plugin is back in area mode. A different
API key also releases it, so a tile never carries into runs billed to another
account.

## Contact

[connectors@infrared.city](mailto:connectors@infrared.city) · [infrared.city](https://infrared.city)

