Infrared City GIS — QGIS Plugin
================================

A QGIS plugin that connects to the infrared.city simulation platform,
enabling urban planners and climate consultants to run microclimate
analyses directly inside QGIS.

Features
--------
- Download building geometry (1 km x 1 km) with the help of Infrared City platform
- Run microclimate simulations: wind speed, pedestrian wind comfort,
  thermal comfort (UTCI/TCS), solar radiation, daylight availability,
  direct sun hours, sky view factors
- Visualize results as raster layers in QGIS
- Tree catalog integration for vegetation analysis

Requirements
------------
- QGIS 3.44 - 3.x and QGIS 4.x
- An infrared.city API key (https://infrared.city)

Installation
------------
1. Download infrared-city-qgis.zip
2. Open QGIS > Plugins > Manage and Install Plugins > Install from ZIP
3. Select the downloaded zip and click Install Plugin
4. Enable the plugin from the plugin manager

Usage
-----
1. Save API Key - your Infrared City API key is verified, then saved locally
2. Download building geometry - a 1 km x 1 km area around the coordinates
3. Select buildings on that layer (an area), or press Select tile and click
   the map (one 512 x 512 m tile)
4. Optional, for UTCI/TCS: Download ground materials for the same selection
5. Run simulation - the result appears as a raster layer

Area or single tile
-------------------
Simulations run on 512 x 512 m tiles. An AREA run covers your building
selection with overlapping tiles (they step every 256 m, so even a 512 m
selection needs four) and runs each as a separate job, up to 100 tiles.
A SINGLE TILE run is one job (about 10 tokens): press Select tile, then
"Select bbox by center", and click the map - the 512 x 512 m tile around the
click is picked, whatever layer is active, and drawn on a "Selected tile
(512 m)" layer. The button stays pressed, and every run uses that tile, until
you click it again, delete or untick that layer, or use a different API key.
Download ground materials uses the picked tile too.

Either way, "Buildings layer" in Run simulation decides which polygon layer
is extruded as buildings. It lists only polygon layers with "building" in the
name and features in the area, each with its count. Cells under
those footprints come back without a value, so a block or parcel layer there
leaves results only on the streets.
If a building in or within 100 m of the area has no usable height, the dialog warns: its
height is then estimated. Heights come from a numeric "height" or
"building_height" field (metres) or "building:levels" (floors).

Contact
-------
connectors@infrared.city
https://infrared.city
