"""Prefer QGIS's own compiled stack (numpy, pyarrow, shapely) over the deps folder.

Windows QGIS (OSGeo4W) ships its own pyarrow, and GDAL loads its arrow.dll at
startup. A pyarrow wheel from the plugin's deps folder then cannot load next to
it: Windows reuses the already-loaded DLL by name, and the wheel's ``lib.pyd``
fails with "DLL load failed while importing lib". The SDK reports that as "the
optional 'geodata' extra is not installed", so every fresh 1.2.0 install on
Windows lost "Download ground materials" (INF-1312). The deps folder came to
hold pyarrow 26 even though requirements.txt pins 24.0.0: the bootstrap hands
pip only what does not import, QGIS's pyarrow imports, and pip resolved the
SDK's ``pyarrow>=14`` to the newest release.

So before the deps folder goes first on ``sys.path``, :func:`adopt_host_libs`
imports these packages from QGIS itself and keeps every one that works and meets
the SDK's floors. A module in ``sys.modules`` wins over any later path entry,
so the deps copies are then never loaded. Where QGIS ships none (macOS QGIS 3)
or ships a broken one (macOS QGIS 4: no ``pyarrow.dataset``), the probe is
undone and the pinned copy in the deps folder is used, as before.

Measured with QGIS's own copies on Windows QGIS 3.40.12 (numpy 1.26.4, pyarrow
19.0.1), 3.44.9 (2.4.3, 23.0.1), 3.44.12 (2.4.6, 24.0.0) and 4.2.3 (2.4.6,
25.0.1): SDK 1.0.0 imports, a real ground-materials read works, the free suite
passes.
"""

from __future__ import annotations

import logging
import os
import sys
from typing import Iterable, List, Optional, Tuple

_log = logging.getLogger("InfraredCity.bootstrap")

#: (import name, minimum version, submodules that must import too). The floors
#: are infrared-sdk 1.0.0's own Requires-Dist; tests/test_host_libs.py fails
#: when an SDK bump raises one. Order matters: pyarrow imports numpy.
HOST_PACKAGES: Tuple[Tuple[str, str, Tuple[str, ...]], ...] = (
    ("numpy", "1.24", ()),
    ("pyarrow", "14", ("pyarrow.dataset", "pyarrow.compute", "pyarrow.fs")),
    ("shapely", "2.0", ()),
)


#: Compiled modules a host copy must ship, looked for on disk BEFORE it is
#: imported. A pyarrow without ``_dataset`` (macOS QGIS 4) would otherwise load
#: its native libarrow during the probe, and the pinned copy imported after it
#: would load a second libarrow into the same process (review of #81). A
#: package not named here, or one whose folder cannot be found, is probed as
#: before. Every Windows QGIS from 3.40.12 to 4.2.3 ships all three.
NATIVE_MODULES = {
    "pyarrow": ("_dataset", "_compute", "_fs"),
}


#: Packages whose host copy was probed and refused this session, so that
#: :func:`release_rejected` can drop a later re-import of it (see there).
_REJECTED: set = set()


def _version_tuple(text: str) -> Tuple[int, ...]:
    parts = []
    for piece in str(text).split("."):
        digits = ""
        for ch in piece:
            if not ch.isdigit():
                break
            digits += ch
        if not digits:
            break
        parts.append(int(digits))
    return tuple(parts)


def meets_floor(version: str, floor: str) -> bool:
    """``version >= floor``, comparing the leading numeric parts only."""
    have, need = _version_tuple(version), _version_tuple(floor)
    if not have:
        return False
    width = max(len(have), len(need))
    return have + (0,) * (width - len(have)) >= need + (0,) * (width - len(need))


def _norm(path: str) -> str:
    return os.path.normcase(os.path.abspath(path))


def _loaded_from(module, directory: str) -> bool:
    origin = getattr(module, "__file__", None) or ""
    return bool(origin) and _norm(origin).startswith(_norm(directory) + os.sep)


def _forget(name: str) -> None:
    """Drop *name* and its submodules from ``sys.modules`` (DLLs stay loaded)."""
    for key in [k for k in sys.modules if k == name or k.startswith(name + ".")]:
        del sys.modules[key]


