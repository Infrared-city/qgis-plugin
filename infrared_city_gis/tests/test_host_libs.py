"""QGIS's own numpy/pyarrow/shapely win over the deps folder when they work.

Windows QGIS loads its own arrow.dll at startup, and a pyarrow wheel from the
deps folder then fails to import ("DLL load failed"), which the SDK reports as
"geodata extra not installed": every fresh 1.2.0 install on Windows lost
"Download ground materials" (INF-1312). ``adopt_host_libs`` loads the host's
copies first. These tests drive it with synthetic packages, one on a "host"
path and one in a "deps" folder, and check the floors against the SDK's own.
"""

import importlib.metadata
import re
import sys

import pytest

from infrared_city_gis.utils import deps_bootstrap, host_libs

PKG = "irhostprobe"


def _package(root, version, *, broken_sub=False):
    pkg = root / PKG
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text(f"__version__ = '{version}'\n", encoding="utf-8")
    body = "raise ImportError('DLL load failed while importing lib')\n" if broken_sub else ""
    (pkg / "sub.py").write_text(body, encoding="utf-8")


@pytest.fixture
def two_copies(tmp_path, monkeypatch):
    """A host copy on sys.path, a deps copy (9.0) not yet on it."""
    host, deps = tmp_path / "host", tmp_path / "deps"
    _package(deps, "9.0")
    monkeypatch.setattr(host_libs, "HOST_PACKAGES", ((PKG, "2.0", (f"{PKG}.sub",)),))
    monkeypatch.syspath_prepend(str(host))
    yield host, deps
    host_libs._forget(PKG)
    host_libs._REJECTED.discard(PKG)


def _import_after_deps_go_first(deps):
    sys.path.insert(0, str(deps))
    try:
        host_libs._forget(PKG) if PKG not in sys.modules else None
        return __import__(PKG).__version__
    finally:
        sys.path.remove(str(deps))


def test_a_working_host_copy_wins(two_copies):
    host, deps = two_copies
    _package(host, "2.5")

    kept = host_libs.adopt_host_libs(str(deps))

    assert kept == [f"{PKG} 2.5"]
    assert _import_after_deps_go_first(deps) == "2.5"


def test_a_broken_host_copy_falls_back_to_deps(two_copies):
    host, deps = two_copies
    _package(host, "2.5", broken_sub=True)

    assert host_libs.adopt_host_libs(str(deps)) == []
    assert PKG not in sys.modules, "the broken probe must be undone"
    assert _import_after_deps_go_first(deps) == "9.0"


def test_a_refused_host_copy_reimported_by_the_import_check_is_released(two_copies):
    """Fresh install: the import check re-imports the refused host copy before
    pip fills the deps folder. Once pip is done, the pinned copy must win."""
    host, deps = two_copies
    _package(host, "2.5", broken_sub=True)
    assert host_libs.adopt_host_libs(str(deps)) == []

    assert __import__(PKG).__version__ == "2.5"   # _find_missing, deps still empty
    sys.path.insert(0, str(deps))                 # pip filled it, deps first
    try:
        assert host_libs.release_rejected(str(deps)) == [PKG]
        assert __import__(PKG).__version__ == "9.0"
        assert host_libs.release_rejected(str(deps)) == [], "the deps copy is kept"
    finally:
        sys.path.remove(str(deps))


def test_a_refused_host_copy_with_no_deps_copy_counts_as_missing(two_copies, tmp_path):
    """No pip run would ever install the pin otherwise: the refused host copy
    still imports by its top-level name."""
    host, deps = two_copies
    _package(host, "2.5", broken_sub=True)
    host_libs.adopt_host_libs(str(deps))

    assert host_libs.refused_without_copy(str(deps)) == [], "deps has its copy"
    assert host_libs.refused_without_copy(str(tmp_path / "empty")) == [PKG]


def test_refused_packages_reach_pip_with_their_pin():
    reqs = ["numpy>=1.23.0", "pyarrow==24.0.0"]
    assert deps_bootstrap._add_refused([], ["pyarrow", "shapely"], reqs) == [
        "pyarrow==24.0.0", "shapely",
    ]
    assert deps_bootstrap._add_refused(["pyarrow==24.0.0"], ["pyarrow"], reqs) == [
        "pyarrow==24.0.0",
    ]


def test_a_kept_host_copy_is_never_released(two_copies):
    host, deps = two_copies
    _package(host, "2.5")
    host_libs.adopt_host_libs(str(deps))
    assert host_libs.release_rejected(str(deps)) == []
    assert sys.modules[PKG].__version__ == "2.5"


