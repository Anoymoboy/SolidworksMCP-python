"""Flow results anywhere in the fluid, read from a solved project's ``.fld`` file.

Measured live on Flow Simulation 2025 (``spikes/simulation/probe_flow_results.py``;
``com-api-pitfalls.md`` #85): a result handler from the project gives the
minimum and maximum of a quantity (``GetParameterMinMax(marker)``) but reads
0.0 at every point. Listing the result files (``EnumFDAResultFiles``)
starts the viewer's logger, which writes to standard output. One loaded from the file
(``BaseApiObject.LoadFDAResultFile(path, True)``) reads points too:
``CreateParametersEvaluatorAtPoint(x, y, z, True).Evaluate2(marker)`` returns
``(True, value)`` in SI. Loading a file prints the viewer's log from native
code to the process's standard output, which is the MCP server's protocol
channel, so it is done in a child process (``python -m`` this module) and
the answer comes back as JSON on the last line.
"""

from __future__ import annotations

import json
import math
import subprocess
import sys
from typing import Any

#: quantity -> (``FWVisualizationParametersMarkers``, unit).
QUANTITIES: dict[str, tuple[int, str]] = {
    "pressure": (0, "Pa"),
    "total_pressure": (1, "Pa"),
    "dynamic_pressure": (2, "Pa"),
    "temperature": (3, "K"),
    "fluid_temperature": (74, "K"),
    "solid_temperature": (75, "K"),
    "density": (4, "kg/m^3"),
    "velocity": (5, "m/s"),
    "velocity_x": (6, "m/s"),
    "velocity_y": (7, "m/s"),
    "velocity_z": (8, "m/s"),
    "vorticity": (107, "1/s"),
}
#: Where the child prints its answer.
MARKER = "FLOW_FIELD_JSON "
TIMEOUT_S = 300
MAX_POINTS = 200

# ---- pure helpers ------------------------------------------------------------------


def field_request(quantities: Any, points_mm: Any) -> dict[str, Any]:
    """The checked quantities and points.

    Raises:
        ValueError: For an unknown quantity or a bad point list.
    """
    if quantities is None:
        quantities = ["pressure", "velocity"]
    if isinstance(quantities, str):
        quantities = [quantities]
    if not isinstance(quantities, (list, tuple)) or not quantities:
        raise ValueError("quantities must be a list of: " + ", ".join(QUANTITIES) + ".")
    names = []
    for item in quantities:
        key = str(item or "").strip().casefold().replace(" ", "_").replace("-", "_")
        if key not in QUANTITIES:
            raise ValueError(
                f"quantities must be a list of: {', '.join(QUANTITIES)} (not {item!r})."
            )
        if key not in names:
            names.append(key)
    points = []
    for i, point in enumerate(points_mm or []):
        if (
            not isinstance(point, (list, tuple))
            or len(point) != 3
            or not all(
                isinstance(v, (int, float))
                and not isinstance(v, bool)
                and math.isfinite(v)
                for v in point
            )
        ):
            raise ValueError(f"points_mm[{i}] must be a model point [x, y, z] in mm.")
        points.append([float(v) for v in point])
    if len(points) > MAX_POINTS:
        raise ValueError(f"points_mm takes at most {MAX_POINTS} points.")
    return {"quantities": names, "points_mm": points}


def latest_result(files: list[tuple[str, int]]) -> str | None:
    """The result file of the finished solve: the most iterations wins."""
    solved = [(iterations, path) for path, iterations in files if iterations > 0]
    return max(solved)[1] if solved else None


def parse_answer(stdout: str) -> dict[str, Any]:
    """The child's JSON answer from its output.

    Raises:
        RuntimeError: When it printed none, or reported an error.
    """
    for line in reversed(stdout.splitlines()):
        if line.startswith(MARKER):
            answer = json.loads(line[len(MARKER) :])
            if "error" in answer:
                raise RuntimeError(answer["error"])
            return answer
    raise RuntimeError("Flow Simulation did not read the results file.")


def _mm(xyz: Any) -> list[float]:
    return [round(float(v) * 1000.0, 4) for v in xyz]


# ---- the child process -------------------------------------------------------------


class NoResultsError(LookupError):
    """The active flow project has not been solved (told to the agent as is)."""


def result_files(project: Any) -> list[tuple[str, int]]:
    """``(path, iterations)`` of a project's result files (child only: it logs)."""
    from .flow_simulation import call

    listed = call(project, "EnumFDAResultFiles")
    files: list[tuple[str, int]] = []
    if listed is None:
        return files
    call(listed, "Reset")
    while True:
        info = call(listed, "Next")
        if info is None:
            return files
        try:
            iterations = int(call(info, "GetIterationsNumber"))
        except Exception:  # noqa: BLE001 - an unreadable file counts as unsolved
            iterations = 0
        files.append((str(call(info, "GetPathToFDAResultFile")), iterations))


def read_field(
    api: Any, part_path: str, year: str, request: dict[str, Any]
) -> dict[str, Any]:
    """Min, max and point values of the active project's last solve (child only).

    Raises:
        RuntimeError: When the API or the file does not load, or another
            document is active.
        NoResultsError: When the active project has not been solved.
    """
    from .flow_simulation import _same_path, call

    if not api.LoadProductAPI2("Flow Simulation", year):
        raise RuntimeError("SOLIDWORKS Flow Simulation is not available.")
    doc = call(call(api, "Attach2RunningObject"), "ActiveDocument")
    if not _same_path(str(call(doc, "GetPathName") or ""), part_path):
        raise RuntimeError("The active SOLIDWORKS document changed; retry.")
    path = latest_result(result_files(call(doc, "GetActiveProject")))
    if path is None:
        raise NoResultsError(
            "The flow project has no results: run it with run_flow_project."
        )
    results = api.LoadFDAResultFile(path, True)
    if results is None:
        raise RuntimeError(f"Flow Simulation could not load {path}.")
    quantities = {}
    for name in request["quantities"]:
        marker, unit = QUANTITIES[name]
        low, high = results.GetParameterMinMax(marker)
        at_min = results.GetLocationofParameterMinimum(marker)
        at_max = results.GetLocationofParameterMaximum(marker)
        quantities[name] = {
            "unit": unit,
            "min": float(low),
            "max": float(high),
            "min_at_mm": _mm(list(at_min)[-3:]),
            "max_at_mm": _mm(list(at_max)[-3:]),
        }
    points = []
    for point in request["points_mm"]:
        probe = _probe(results, point)
        row: dict[str, Any] = {"point_mm": point, "in_fluid": probe is not None}
        for name in request["quantities"]:
            row[name] = _value(probe, QUANTITIES[name][0])
        points.append(row)
    answer: dict[str, Any] = {
        "result_file": path,
        "quantities": quantities,
        "points": points,
    }
    grid = request.get("grid")
    if grid:
        marker = QUANTITIES[request["quantities"][0]][0]
        answer["grid"] = [
            [_value(_probe(results, point), marker) for point in row]
            for row in grid_points(grid)
        ]
    call(api, "UnloadProductAPI")
    return answer


def _probe(results: Any, point_mm: list[float]) -> Any:
    """The evaluator at a point, or None outside the fluid."""
    try:
        return results.CreateParametersEvaluatorAtPoint(
            *(v / 1000.0 for v in point_mm), True
        )
    except Exception:  # noqa: BLE001 - outside the fluid: no evaluator
        return None


def _value(probe: Any, marker: int) -> float | None:
    got = None if probe is None else probe.Evaluate2(marker)
    return float(got[1]) if got and got[0] else None


#: plane -> (the u axis, the v axis, the fixed axis) as indexes of x, y, z.
PLANES = {"xy": (0, 1, 2), "yz": (1, 2, 0), "xz": (0, 2, 1)}


def grid_points(grid: dict[str, Any]) -> list[list[list[float]]]:
    """Model points (mm) of an image grid, rows from the top (largest v) down."""
    u_axis, v_axis, w_axis = PLANES[grid["plane"]]
    u0, u1, v0, v1 = grid["bounds_mm"]
    width, height = grid["width"], grid["height"]
    rows = []
    for j in range(height):
        v = v1 - (j + 0.5) * (v1 - v0) / height
        row = []
        for i in range(width):
            point = [0.0, 0.0, 0.0]
            point[u_axis] = u0 + (i + 0.5) * (u1 - u0) / width
            point[v_axis] = v
            point[w_axis] = grid["offset_mm"]
            row.append(point)
        rows.append(row)
    return rows


def main(argv: list[str]) -> int:
    """``python -m ...flow_field <part> <year> <request json>``: print the answer."""
    try:
        import pythoncom
        import win32com.client as win32

        pythoncom.CoInitialize()
        api = win32.Dispatch("NIKCommonApi2.BaseApiObject")
        answer = read_field(api, argv[0], argv[1], json.loads(argv[2]))
    except NoResultsError as exc:
        answer = {"error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - reported to the parent
        answer = {"error": f"Flow Simulation could not read the results: {exc}"}
    sys.stdout.write("\n" + MARKER + json.dumps(answer) + "\n")
    sys.stdout.flush()
    return 0


def run_child(part_path: str, year: str, request: dict[str, Any]) -> dict[str, Any]:
    """Read the active project's field in a child process.

    Listing or loading result files makes Flow Simulation's native logger
    write to standard output, the MCP server's protocol channel; the child's
    output is captured instead.

    Raises:
        RuntimeError: When the child fails or times out.
    """
    try:
        done = subprocess.run(  # noqa: S603 - our own module, fixed arguments
            [
                sys.executable,
                "-m",
                "solidworks_mcp.adapters.solidworks.flow_field",
                part_path,
                year,
                json.dumps(request),
            ],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            text=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            timeout=TIMEOUT_S,
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError(
            f"Reading the flow results took over {TIMEOUT_S} s."
        ) from None
    return parse_answer(done.stdout or "")


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