def _probe(name: str, floor: str, submodules: Iterable[str]) -> Optional[str]:
    """Import *name* (+ *submodules*); its version if usable, else ``None``."""
    try:
        module = __import__(name)
        for sub in submodules:
            __import__(sub)
    except Exception as e:  # noqa: BLE001 - ImportError, OSError from a DLL, …
        _log.info("QGIS's %s is not usable (%s); the plugin's copy is used", name, e)
        return None
    version = str(getattr(module, "__version__", ""))
    if not meets_floor(version, floor):
        _log.info("QGIS's %s %s is older than %s; the plugin's copy is used",
                  name, version or "(unknown)", floor)
        return None
    if name == "shapely" and not hasattr(module, "from_wkb"):
        return None
    return version


def adopt_host_libs(deps_dir: str) -> List[str]:
    """Load QGIS's own numpy/pyarrow/shapely where usable; return what was kept.

    Runs with *deps_dir* taken off ``sys.path`` so the probe can only see QGIS's
    copies, and restores the path afterwards. A package already in
    ``sys.modules`` from anywhere but *deps_dir* is QGIS's (or the user's) and
    wins whatever this does, so it is kept and only logged.
    """
    saved = list(sys.path)
    deps = _norm(deps_dir)
    sys.path[:] = [p for p in sys.path if _norm(p or os.curdir) != deps]
    kept: List[str] = []
    try:
        for name, floor, submodules in HOST_PACKAGES:
            loaded = sys.modules.get(name)
            if loaded is not None and _loaded_from(loaded, deps_dir):
                continue  # ours from an earlier load this session
            if loaded is None and not _host_has(name):
                continue
            missing = _native_missing(name) if loaded is None else []
            if missing:
                _log.info("QGIS's %s lacks %s; the plugin's copy is used, and QGIS's "
                          "is never imported", name, ", ".join(missing))
                _REJECTED.add(name)
                continue
            version = _probe(name, floor, submodules)
            if version is None:
                if loaded is None:  # QGIS itself never imported it: ours to undo
                    _forget(name)
                    _REJECTED.add(name)
                continue
            _REJECTED.discard(name)
            kept.append(f"{name} {version}")
    finally:
        sys.path[:] = saved
    if kept:
        _log.info("Using QGIS's own %s", ", ".join(kept))
    return kept


def refused_without_copy(deps_dir: str) -> List[str]:
    """Refused host packages that have no copy of their own in *deps_dir*.

    ``_find_missing`` would count such a package as present, because the
    refused host copy still imports by its top-level name, so pip would never
    install the pinned one: say a pyarrow without ``dataset`` and a deps folder
    whose pyarrow was deleted by hand. The bootstrap adds these to what it
    installs.
    """
    return [name for name in sorted(_REJECTED)
            if not os.path.isdir(os.path.join(deps_dir, name))]


def release_rejected(deps_dir: str) -> List[str]:
    """Drop host copies of refused packages that were imported again since.

    The bootstrap's import check (``_find_missing``) imports each package by
    its top-level name only. On a fresh install the deps folder is still
    empty, so that re-imports the very host copy :func:`adopt_host_libs` just
    refused (a pyarrow without ``dataset``, say), and it would then shadow the
    pinned copy pip installs next. Called once pip is done, with the deps
    folder first on ``sys.path``, so the next import finds the pinned copy.
    """
    dropped = []
    for name in sorted(_REJECTED):
        module = sys.modules.get(name)
        if module is not None and not _loaded_from(module, deps_dir):
            _forget(name)
            dropped.append(name)
    return dropped


def _host_has(name: str) -> bool:
    """Is *name* importable from the current (deps-free) path, without importing it?"""
    try:
        from importlib.util import find_spec
        return find_spec(name) is not None
    except (ImportError, ValueError):
        return False


def _native_missing(name: str) -> List[str]:
    """The compiled modules of :data:`NATIVE_MODULES` that the importable *name*
    lacks on disk, found without importing it; empty when unsure."""
    wanted = NATIVE_MODULES.get(name, ())
    if not wanted:
        return []
    try:
        from importlib.machinery import EXTENSION_SUFFIXES
        from importlib.util import find_spec
        spec = find_spec(name)
        folders = list(spec.submodule_search_locations or []) if spec else []
    except (ImportError, ValueError):
        return []
    if not folders:
        return []
    present = set()
    for folder in folders:
        try:
            files = os.listdir(folder)
        except OSError:
            return []
        present.update(f for f in files if any(f.endswith(sfx) for sfx in EXTENSION_SUFFIXES))
    return [mod for mod in wanted
            if not any(f.startswith(mod + ".") for f in present)]
