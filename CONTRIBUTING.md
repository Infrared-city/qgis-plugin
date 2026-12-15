# Contributing

## Setup

1. **Clone**:
   ```bash
   git clone https://github.com/Infrared-city/qgis-plugin.git
   cd qgis-plugin
   ```

2. **Install Python deps** (used by the plugin at runtime):
   ```bash
   pip install -r infrared_city_gis/requirements.txt
   ```

3. **Install dev tools**:
   ```bash
   pip install ruff flake8 bandit detect-secrets pytest
   ```

   Lint config: `.flake8` at the repo root. (`infrared_city_gis/pylintrc` is a
   leftover — pylint is not run by CI or by reviewers.)

4. **Symlink into your QGIS plugin folder** so QGIS picks up live changes:
   - macOS: `~/Library/Application Support/QGIS/QGIS3/profiles/default/python/plugins/`
   - Linux: `~/.local/share/QGIS/QGIS3/profiles/default/python/plugins/`
   - Windows: `%APPDATA%\QGIS\QGIS3\profiles\default\python\plugins\`

   ```bash
   ln -s "$(pwd)/infrared_city_gis" <plugin-folder>/infrared_city_gis
   ```

5. **Reload the plugin** in QGIS via the *Plugin Reloader* extension (recommended) or by toggling it off/on in the Plugin Manager.

## Workflow

1. **Branch**: `feat/<short-description>`, `fix/<short-description>`, `chore/<description>`. Target `main` (or `staging` if it exists).
2. **Commit** following [Conventional Commits](https://www.conventionalcommits.org): `feat:`, `fix:`, `docs:`, `chore:`, `refactor:`, `ci:`. Lowercase type, imperative mood. Append `!` for breaking changes.
3. **Open a PR** with a short summary and a test plan. One concern per PR.
4. **Reviewer checks** CI is green (`ruff`, `flake8`, `qt6-names`, `security`),
   the plugin loads in QGIS, and there are no regressions on the dialogs you
   touched. Run `/ir-dev:audit-branch` before opening the PR.

## Testing

Automated tests run inside a real headless QGIS — `scripts/run_qgis_tests.sh`
wraps pytest in a working QGIS runtime (on macOS it also works around code
signing; see the comments in the script):

```bash
./scripts/run_qgis_tests.sh -q          # free: no network, no API key
./scripts/run_qgis_tests.sh -m qgis     # only the QGIS-backed tests

# These hit prod. The simulation matrix is billable, hence the second gate.
INFRARED_API_KEY=… ./scripts/run_qgis_tests.sh -m e2e -s
INFRARED_RUN_SIMULATIONS=1 INFRARED_API_KEY=… ./scripts/run_qgis_tests.sh -m e2e -s
```

Simulation inputs are replayed from `infrared_city_gis/tests/fixtures/` and the
expected numbers live in `tests/baselines/`, so a result only moves when the
model does — re-record with `UPDATE_FIXTURES=1` / `UPDATE_BASELINE=1`. Every run
writes a summary to `tests/results/`.

### UTCI input e2e (before a PR)

Run this on the PR's head commit whenever the PR changes plugin code, and say
so in the PR description (the template has the line). It is not enforced:
the test is paid, and the API key stays on your machine, so it never runs in CI.

**What it does.** 7 single-tile UTCI runs on the Vienna reference tile, about
**70 tokens**: bare, each ground material on its own (vegetation, water,
asphalt, concrete, soil), and trees on their own. Each run is compared cell by
cell with the bare run: an input must change UTCI where it lies (≥ 0.1 °C on
its own cells, at least twice as much as 30 m away), and asphalt, the server's
default surface, must change nothing. Details and the numbers measured on
2026-12-14 are in
[`docs/development-setup.md`](docs/development-setup.md#the-two-cost-gates).

**Steps.**

1. Check out the PR branch, and have a saved API key (the plugin's Save API Key
   dialog) and a deps folder (start QGIS with the plugin once).
2. Run it:

   ```bash
   # macOS / Linux (QGIS container)
   INFRARED_API_KEY=… INFRARED_RUN_SIMULATIONS=1 ./scripts/run_qgis_tests.sh \
       -m e2e -s infrared_city_gis/tests/test_e2e_utci_inputs.py
   ```

   On Windows `run_qgis_tests.sh` cannot start QGIS's Python; run pytest
   through `C:\Program Files\QGIS 3.44.x\bin\python-qgis-ltr.bat` with the
   deps folder and pytest on `sys.path`, QGIS's own numpy/pyarrow/shapely
   loaded first (`utils/host_libs.adopt_host_libs`), as
   [`docs/development-setup.md`, "Windows"](docs/development-setup.md#windows)
   describes.
3. Expect `8 passed`. A failure names the input and the numbers; the grids and
   difference maps (GeoTIFF, open them in QGIS) and `summary.json` are in
   `infrared_city_gis/tests/results/utci_inputs/<timestamp>/`.
4. In the PR description tick "Ran it on this PR's head commit", with the
   commit and the result line. Push again later, run again.

Manual checks still matter for anything UI-shaped (full list in
[`docs/manual-testing.md`](docs/manual-testing.md)):

- Plugin loads (no exceptions in QGIS Python console)
- Auth dialog accepts a valid API key
- Download building geometry pulls buildings (1 km × 1 km) for a known area (e.g. Hamburg city center)
- Run a simulation end-to-end (try **wind speed** as the smoke test)
- Result raster appears as a layer with a sensible style

Adding pytest-based unit tests for non-PyQGIS code (`models/`, `services/timeframes_parser.py`, etc.) is encouraged.

## Releasing

See [`docs/release-process.md`](docs/release-process.md) and
[`docs/deployment.md`](docs/deployment.md). Short version:

1. Merge `staging` → `main` with a `fix:`/`feat:` PR title
2. Release Please opens `chore(main): release X.Y.Z`
3. On that PR's branch, bump `version=` and `changelog=` in
   `infrared_city_gis/metadata.txt` by hand, then merge it — this tags `vX.Y.Z`
4. CI builds the ZIP and creates a GitHub Release
5. **Manually** upload the ZIP to `plugins.qgis.org` via the web UI
6. Merge `main` back into `staging`

## Project Conventions

This repo follows Infrared City coding conventions, loaded via the `ir-dev` plugin. Highlights:

- Files ≤ 400 lines (split into modules above that)
- Functions ≤ 100 lines
- snake_case for Python, PascalCase for classes, UPPER_SNAKE for constants
- Mark shortcuts with `# TODO:` / `# FIXME:` / `# HACK:` / `# NOTE:`
- See `ir-dev:conventions` skill for full rules

## QGIS Plugin Specifics

- **Don't add Node-style dependencies.** Everything must run in QGIS's bundled Python (no compiled C extensions beyond what QGIS ships).
- **Stay GPL-2.0+ compatible.** Linking against PyQGIS forces this — see [LICENSE](LICENSE).
- **Test on multiple OSes.** QGIS plugins must work on macOS, Linux, and Windows. Avoid path-style assumptions and OS-specific shell calls.
