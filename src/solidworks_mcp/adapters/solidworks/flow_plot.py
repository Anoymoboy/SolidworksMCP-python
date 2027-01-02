"""A colour map of a flow result on a plane, written as a PNG (add-flow-plot).

The documented Flow Simulation API has no cut-plot export. The child process
of ``flow_field`` reads values at points (about 0.2 ms each, measured on the
10 mm pipe), so a plane is sampled on a grid and drawn here: blue (low) to
red (high), grey where the plane is outside the fluid, with a colour bar on
the right (top = maximum). The PNG is written with ``zlib`` and ``struct``
only, no imaging library.
"""

from __future__ import annotations

import math
import ntpath
import os
import struct
import zlib
from typing import Any

#: Longest side of the image in pixels (default and limit).
DEFAULT_PIXELS, MAX_PIXELS = 200, 400
#: The colour bar's width and the gap before it.
_BAR, _GAP = 16, 6
_OUTSIDE = (200, 200, 200)
_BACKGROUND = (255, 255, 255)
#: The ramp: blue, cyan, green, yellow, red.
_STOPS = ((0, 0, 255), (0, 255, 255), (0, 200, 0), (255, 255, 0), (255, 0, 0))

# ---- pure helpers ------------------------------------------------------------------


def plot_request(
    plane: Any, offset_mm: Any, bounds_mm: Any, pixels: Any, output_path: Any
) -> dict[str, Any]:
    """The checked plane, bounds, size and file.

    Raises:
        ValueError: For an unknown plane, bad bounds, size or path.
    """
    from .flow_field import PLANES

    key = str(plane or "").strip().casefold().replace("-", "").replace(" ", "")
    key = {"yx": "xy", "zy": "yz", "zx": "xz"}.get(key, key)
    if key not in PLANES:
        raise ValueError("plane must be one of: xy, yz, xz.")
    if not _number(offset_mm):
        raise ValueError("offset_mm must be the plane's position along its normal, mm.")
    if (
        not isinstance(bounds_mm, (list, tuple))
        or len(bounds_mm) != 4
        or not all(_number(v) for v in bounds_mm)
        or not (bounds_mm[1] > bounds_mm[0] and bounds_mm[3] > bounds_mm[2])
    ):
        raise ValueError(
            "bounds_mm must be [u_min, u_max, v_min, v_max] in mm, each max above "
            "its min (u, v: the plane's two axes in order, e.g. x then y for xy)."
        )
    size = DEFAULT_PIXELS if pixels is None else pixels
    if (
        isinstance(size, bool)
        or not isinstance(size, int)
        or not 8 <= size <= MAX_PIXELS
    ):
        raise ValueError(f"pixels must be a whole number from 8 to {MAX_PIXELS}.")
    if not isinstance(output_path, str) or not output_path.casefold().endswith(".png"):
        raise ValueError("output_path must be a .png file path.")
    if not (ntpath.isabs(output_path) or os.path.isabs(output_path)):
        raise ValueError("output_path must be an absolute path.")
    u0, u1, v0, v1 = (float(v) for v in bounds_mm)
    scale = size / max(u1 - u0, v1 - v0)
    return {
        "plane": key,
        "offset_mm": float(offset_mm),
        "bounds_mm": [u0, u1, v0, v1],
        "width": max(2, round((u1 - u0) * scale)),
        "height": max(2, round((v1 - v0) * scale)),
        "output_path": output_path,
    }


def _number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def colour(fraction: float) -> tuple[int, int, int]:
    """The ramp's colour at ``fraction`` (0 low, 1 high, clamped)."""
    f = min(1.0, max(0.0, fraction)) * (len(_STOPS) - 1)
    i = min(int(f), len(_STOPS) - 2)
    t = f - i
    a, b = _STOPS[i], _STOPS[i + 1]
    return (
        round(a[0] + (b[0] - a[0]) * t),
        round(a[1] + (b[1] - a[1]) * t),
        round(a[2] + (b[2] - a[2]) * t),
    )


def render(grid: list[list[float | None]]) -> tuple[list[list[tuple]], dict[str, Any]]:
    """RGB rows (map, gap, colour bar) and the range drawn.

    Raises:
        ValueError: When no sample is in the fluid.
    """
    values = [v for row in grid for v in row if v is not None]
    if not values:
        raise ValueError(
            "The plane does not cut the fluid inside those bounds: move offset_mm "
            "or bounds_mm (get_flow_field gives where the fluid is)."
        )
    low, high = min(values), max(values)
    span = high - low
    height = len(grid)
    rows = []
    for j, row in enumerate(grid):
        pixels = [
            _OUTSIDE if v is None else colour(0.0 if span == 0 else (v - low) / span)
            for v in row
        ]
        bar = colour(1.0 - j / max(1, height - 1))
        rows.append(pixels + [_BACKGROUND] * _GAP + [bar] * _BAR)
    inside = len(values) / sum(len(r) for r in grid)
    return rows, {"min": low, "max": high, "in_fluid_fraction": round(inside, 4)}


def png_bytes(rows: list[list[tuple]]) -> bytes:
    """An 8-bit RGB PNG of the rows."""

    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    width, height = len(rows[0]), len(rows)
    raw = b"".join(b"\x00" + bytes(c for px in row for c in px) for row in rows)
    header = struct.pack(">IIBBBBB", width, height, 8, 2, 0, 0, 0)
    return (
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", header)
        + chunk(b"IDAT", zlib.compress(raw, 9))
        + chunk(b"IEND", b"")
    )


# ---- COM side ---------------------------------------------------------------------


class SolidWorksFlowPlotMixin:
    """Colour maps of flow results."""

    currentModel: Any
    _flow: Any

    async def export_flow_plot(
        self,
        quantity: str,
        plane: str,
        offset_mm: float,
        bounds_mm: list[float],
        output_path: str,
        pixels: int | None = None,
        project: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.export_flow_plot``."""
        from .flow_field import QUANTITIES, field_request, run_child
        from .flow_simulation import call, flow_doc_problem
        from .simulation import _invalid

        try:
            request = field_request([quantity], None)
            grid = plot_request(plane, offset_mm, bounds_mm, pixels, output_path)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "export_flow_plot")
        if failure:
            return failure

        def _plot(sess: Any) -> dict[str, Any]:
            target = sess.project(project)
            check = sess.check_results(target)
            answer = run_child(sess.part_path(), sess.year(), {**request, "grid": grid})
            rows, drawn = render(answer["grid"])
            with open(grid["output_path"], "wb") as handle:
                handle.write(png_bytes(rows))
            name = request["quantities"][0]
            return {
                "project": str(call(target, "Name")),
                "path": grid["output_path"],
                "quantity": name,
                "unit": QUANTITIES[name][1],
                **drawn,
                "plane": grid["plane"],
                "offset_mm": grid["offset_mm"],
                "bounds_mm": grid["bounds_mm"],
                "width": grid["width"],
                "height": grid["height"],
                "result_file": answer.get("result_file"),
                **check,
            }

        return self._flow("export_flow_plot", _plot)