def test_a_host_copy_below_the_floor_falls_back_to_deps(two_copies):
    host, deps = two_copies
    _package(host, "1.9")

    assert host_libs.adopt_host_libs(str(deps)) == []
    assert _import_after_deps_go_first(deps) == "9.0"


def test_no_host_copy_changes_nothing(two_copies):
    _, deps = two_copies
    before = list(sys.path)

    assert host_libs.adopt_host_libs(str(deps)) == []
    assert sys.path == before


def test_the_deps_folder_is_hidden_during_the_probe(two_copies):
    """Even if a reload already put it first, the probe must not see it."""
    host, deps = two_copies
    _package(host, "2.5")
    sys.path.insert(0, str(deps))
    try:
        kept = host_libs.adopt_host_libs(str(deps))
        assert sys.path[0] == str(deps), "sys.path must be restored as it was"
    finally:
        sys.path.remove(str(deps))
    assert kept == [f"{PKG} 2.5"]


@pytest.mark.parametrize("version,floor,ok", [
    ("19.0.1", "14", True), ("14", "14", True), ("13.9", "14", False),
    ("1.26.4", "1.24", True), ("1.23.5", "1.24", False), ("2.0.6", "2.0", True),
    ("2.1.0rc1", "2.0", True), ("", "1.0", False),
])
def test_meets_floor(version, floor, ok):
    assert host_libs.meets_floor(version, floor) is ok


def test_pins_always_reach_pip():
    reqs = ["numpy>=1.23.0", "infrared-sdk[geodata]==1.0.0", "pyarrow==24.0.0"]
    assert deps_bootstrap._with_pins(["infrared-sdk[geodata]==1.0.0"], reqs) == [
        "infrared-sdk[geodata]==1.0.0", "pyarrow==24.0.0",
    ]


def test_floors_are_not_below_the_sdk_own():
    """An SDK bump that raises a floor must raise ours too."""
    try:
        requires = importlib.metadata.requires("infrared-sdk") or []
    except importlib.metadata.PackageNotFoundError:
        pytest.skip("infrared-sdk is not installed here")
    sdk_floors = {}
    for line in requires:
        m = re.match(r"(numpy|pyarrow|shapely)\s*>=\s*([\d.]+)", line)
        if m and "python_full_version <" not in line:
            sdk_floors[m.group(1)] = m.group(2)
    ours = {name: floor for name, floor, _ in host_libs.HOST_PACKAGES}
    for name, floor in sdk_floors.items():
        assert host_libs.meets_floor(ours[name], floor), (
            f"host_libs accepts {name} {ours[name]}, the SDK needs >= {floor}"
        )


def _ext(name):
    from importlib.machinery import EXTENSION_SUFFIXES
    return name + EXTENSION_SUFFIXES[0]


def test_a_host_copy_without_its_compiled_modules_is_never_imported(two_copies, monkeypatch):
    """A pyarrow without _dataset must be refused from disk, before its native
    library loads next to the pinned copy's (review of #81)."""
    host, deps = two_copies
    _package(host, "2.5")
    (host / PKG / "__init__.py").write_text("raise AssertionError('imported')\n", encoding="utf-8")
    (host / PKG / _ext("_compute")).write_bytes(b"")
    monkeypatch.setattr(host_libs, "NATIVE_MODULES", {PKG: ("_dataset", "_compute")})

    assert host_libs.adopt_host_libs(str(deps)) == []
    assert PKG not in sys.modules
    assert PKG in host_libs._REJECTED
    assert _import_after_deps_go_first(deps) == "9.0"


def test_a_host_copy_with_its_compiled_modules_is_probed(two_copies, monkeypatch):
    host, deps = two_copies
    _package(host, "2.5")
    for mod in ("_dataset", "_compute"):
        (host / PKG / _ext(mod)).write_bytes(b"")
    monkeypatch.setattr(host_libs, "NATIVE_MODULES", {PKG: ("_dataset", "_compute")})

    assert host_libs.adopt_host_libs(str(deps)) == [f"{PKG} 2.5"]


def test_the_qgis_pyarrow_has_its_compiled_modules(qgis_app):
    """The real host copy passes the disk check, or INF-1312 would be back."""
    pytest.importorskip("pyarrow")
    assert host_libs._native_missing("pyarrow") == []


def test_a_refused_package_is_missing_without_being_imported(two_copies):
    """On a fresh install the deps folder is empty, so importing a refused host
    copy to see whether it is missing would load its native library after all
    (review of #82)."""
    host, deps = two_copies
    _package(host, "2.5")
    (host / PKG / "__init__.py").write_text("raise AssertionError('imported')\n", encoding="utf-8")

    assert deps_bootstrap._find_missing([f"{PKG}==9.0"], skip=[PKG]) == [f"{PKG}==9.0"]
    assert PKG not in sys.modules
