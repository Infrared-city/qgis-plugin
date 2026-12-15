"""Each UTCI input changes the result where it lies: ground materials one by one, and trees.

Paid developer test, on the same reference tile and recorded inputs as
``test_e2e_workflow.py`` (Vienna, lon 16.373 lat 48.215, one 512 m tile):

    INFRARED_RUN_SIMULATIONS=1 INFRARED_API_KEY=<key> pytest -m e2e -s \\
        infrared_city_gis/tests/test_e2e_utci_inputs.py

Seven single-tile UTCI runs (about 70 tokens): no ground materials and no
trees; each of the five ground materials on its own; and trees on their own.
Each is compared CELL BY CELL with the bare run. A material must move UTCI on
the cells it covers, and clearly more there than far away from it; the trees
must move it under their crowns. A whole-grid mean (what
``test_utci_ground_materials_change_the_result`` checks) can hide a material
that changes nothing where it lies, or a run that moved everywhere at once.

**Asphalt is the exception.** Where a run has no ground material the server
composes its default asphalt (docs/ground-materials.md), so asphalt on its own
must leave UTCI where the bare run had it. The asphalt-vs-vegetation contrast
is checked instead on identical cells (the vegetation polygons), which is the
question in issue #57 ("vegetation and asphalt give the same UTCI").

Inputs that the recorded tile lacks are made up, deterministically:

* **soil** — the tile has none, so soil goes on the VEGETATION polygons. That
  doubles as another A/B on identical cells: soil vs vegetation must differ.
  Any material with fewer than ``MIN_CELLS`` open cells in the tile is
  stood in the same way.
* **trees** — a fixed grid of 12 m trees (10 m crown) on open ground in the
  west half of the tile, built from the recorded buildings; the east half is
  the far-away control.

Every grid, every difference map and ``summary.json`` are written to
``tests/results/utci_inputs/<timestamp>/`` (GeoTIFFs, open them in QGIS).
"""

import json
from datetime import datetime
from pathlib import Path

import _utci_inputs as ui
import numpy as np
import pytest
from _baseline import record
from _sim_runner import SITE, run_single_tile
from test_e2e_workflow import (  # noqa: F401 - pytest fixtures, used by name
    BUILDINGS_FIXTURE,
    GROUND_FIXTURE,
    UTCI,
    _require_key,
    key,
    live_buildings,
    live_ground_materials,
    project_buildings,
    requires_simulations,
    saved_ground_layers,
    weather_file,
)

pytestmark = [pytest.mark.e2e, requires_simulations]

MATERIALS = ("vegetation", "water", "asphalt", "concrete", "soil")
#: The surface the server composes where a run supplies none.
DEFAULT_SURFACE = "asphalt"
#: Where a material the tile lacks is put instead (see the module docstring).
STAND_IN = "vegetation"
#: Open cells a material needs in the tile before its own polygons are used.
MIN_CELLS = 300
#: Smallest mean change on an input's own cells that counts as "it did something".
MIN_EFFECT_C = 0.1
#: How much larger the change must be on the input than far away from it.
LOCALITY = 2.0

SHAPE = (512, 512)
OUT = (Path(__file__).parent / "results" / "utci_inputs"
       / datetime.now().strftime("%Y%m%d-%H%M%S"))


@pytest.fixture(scope="module")
def scene(project_buildings, saved_ground_layers):  # noqa: F811 - imported fixtures
    """Masks for every input, the material each run's polygons come from, the trees."""
    buildings_m = ui.geoms_from_collection(
        json.loads(BUILDINGS_FIXTURE.read_text(encoding="utf-8")))
    ground = json.loads(GROUND_FIXTURE.read_text(encoding="utf-8"))
    footprint = ui.rasterise(buildings_m, SHAPE)

    masks, source = {}, {}
    for name, collection in ground.items():
        masks[name] = ui.rasterise(ui.geoms_from_collection(collection), SHAPE)
    for material in MATERIALS:
        open_cells = int((masks.get(material, np.zeros(SHAPE, bool)) & ~footprint).sum())
        enough = open_cells >= MIN_CELLS and material in saved_ground_layers
        source[material] = material if enough else STAND_IN
        record(f"utci-inputs.{material}", "ok",
               f"{open_cells} open cells in the tile"
               + ("" if enough else f" — stood in on the {STAND_IN} polygons"))

    trees = ui.synthetic_trees(
        buildings_m, ui.geoms_from_collection(ground.get("water", {})), SHAPE)
    assert len(trees) >= 20, f"only {len(trees)} synthetic trees fit on open ground"
    record("utci-inputs.trees", "ok", f"{len(trees)} synthetic trees in the west half")

    OUT.mkdir(parents=True, exist_ok=True)
    ui.save_points(OUT / "trees.geojson", trees)
    return {"masks": masks, "source": source, "trees": trees,
            "tree_layer": ui.tree_layer(trees),
            "crowns": ui.crown_mask(trees, SHAPE)}


