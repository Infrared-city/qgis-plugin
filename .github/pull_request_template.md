Fixes INF-

## What and why

<!-- For a fix: the root cause, in one sentence. -->

## UTCI input e2e

Tick ONE. The `PR checklist` check stays red until one is ticked, and for the
first box the commit must be this PR's current head: a new push needs a new run.

- [ ] **UTCI input e2e passed** on commit `0000000`
- [ ] **N/A**: no plugin code changed (docs, CI, a back-merge)

<!--
7 paid single-tile UTCI runs on the Vienna reference tile, about 70 tokens.
Each input (ground materials one by one, trees) must change UTCI where it lies.
See docs/development-setup.md, "The two cost gates".

macOS / Linux:
  INFRARED_API_KEY=… INFRARED_RUN_SIMULATIONS=1 ./scripts/run_qgis_tests.sh \
      -m e2e -s infrared_city_gis/tests/test_e2e_utci_inputs.py
Windows (with the local runner set up):
  powershell -File %USERPROFILE%\.infrared-e2e\run_staging_e2e.ps1 -Pr <number>

Paste the pytest summary line below, e.g. "8 passed in 33s".
-->

Result:
