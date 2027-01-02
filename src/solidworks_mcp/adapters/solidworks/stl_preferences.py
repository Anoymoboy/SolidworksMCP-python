"""Temporary application preferences for a single synchronous STL save."""

import math
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

from . import io
from .com_utils import flag

# swconst.tlb: swUserPreferenceIntegerValue_e, swUserPreferenceToggle_e,
# swUserPreferenceDoubleValue_e. Keys are scoped to the accessor family.
_UNITS = ("IntegerValue", 211)  # swExportStlUnits
_QUALITY = ("IntegerValue", 78)  # swSTLQuality
_BINARY = ("Toggle", 69)  # swSTLBinaryFormat
_SHOW_INFO = ("Toggle", 70)  # swSTLShowInfoOnSave: a message to answer
_ONE_FILE = ("Toggle", 72)  # swSTLComponentsIntoOneFile
_DEVIATION = ("DoubleValue", 2)  # swSTLDeviation
_ANGLE = ("DoubleValue", 3)  # swSTLAngleTolerance
_LENGTH = {"mm": 0, "cm": 1, "m": 2, "in": 3}  # swLengthUnit_e
_PRESET = {"coarse": 1, "fine": 2, "custom": 3}  # swSTLQuality_e


def model_volume(adapter: Any, doc: Any) -> float | None:
    """Prefer selection-independent part mass properties, then document volume."""
    volume = io._bodies_volume_mm3(adapter, io._solid_bodies(adapter, doc))
    if volume:
        return volume
    ext = doc.Extension
    flag(adapter, ext, "CreateMassProperty2")
    props = adapter._attempt(lambda: ext.CreateMassProperty2())
    return adapter._attempt(lambda: float(props.Volume) * 1e9)


@contextmanager
def temporary(app: Any, options: dict[str, Any] | None) -> Iterator[None]:
    """Snapshot before any mutation. Restore every preference even after a failed set.

    An assembly is always written to one file, without a message afterwards.
    Without ``options`` the units and the mesh stay as the user has them.

    Raises:
        RuntimeError: A preference was not read, set or put back. An error from
            the block comes first in the message and is its cause.
    """
    wanted: dict[tuple[str, int], Any] = {_ONE_FILE: True, _SHOW_INFO: False}
    touched = [*wanted]
    if options is not None:
        preset = options["quality"]
        wanted |= {
            _UNITS: _LENGTH[options["units"]],
            _BINARY: options["binary"],
            _QUALITY: _PRESET[preset],
        }
        if preset == "custom":
            wanted[_DEVIATION] = options["deviation_mm"] / 1000
            wanted[_ANGLE] = math.radians(options["angle_deg"])
        # A preset change can also affect the two custom tolerances.
        touched += [_UNITS, _BINARY, _DEVIATION, _ANGLE, _QUALITY]

    accessors = {
        "IntegerValue": (
            app.GetUserPreferenceIntegerValue,
            app.SetUserPreferenceIntegerValue,
        ),
        "DoubleValue": (
            app.GetUserPreferenceDoubleValue,
            app.SetUserPreferenceDoubleValue,
        ),
        "Toggle": (app.GetUserPreferenceToggle, app.SetUserPreferenceToggle),
    }

    def read(key: tuple[str, int]) -> Any:
        family, index = key
        value = accessors[family][0](index)
        if value is None:
            raise RuntimeError(f"STL preference {key} could not be read")
        return value

    def apply(key: tuple[str, int], value: float) -> None:
        family, index = key
        ok = accessors[family][1](index, value)
        actual = read(key)
        # SetUserPreferenceToggle is void (returns None): trust the readback.
        if ok is False or not math.isclose(actual, value, rel_tol=1e-8):
            raise RuntimeError(f"STL preference {key} rejected {value} (read {actual})")

    saved = {key: read(key) for key in touched}

    def restore() -> str:
        failures = []
        for key, value in saved.items():
            try:
                if key in wanted or read(key) != value:
                    apply(key, value)
            except Exception as exc:
                failures.append(f"{key}: {exc}")
        if not failures:
            return ""
        return "STL preference restore failed: " + ", ".join(failures)

    try:
        for key, value in wanted.items():
            apply(key, value)
        yield
    except BaseException as exc:
        if failed := restore():
            raise RuntimeError(f"{exc} {failed}") from exc
        raise
    if failed := restore():
        raise RuntimeError(failed)
