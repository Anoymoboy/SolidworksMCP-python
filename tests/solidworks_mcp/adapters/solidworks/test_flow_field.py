"""Flow results anywhere (``flow_field``): requests, the child process, parsing.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #85): a handler
loaded from the results file reads points with ``Evaluate2(marker)``; a
point outside the fluid raises when its evaluator is made.
"""

from __future__ import annotations

import json
import runpy
import subprocess
import sys
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import flow_field as ff

# ---- pure helpers ------------------------------------------------------------------


def test_field_request() -> None:
    assert ff.field_request(None, None) == {
        "quantities": ["pressure", "velocity"],
        "points_mm": [],
    }
    made = ff.field_request(" Velocity X", [(0, 150, 0)])
    assert made == {"quantities": ["velocity_x"], "points_mm": [[0.0, 150.0, 0.0]]}
    assert ff.field_request(["velocity", "Velocity"], [])["quantities"] == ["velocity"]
    for args, message in (
        (([], None), "quantities must be a list of"),
        ((["swirl"], None), "not 'swirl'"),
        ((None, [[0, 0]]), "points_mm\\[0\\] must be"),
        ((None, [[0, 0, True]]), "points_mm\\[0\\] must be"),
        ((None, [[0, 0, float("inf")]]), "points_mm\\[0\\] must be"),
        ((None, [[0, 0, 0]] * 201), "at most 200"),
    ):
        with pytest.raises(ValueError, match=message):
            ff.field_request(*args)


def test_latest_result_and_answers() -> None:
    assert ff.latest_result([("r_000000.fld", 0), ("1.fld", 46), ("2.fld", 12)]) == (
        "1.fld"
    )
    assert ff.latest_result([("r_000000.fld", 0)]) is None
    assert ff.parse_answer("noise\n" + ff.MARKER + '{"points": []}\n') == {"points": []}
    with pytest.raises(RuntimeError, match="bad file"):
        ff.parse_answer(ff.MARKER + '{"error": "bad file"}')
    with pytest.raises(RuntimeError, match="did not read the results file"):
        ff.parse_answer("initializing global objects\n")


# ---- the child's reading -------------------------------------------------------------


class _Probe:
    def __init__(self, values: dict[int, float]) -> None:
        self.values = values

    def Evaluate2(self, marker: int) -> tuple[bool, float]:  # noqa: N802
        return (marker in self.values, self.values.get(marker, 0.0))


class _Results:
    def __init__(self) -> None:
        self.points: list[tuple[float, ...]] = []

    def GetParameterMinMax(self, marker: int) -> tuple[float, float]:  # noqa: N802
        return (0.0, 0.0201) if marker == 5 else (101325.0, 101325.8)

    def GetLocationofParameterMinimum(self, marker: int) -> tuple[Any, ...]:  # noqa: N802
        return (1, 0.004, 0.2, 0.0)

    def GetLocationofParameterMaximum(self, marker: int) -> tuple[Any, ...]:  # noqa: N802
        return (1, 0.0, 0.15, 0.0)

    def CreateParametersEvaluatorAtPoint(self, x, y, z, interpolate):  # noqa: ANN001, ANN201, N802
        self.points.append((x, y, z, interpolate))
        if abs(x) > 0.005:
            raise RuntimeError("outside the fluid")
        return _Probe({5: 0.02})


class _Info:
    def __init__(self, path: str, iterations: Any) -> None:
        self.path, self.iterations = path, iterations

    def GetPathToFDAResultFile(self) -> str:  # noqa: N802
        return self.path

    def GetIterationsNumber(self) -> int:  # noqa: N802
        if self.iterations is None:
            raise RuntimeError("unreadable")
        return self.iterations


class _Enum:
    def __init__(self, items: list[Any]) -> None:
        self.items, self.i = list(items), 0

    def Reset(self) -> None:  # noqa: N802
        self.i = 0

    def Next(self) -> Any:  # noqa: N802
        self.i += 1
        return self.items[self.i - 1] if self.i <= len(self.items) else None


class _Project:
    def __init__(self, files: list[_Info] | None) -> None:
        self.files = files

    def EnumFDAResultFiles(self) -> _Enum | None:  # noqa: N802
        return None if self.files is None else _Enum(self.files)


class _Doc:
    def __init__(self, path: str, project: _Project) -> None:
        self.path, self.project = path, project

    def GetPathName(self) -> str:  # noqa: N802
        return self.path

    def GetActiveProject(self) -> _Project:  # noqa: N802
        return self.project


class _App:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def ActiveDocument(self) -> _Doc:  # noqa: N802
        return self.doc


_SOLVED = [_Info("r_000000.fld", 0), _Info("x.fld", None), _Info("1.fld", 46)]


class _Api:
    def __init__(
        self,
        loads: bool = True,
        results: Any = "default",
        files: list[_Info] | None = _SOLVED,
        active: str = "C:\\w\\pipe.SLDPRT",
    ) -> None:
        self.loads = loads
        self.results = _Results() if results == "default" else results
        self.doc = _Doc(active, _Project(files))
        self.unloaded = False
        self.loaded: list[str] = []

    def LoadProductAPI2(self, product: str, year: str) -> bool:  # noqa: N802
        return self.loads

    def Attach2RunningObject(self) -> _App:  # noqa: N802
        return _App(self.doc)

    def LoadFDAResultFile(self, path: str, flag: bool) -> Any:  # noqa: N802
        self.loaded.append(path)
        return self.results

    def UnloadProductAPI(self) -> None:  # noqa: N802
        self.unloaded = True


PART = "C:\\w\\pipe.SLDPRT"


