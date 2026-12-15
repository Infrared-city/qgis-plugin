"""The armed single-tile pick: the 512 m box a run will be submitted as.

The "Select tile" toolbar action is a TOGGLE, and this module is what it
reflects: pressed means a box is armed here. Both the simulation and the
ground-material dialogs read it, and a run submitted from an armed box goes
through ``analyses.execute`` as ONE job instead of the area tiler, which steps
every 256 m and would turn a 512 m box into four.

**The BOX is stored, not the buildings.** A pick used to select the buildings
inside it on the active layer, and their convex hull is not the box:
``selectByRect`` takes whole features, so a building straddling an edge pulls
the hull past it — measured at 617 x 586 m for a 512 m pick, which the tiler
charges nine jobs for. The box is what lives here, and it is what the map shows:
:mod:`tile_box_layer` draws it on a layer of its own. The pick no longer depends
on the active layer at all; the buildings are chosen in the Run dialog.

**Only the user ends the mode**: by releasing the toolbar toggle, or deleting or
unticking the box layer (plugin unload clears it too). One safety exception: a
saved API key that differs from the previous one ends it, so a tile cannot carry
into runs billed to another account. A run or a fetch does not, so several
analyses can run on one tile without re-picking. It used to end at every run,
because an armed tile nothing on the map showed is how a forgotten pick
silently shrank a later ground-material fetch; the yellow box layer and the
pressed toggle now show it the whole time (INF-1323).

Anything that changes the armed state notifies :func:`subscribe` listeners, so
the toolbar toggle stays in step without every caller having to know it exists.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Callable, List, Optional, Tuple

from ..infrared_logger import logger


@dataclass(frozen=True)
class SingleTileSelection:
    """An immutable snapshot of a picked 512x512 m tile (WGS84)."""

    polygon: dict          # GeoJSON Polygon for the 512x512 m tile (WGS84)
    center_lon: float      # clicked centre longitude (WGS84)
    center_lat: float      # clicked centre latitude (WGS84)
    bbox: Tuple[float, float, float, float]  # (west, south, east, north) WGS84
    crs: str               # always "EPSG:4326"
    #: The API key the tile was picked under. Kept in memory only, where the
    #: plugin holds the key anyway; repr=False keeps it out of any log line.
    #: Not hashed: a fast hash of a credential is what CodeQL flags as weak
    #: (py/weak-sensitive-data-hashing), and it would protect nothing here.
    api_key: str = field(default="", repr=False)


_PENDING: Optional[SingleTileSelection] = None
_LISTENERS: List[Callable[[], None]] = []


def subscribe(listener: Callable[[], None]) -> None:
    """Call *listener* whenever the armed selection appears or disappears.

    Lets the toolbar toggle mirror this state without the dialogs that clear it
    needing a reference to the action — the two stayed out of step exactly
    because keeping them in step was every caller's job.
    """
    if listener not in _LISTENERS:
        _LISTENERS.append(listener)


def _notify() -> None:
    for listener in list(_LISTENERS):
        try:
            listener()
        except Exception as e:  # noqa: BLE001 - a stale listener must not break a pick
            # Typically a QAction whose C++ half is already gone. Logged
            # rather than swallowed: a listener failing for any other reason
            # means the toolbar has stopped mirroring this state, and that is
            # exactly the drift this module exists to prevent.
            logger.debug("single-tile listener failed: %s", e)


def set_selection(
    *,
    polygon: dict,
    center_lon: float,
    center_lat: float,
    bbox,
    crs: str = "EPSG:4326",
) -> None:
    """Arm a freshly picked tile, replacing any previous one."""
    global _PENDING
    _PENDING = SingleTileSelection(
        polygon=polygon,
        center_lon=float(center_lon),
        center_lat=float(center_lat),
        bbox=tuple(bbox),  # type: ignore[arg-type]
        crs=crs,
        api_key=_current_key(),
    )
    _notify()


def peek() -> Optional[SingleTileSelection]:
    """The armed selection, or ``None``. Does not change anything."""
    return _PENDING


def _current_key() -> str:
    from .secret_manager import get_api_key

    return get_api_key()


def current() -> Optional[SingleTileSelection]:
    """The armed selection if it was picked under the API key in use now.

    What a dialog that may run or bill must read, not :func:`peek`. A tile
    picked under another key is released here, whatever changed the key: the
    Save API Key dialog releases it itself, but a key can also change outside
    it (the environment variable, another profile's settings), and a tile must
    not carry into runs billed to another account.
    """
    if _PENDING is not None and _PENDING.api_key != _current_key():
        logger.info("API key changed since the tile was picked — single-tile mode released")
        clear()
    return _PENDING


def is_armed() -> bool:
    return _PENDING is not None


def clear() -> None:
    """Disarm. Safe to call when nothing is armed."""
    global _PENDING
    was_armed = _PENDING is not None
    _PENDING = None
    if was_armed:
        _notify()