class _Runs:
    """Each run submitted at most once per session, saved as soon as it lands."""

    def __init__(self, api_key, weather, ground_layers, scene):
        self.key, self.weather, self.layers, self.scene = api_key, weather, ground_layers, scene
        self.grids, self.failed = {}, {}
        self.summary = {"site": SITE, "runs": {}, "effects": {}}

    def get(self, name):
        if name in self.failed:   # never re-submit a paid run that already failed
            raise RuntimeError(f"the {name} run failed earlier: {self.failed[name]}")
        if name not in self.grids:
            ground = trees = None
            if name in MATERIALS:
                ground = {name: self.layers[self.scene["source"][name]]}
            elif name == "trees":
                trees = self.scene["tree_layer"]
            try:
                stats = run_single_tile(self.key, UTCI, weather_file=self.weather,
                                        ground=ground, trees=trees)
            except Exception as e:
                self.failed[name] = e
                raise
            self.grids[name] = stats.pop("grid")
            self.summary["runs"][name] = {k: (round(v, 3) if isinstance(v, float) else v)
                                          for k, v in stats.items()}
            ui.save_grid(OUT / f"utci_{name}.tif", self.grids[name], label=f"utci {name}")
            self.flush()
        return self.grids[name]

    def compare(self, name, mask, against="none"):
        base, run = self.get(against), self.get(name)
        result = ui.effect(base, run, mask)
        self.summary["effects"][f"{name} vs {against}"] = result
        ui.save_grid(OUT / f"delta_{name}_vs_{against}.tif", run - base,
                     label=f"utci {name} minus {against}")
        self.flush()
        on, far = result["on_input"], result["far_away"]
        far_text = (f"far |Δ| {far['mean_abs']:.3f} ({far['cells']} cells)" if far["cells"]
                    else "nothing far away: the input covers the tile")
        record(f"utci {name} vs {against}", "ok",
               f"on input Δmean {on['mean']:+.3f} |Δ| {on['mean_abs']:.3f} "
               f"({on['share_moved']:.0%} of {on['cells']} cells > 0.1 °C); {far_text}")
        return on, far

    def flush(self):
        (OUT / "summary.json").write_text(json.dumps(self.summary, indent=2),
                                          encoding="utf-8")


@pytest.fixture(scope="module")
def runs(key, weather_file, saved_ground_layers, scene):  # noqa: F811 - imported fixtures
    record("utci-inputs.output", "ok", str(OUT))
    return _Runs(key, weather_file, saved_ground_layers, scene)


def _assert_local_effect(name, on, far):
    assert on["cells"] >= MIN_CELLS, f"{name}: only {on['cells']} cells to compare on"
    assert on["mean_abs"] >= MIN_EFFECT_C, (
        f"{name} moved UTCI by only {on['mean_abs']:.3f} °C on its own cells — the "
        "input is not reaching the model, or the model ignores it")
    assert far["cells"] >= MIN_CELLS, (
        f"{name}: only {far['cells']} cells far from the input — no control area")
    assert on["mean_abs"] >= LOCALITY * far["mean_abs"], (
        f"{name} moved UTCI as much far away ({far['mean_abs']:.3f} °C) as on its own "
        f"cells ({on['mean_abs']:.3f} °C) — the change is not where the input is")


@pytest.mark.parametrize("material", [m for m in MATERIALS if m != DEFAULT_SURFACE])
def test_ground_material_changes_utci_where_it_lies(runs, scene, material):
    on, far = runs.compare(material, scene["masks"][scene["source"][material]])
    _assert_local_effect(material, on, far)


def test_the_default_surface_changes_nothing(runs, scene):
    """Asphalt everywhere is what the server assumes anyway: UTCI must stay put."""
    on, _ = runs.compare(DEFAULT_SURFACE, scene["masks"][scene["source"][DEFAULT_SURFACE]])
    # mean_abs, not the signed mean: warming here and cooling there must not cancel.
    assert on["mean_abs"] < MIN_EFFECT_C, (
        f"{DEFAULT_SURFACE} on its own moved UTCI by {on['mean_abs']:.3f} °C per cell — "
        "it is no longer the surface the server composes where none is given")


@pytest.mark.parametrize("material,against", [("vegetation", "asphalt"),
                                              ("soil", "vegetation")])
def test_materials_differ_on_the_same_cells(runs, scene, material, against):
    """Two materials on identical cells (the vegetation polygons) must not read alike."""
    if scene["source"]["soil"] != "vegetation" and material == "soil":
        pytest.skip("soil has polygons of its own in this tile — no same-cells pair")
    on, _ = runs.compare(material, scene["masks"]["vegetation"], against=against)
    assert on["mean_abs"] >= MIN_EFFECT_C, (
        f"{material} and {against} on the same cells differ by only "
        f"{on['mean_abs']:.3f} °C")


def test_trees_change_utci_under_their_crowns(runs, scene):
    on, far = runs.compare("trees", scene["crowns"])
    _assert_local_effect("trees", on, far)
