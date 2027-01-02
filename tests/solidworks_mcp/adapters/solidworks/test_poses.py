"""Check an assembly's configurations reopen in their saved poses (``poses``).

The fakes follow the 2026-12-15 probe (com-api-pitfalls #121): each
configuration keeps its own component placements through a save and reopen;
the check reads every configuration before saving and after reopening.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import poses as ps

# ---- pure helpers ------------------------------------------------------------------


def _at(x: float, axes: dict[str, list[float]] | None = None) -> dict[str, Any]:
    return {
        "origin_mm": [x, 0.0, 0.0],
        "rotation_deg": [0.0, 0.0, 0.0],
        "axes": axes or {"x": [1.0, 0, 0], "y": [0, 1.0, 0], "z": [0, 0, 1.0]},
    }


def test_tolerance_request() -> None:
    assert ps.tolerance_request(None) == 0.01
    assert ps.tolerance_request(2) == 2.0
    for bad in (0, -1, True, "1", float("nan")):
        with pytest.raises(ValueError, match="tolerance_mm must be a positive"):
            ps.tolerance_request(bad)


def test_changes() -> None:
    turned = _at(0.0, {"x": [0, 1.0, 0], "y": [-1.0, 0, 0], "z": [0, 0, 1.0]})
    before = {
        "Default": {"a": _at(0.0), "b": _at(5.0)},
        "PoseB": {"a": _at(0.0), "b": _at(5.0), "gone": _at(1.0)},
        "Lost": {"a": _at(0.0)},
    }
    after = {
        "Default": {"a": _at(0.005), "b": _at(5.0)},
        "PoseB": {"a": turned, "b": _at(9.0), "new": _at(2.0)},
    }

    found = ps.changes(before, after, 0.01)

    assert list(found) == ["Lost", "PoseB"]
    assert found["Lost"] == [
        {
            "component": "a",
            "saved": {"origin_mm": [0.0, 0.0, 0.0], "rotation_deg": [0.0, 0.0, 0.0]},
            "reopened": None,
        }
    ]
    assert [r["component"] for r in found["PoseB"]] == ["a", "b", "gone", "new"]
    assert found["PoseB"][1]["reopened"]["origin_mm"] == [9.0, 0.0, 0.0]
    assert found["PoseB"][3]["saved"] is None


def test_summary() -> None:
    good = {
        "file": "a.SLDASM",
        "configurations": ["Default", "PoseB"],
        "all_match": True,
    }
    bad = {
        "file": "a.SLDASM",
        "all_match": False,
        "changed": {"PoseB": [{"component": "arm-1"}, {"component": "arm-2"}]},
    }

    assert ps.summary(good) == (
        "All 2 configuration(s) of a.SLDASM reopened in their saved poses "
        "(Default, PoseB)"
    )
    assert ps.summary(bad) == "Poses changed on reopening a.SLDASM: PoseB: arm-1, arm-2"


# ---- fake COM ----------------------------------------------------------------------

_ACTIVE = ["Default"]


class _Transform:
    def __init__(self, x_mm: float | None) -> None:
        self.ArrayData = (
            None
            if x_mm is None
            else (1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0, x_mm / 1000.0, 0, 0, 1.0)
        )


class _Comp:
    def __init__(self, x_mm: float | None) -> None:
        self.Transform2 = _Transform(x_mm)


class _Config:
    @property
    def Name(self) -> str:  # noqa: N802
        return _ACTIVE[0]


class _Manager:
    ActiveConfiguration = _Config()


class _Assembly:
    ConfigurationManager = _Manager()

    def __init__(self) -> None:
        self.path = "C:/work/arm.SLDASM"
        self.configs = ["Default", "PoseB"]
        self.x = {
            "Default": {"arm-1": 0.0, "arm-2": 30.0},
            "PoseB": {"arm-1": 0.0, "arm-2": 60.0},
        }

    def GetPathName(self) -> str:  # noqa: N802
        return self.path

    def GetConfigurationNames(self) -> list[str]:  # noqa: N802
        return list(self.configs)

    def ShowConfiguration2(self, name: str) -> bool:  # noqa: N802
        _ACTIVE[0] = name
        return True

    def pairs(self) -> list[tuple[str, Any]]:
        shown = self.x[_ACTIVE[0]]
        return [
            *((n, _Comp(x)) for n, x in shown.items()),
            ("hidden-1", None),
            ("broken-1", _Comp(None)),
        ]


class _Mixin(ps.SolidWorksPosesMixin):
    def __init__(self) -> None:
        self.currentModel = _Assembly()
        self.calls: list[str] = []
        self.fail: str | None = None
        self.on_reopen: Any = None
        self.guard: Any = None

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )

    def _assembly_guard(self, tool: str) -> Any:
        return self.guard

    async def _step(self, name: str) -> Any:
        self.calls.append(name)
        if self.fail == name:
            return AdapterResult(status=AdapterResultStatus.ERROR, error="refused")
        return AdapterResult(status=AdapterResultStatus.SUCCESS)

    async def save_file(self, file_path: str | None = None) -> Any:
        return await self._step("save")

    async def close_model(self, save: bool = False) -> Any:
        return await self._step("close")

    async def open_model(self, file_path: str) -> Any:
        _ACTIVE[0] = "Default"
        if self.on_reopen:
            self.on_reopen(self.currentModel)
        return await self._step(f"open {file_path}")


@pytest.fixture
def asm(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(
        io, "_component_pairs", lambda adapter, assembly: assembly.pairs()
    )
    _ACTIVE[0] = "PoseB"
    return _Mixin()


@pytest.mark.asyncio
async def test_every_pose_comes_back(asm: _Mixin) -> None:
    result = await asm.verify_configuration_poses()

    assert result.is_success, result.error
    data = result.data
    assert asm.calls == ["save", "close", "open C:/work/arm.SLDASM"]
    assert data["all_match"] is True and data["changed"] == {}
    assert data["reopened_in"] == "Default"
    assert data["active"] == "PoseB"  # the one active before is active again
    assert _ACTIVE[0] == "PoseB"
    assert data["configurations"] == ["Default", "PoseB"]
    assert data["tolerance_mm"] == 0.01
    assert data["poses"]["PoseB"]["arm-2"] == {
        "origin_mm": [60.0, 0.0, 0.0],
        "rotation_deg": [0.0, 0.0, 0.0],
    }
    assert set(data["poses"]["Default"]) == {"arm-1", "arm-2"}


@pytest.mark.asyncio
async def test_a_pose_that_did_not_survive(asm: _Mixin) -> None:
    def lose(doc: _Assembly) -> None:
        doc.x["PoseB"] = dict(doc.x["Default"])

    asm.on_reopen = lose

    result = await asm.verify_configuration_poses(tolerance_mm=0.5)

    assert result.data["all_match"] is False
    assert result.data["changed"] == {
        "PoseB": [
            {
                "component": "arm-2",
                "saved": {
                    "origin_mm": [60.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                },
                "reopened": {
                    "origin_mm": [30.0, 0.0, 0.0],
                    "rotation_deg": [0.0, 0.0, 0.0],
                },
            }
        ]
    }


@pytest.mark.asyncio
async def test_a_configuration_gone_after_reopening(asm: _Mixin) -> None:
    def drop(doc: _Assembly) -> None:
        doc.configs = ["Default"]

    asm.on_reopen = drop

    result = await asm.verify_configuration_poses()

    assert result.data["configurations"] == ["Default"]
    assert list(result.data["changed"]) == ["PoseB"]
    assert result.data["active"] == "Default"


@pytest.mark.asyncio
async def test_refusals(asm: _Mixin) -> None:
    bad = await asm.verify_configuration_poses(tolerance_mm=0)
    asm.guard = AdapterResult(status=AdapterResultStatus.ERROR, error="no assembly")
    guarded = await asm.verify_configuration_poses()
    asm.guard = None
    asm.currentModel.path = ""
    unsaved = await asm.verify_configuration_poses()
    asm.currentModel.path = "C:/work/arm.SLDASM"
    asm.fail = "close"
    closing = await asm.verify_configuration_poses()

    assert "tolerance_mm must be a positive" in (bad.error or "")
    assert guarded.error == "no assembly"
    assert unsaved.error.startswith("The assembly has never been saved")
    assert closing.error == (
        "Could not close C:/work/arm.SLDASM to check its poses: refused"
    )
    assert asm.calls == ["save", "close"]


def test_unread_components_are_not_matching_poses(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Nothing read before and after the reopening compared as "all match"."""
    from types import SimpleNamespace

    from solidworks_mcp.adapters.solidworks import io

    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)

    def attempt(fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    adapter = SimpleNamespace(currentModel=SimpleNamespace(), _attempt=attempt)
    with pytest.raises(RuntimeError, match="did not give the assembly's components"):
        ps.placements(adapter)
    adapter.currentModel.GetComponentCount = lambda top: 0
    assert ps.placements(adapter) == {}
