# Development setup

What a new machine needs before the plugin runs or the tests pass. None of this
is in the repo — it is QGIS profile state and a hand-seeded dependency tree — so
it is written down here rather than left in someone's shell history.

Read [`CLAUDE.md`](../CLAUDE.md) for the commands; this is the environment they
assume.

## 1. The installed plugin is a COPY, not a symlink

QGIS loads the plugin from its profile, not from your clone:

```
~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/infrared_city_gis
```

Copying means **a change you have not re-synced is not the change you are
testing** — a silent false pass, and the most common way to waste an hour.
Re-sync after every edit:

```bash
R=infrared_city_gis
P=~/Library/Application\ Support/QGIS/QGIS3/profiles/default/python/plugins/infrared_city_gis
rsync -a --delete \
  --exclude '__pycache__' --exclude '*.pyc' --exclude '.pytest_cache' \
  --exclude 'logs/' --exclude 'settings/' --exclude 'tests/results/' \
  --exclude 'venv/' --exclude '.venv/' \
  "$R/" "$P/"
```

A symlink avoids the re-sync entirely and is worth it if you iterate a lot. It
also drops `tests/` into the plugin folder, which QGIS ignores and the release
ZIP excludes:

```bash
# quit QGIS first
rm -rf "$P" && ln -s "$PWD/infrared_city_gis" "$P"
```

## 2. Seeding the dependency directory by hand

`utils/deps_bootstrap.py` pip-installs `requirements.txt` into

```
<profile>/infrared_city_gis/deps-<hash>/
```

where `<hash>` is a short SHA-1 of the sorted requirement specs — so **changing
`requirements.txt` moves the folder**, and the new one starts empty.

`infrared-sdk` is pinned **exactly** (`==`), and normally the bootstrap
installs it from PyPI on the first start — nothing to do by hand. Seed the
folder yourself only to test an SDK build that is **not** on PyPI yet (a
TestPyPI candidate): `deps_bootstrap` has no index-URL support, so that
install fails and the plugin does not load at all. `_find_missing` only checks
importability, so a seeded folder is never touched by the bootstrap — which
also means nothing notices that the seeded version differs from the pin.

```bash
# The interpreter matters. QGIS links the python.org framework build; the
# default python3 here is conda, and its cp313 wheels cannot be imported by
# QGIS's 3.12.
PY=/Library/Frameworks/Python.framework/Versions/3.12/bin/python3.12

# The folder name is the hash of the CURRENT requirements.txt:
HASH=$(python3 -c "
import hashlib
specs = sorted(l.strip() for l in open('infrared_city_gis/requirements.txt')
               if l.strip() and not l.startswith('#'))
print(hashlib.sha1('\n'.join(specs).encode(), usedforsecurity=False).hexdigest()[:12])")

for PROFILE in QGIS3 QGIS4; do
  T=~/Library/Application\ Support/QGIS/$PROFILE/profiles/default/infrared_city_gis/deps-$HASH
  rm -rf "$T"
  # TWO passes. A single `--pre --index-url testpypi` install pulls
  # PRERELEASES OF EVERY PACKAGE — observed: pydantic 2.14.0b2, shapely
  # 2.2.0rc1, urllib3 dev. Only the SDK comes from TestPyPI.
  $PY -m pip install --target "$T" --no-deps \
      --index-url https://test.pypi.org/simple "infrared-sdk==<version>"
  $PY -m pip install --target "$T" \
      "requests>=2.0" "pydantic>=2.0" validators \
      "numpy>=1.23.0,<2.5" "mapbox_earcut>=1.0.0" "structlog>=24.0.0" \
      pyarrow shapely
done
```

`numpy<2.5` keeps a hand-seeded folder safe where it is used: the plugin
prefers QGIS's own numpy, pyarrow and shapely (`utils/host_libs.py`), but a
host that ships none, or one below the SDK's minimum, loads the deps copy, and
QGIS's scipy 1.15.3 requires `numpy<2.5`. The one exception is a package QGIS
itself imported before any plugin (numpy, on every build we know): that copy
stays whatever its version, because nothing can unload it — `host_libs` only
logs it.

`pyarrow` and `shapely` are the `[geodata]` extra. Without them
`ground_materials.get_area` raises `GeodataDependencyError`.

**A dependency swap needs a QGIS restart** — the SDK ships a compiled
`infrared_core.abi3.so` and native extensions cannot be hot-swapped.

### Windows

The same steps, different places and one trap per step:

- Profiles: `%APPDATA%\QGIS\QGIS3\profiles\default` and
  `%APPDATA%\QGIS\QGIS4\profiles\default`; the deps folder, the plugin log
  (`infrared_city_gis\logs`) and the saved key (`QGIS\QGIS3.ini`, section
  `[infrared_city]`) live under them.
- The QGIS Python only runs through its wrapper:
  `C:\Program Files\QGIS 3.44.x\bin\python-qgis-ltr.bat` (QGIS 3) or
  `C:\Program Files\QGIS 4.x\bin\python-qgis.bat` (QGIS 4). A bare
  `python.exe` fails with "no encodings"; `-I` drops the wrapper's
  `PYTHONHOME` the same way; and never pass a `>=` spec through the `.bat` —
  `cmd` reads `>` as a redirect. Call it from PowerShell with `&`.
- The SDK wheel is `cp39-abi3-win_amd64`, so `pip install --target` works from
  the wrapper or from any 64-bit CPython.
- A headless check of the ground read must `from osgeo import gdal` **before**
  anything pyarrow, because that is the order QGIS loads them in — see
  battle-scars (2026-10-07).
- QGIS ships its own numpy, pyarrow and shapely, and the bootstrap uses them
  (`utils/host_libs.py`, logged as "Using QGIS's own …"). The deps folder still
  gets pinned copies; they are imported only for a package QGIS lacks, ships
  broken, or ships below the SDK's minimum. A test
  that puts the deps folder first WITHOUT calling `adopt_host_libs` first does
  not reproduce QGIS (battle-scars 2026-12-14).
- A headless `QgsApplication` does not use your profile: its settings
  directory is `%APPDATA%\python\profiles\default`, so the bootstrap there
  installs into a fresh, empty deps folder (a handy fresh-install test).
  Delete only `%APPDATA%\python\profiles` afterwards — `%APPDATA%\python` is
  the same folder as `%APPDATA%\Python`, which holds your user-site packages.

Verify the way the bootstrap does: QGIS's own copies first, then the deps
folder. A bare `PYTHONPATH="$T"` puts the folder first and skips that step, so
on Windows it imports the deps pyarrow, which QGIS itself never loads. Run it
from the repo root:

```bash
$PY -c "
import sys
from osgeo import gdal                      # as QGIS: GDAL (and arrow.dll) first
from infrared_city_gis.utils.host_libs import adopt_host_libs
print('from QGIS:', adopt_host_libs('$T'))
sys.path.insert(0, '$T')
import numpy, mapbox_earcut, structlog, infrared_sdk, pyarrow, shapely
from infrared_sdk._internal.kernel_contract import require_kernel
require_kernel()
print('ok', infrared_sdk.__version__)"
```

## 3. Running the checks

```bash
scripts/preflight.sh            # every CI gate, plus the QGIS suite
scripts/preflight.sh --e2e      # also the paid prod round (needs a key)
```

It mirrors `.github/workflows/lint.yml` command for command. If you change one,
change both — a local command that drifts from CI is how a scan ends up looking
broken for reasons that have nothing to do with the code.

The test harness prefers the **QGIS4** profile and takes the first `deps-*`
folder it finds, which is why the loop above seeds both.

### The two cost gates

20 tests are skipped by default, deliberately — all of them in
`tests/test_e2e_workflow.py` and `tests/test_e2e_utci_inputs.py`:

| gate | tests | what they would do |
|---|---|---|
| `INFRARED_API_KEY` | 3 | real prod reads: buildings, ground materials, weather stations |
| `INFRARED_RUN_SIMULATIONS=1` | 9 | **submit paid runs** — one single tile per analysis (8), plus a UTCI check that ground materials change the result |
| `INFRARED_RUN_SIMULATIONS=1` | 8 | `test_e2e_utci_inputs.py`: **7 paid UTCI single-tile runs** (about 70 tokens) — bare, each ground material on its own, and synthetic trees — compared **cell by cell** with the bare run (see below) |

```bash
INFRARED_API_KEY=… INFRARED_RUN_SIMULATIONS=1 ./scripts/run_qgis_tests.sh -m e2e -s
# only the input A/B:
INFRARED_API_KEY=… INFRARED_RUN_SIMULATIONS=1 ./scripts/run_qgis_tests.sh \
    -m e2e -s infrared_city_gis/tests/test_e2e_utci_inputs.py
```

**What the input A/B asserts.** Each input must move UTCI on the cells it
covers by at least 0.1 °C, and at least twice as much there as more than 30 m
away. Asphalt is the exception: the server composes asphalt wherever a run has
no ground material, so asphalt alone must change nothing, and the
asphalt-vs-vegetation contrast is checked on identical cells instead (#57).
The recorded tile has no soil, so soil goes on the vegetation polygons; the
trees are a fixed grid of 12 m trees on open ground in the tile's west half.
Every grid and difference map lands in `tests/results/utci_inputs/<timestamp>/`
as a GeoTIFF, with `summary.json`. Measured 2026-12-14 (Vienna, July
afternoon), on each input's own cells: water −2.00 °C, trees −1.94 °C under
the crowns, vegetation −0.51 °C (−0.52 °C against asphalt), soil −0.17 °C,
concrete +0.10 °C, asphalt +0.01 °C; far away every one stays under 0.03 °C.

## 4. Before a PR

1. `scripts/preflight.sh` — and read its "Still yours to do" tail.
2. `/ir-dev:audit-branch` — conventions, reinvention, doc sync on the diff.
3. The manual round in [`manual-testing.md`](manual-testing.md). The suite
   covers logic, not what a dialog looks like.
4. **The UTCI input e2e on the PR's head commit** (`test_e2e_utci_inputs.py`,
   about 70 tokens), then tick its box in the PR description with that commit:
   `- [x] **UTCI input e2e passed** on commit `<sha>``. The `PR checklist`
   check (`.github/workflows/pr-checklist.yml`) stays red until the box names
   the current head, or until **N/A** is ticked for a PR without plugin code
   (docs, CI, a back-merge). The test needs a paid key, so it runs on your
   machine, never in CI; the template carries the commands for macOS/Linux
   and Windows.
5. Check the merge gate the script reports: `infrared-sdk` must be pinned
   **exactly** (`==X.Y.Z`), and that version must be installable **from PyPI**
   and not yanked. TestPyPI does not count — `deps_bootstrap` has no index-URL
   support, so a fresh install cannot bootstrap without it.

[`battle-scars.md`](battle-scars.md) is worth skimming before touching
packaging, the legend, or anything that runs at QGIS shutdown.