def test_read_field() -> None:
    api = _Api()
    request = ff.field_request(["velocity", "pressure"], [[0, 150, 0], [10, 100, 0]])

    got = ff.read_field(api, PART, "2025", request)

    assert got["result_file"] == "1.fld" and api.loaded == ["1.fld"]
    assert got["quantities"]["velocity"] == {
        "unit": "m/s",
        "min": 0.0,
        "max": 0.0201,
        "min_at_mm": [4.0, 200.0, 0.0],
        "max_at_mm": [0.0, 150.0, 0.0],
    }
    assert got["points"] == [
        {
            "point_mm": [0.0, 150.0, 0.0],
            "in_fluid": True,
            "velocity": 0.02,
            "pressure": None,
        },
        {
            "point_mm": [10.0, 100.0, 0.0],
            "in_fluid": False,
            "velocity": None,
            "pressure": None,
        },
    ]
    assert api.results.points[0] == (0.0, 0.15, 0.0, True) and api.unloaded


def test_read_field_failures() -> None:
    request = ff.field_request(None, None)
    with pytest.raises(RuntimeError, match="not available"):
        ff.read_field(_Api(loads=False), PART, "2025", request)
    with pytest.raises(RuntimeError, match="could not load 1.fld"):
        ff.read_field(_Api(results=None), PART, "2025", request)
    with pytest.raises(RuntimeError, match="active SOLIDWORKS document changed"):
        ff.read_field(_Api(active="C:\\w\\other.SLDPRT"), PART, "2025", request)
    for files in (None, [_Info("r_000000.fld", 0)]):
        with pytest.raises(ff.NoResultsError, match="has no results"):
            ff.read_field(_Api(files=files), PART, "2025", request)


def _win32(monkeypatch: pytest.MonkeyPatch, api: Any) -> None:
    client = SimpleNamespace(Dispatch=lambda name: api)
    monkeypatch.setitem(sys.modules, "win32com", SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setitem(
        sys.modules, "pythoncom", SimpleNamespace(CoInitialize=lambda: None)
    )


def test_main_prints_one_answer_line(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _win32(monkeypatch, _Api())
    request = json.dumps(ff.field_request(["velocity"], [[0, 150, 0]]))

    assert ff.main([PART, "2025", request]) == 0
    ok = ff.parse_answer(capsys.readouterr().out)
    _win32(monkeypatch, _Api(loads=False))
    ff.main([PART, "2025", request])
    failed = capsys.readouterr().out
    _win32(monkeypatch, _Api(files=None))
    ff.main([PART, "2025", request])
    unsolved = capsys.readouterr().out

    assert ok["points"][0]["velocity"] == 0.02
    with pytest.raises(RuntimeError, match="could not read the results: SOLIDWORKS"):
        ff.parse_answer(failed)
    with pytest.raises(RuntimeError, match="^The flow project has no results"):
        ff.parse_answer(unsolved)


def test_run_as_a_module(
    monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _win32(monkeypatch, _Api())
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "flow_field",
            PART,
            "2025",
            '{"quantities": ["velocity"], "points_mm": []}',
        ],
    )
    monkeypatch.delitem(
        sys.modules, "solidworks_mcp.adapters.solidworks.flow_field", raising=False
    )

    with pytest.raises(SystemExit) as done:
        runpy.run_module(
            "solidworks_mcp.adapters.solidworks.flow_field", run_name="__main__"
        )

    assert done.value.code == 0
    assert "velocity" in ff.parse_answer(capsys.readouterr().out)["quantities"]


def test_run_child(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[dict[str, Any]] = []

    def run(args, **kwargs):  # noqa: ANN001, ANN003, ANN202
        calls.append({"args": args, **kwargs})
        return SimpleNamespace(stdout="log line\n" + ff.MARKER + '{"points": []}\n')

    monkeypatch.setattr(ff.subprocess, "run", run)

    assert ff.run_child(PART, "2025", {"quantities": ["velocity"]}) == {"points": []}
    sent = calls[0]
    assert sent["args"][1:4] == [
        "-m",
        "solidworks_mcp.adapters.solidworks.flow_field",
        PART,
    ]
    assert sent["stdin"] is subprocess.DEVNULL and sent["capture_output"] is True

    def slow(args, **kwargs):  # noqa: ANN001, ANN003, ANN202
        raise subprocess.TimeoutExpired(args, 300)

    monkeypatch.setattr(ff.subprocess, "run", slow)
    with pytest.raises(RuntimeError, match="took over 300 s"):
        ff.run_child("1.fld", "2025", {})
    monkeypatch.setattr(
        ff.subprocess, "run", lambda args, **kw: SimpleNamespace(stdout=None)
    )
    with pytest.raises(RuntimeError, match="did not read"):
        ff.run_child("1.fld", "2025", {})


def test_grid_points_cover_each_plane() -> None:
    grid = {
        "plane": "xy",
        "offset_mm": 5.0,
        "bounds_mm": [0, 2, 0, 4],
        "width": 2,
        "height": 2,
    }
    rows = ff.grid_points(grid)
    assert rows == [
        [[0.5, 3.0, 5.0], [1.5, 3.0, 5.0]],
        [[0.5, 1.0, 5.0], [1.5, 1.0, 5.0]],
    ]
    assert ff.grid_points({**grid, "plane": "yz"})[0][0] == [5.0, 0.5, 3.0]
    assert ff.grid_points({**grid, "plane": "xz"})[0][0] == [0.5, 5.0, 3.0]


def test_read_field_samples_a_grid() -> None:
    api = _Api()
    grid = {
        "plane": "xy",
        "offset_mm": 0.0,
        "bounds_mm": [-12, 4, 0, 2],
        "width": 2,
        "height": 1,
    }
    request = {**ff.field_request(["velocity"], None), "grid": grid}

    got = ff.read_field(api, PART, "2025", request)

    assert got["grid"] == [[None, 0.02]]
