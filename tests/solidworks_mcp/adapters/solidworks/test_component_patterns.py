"""Pattern and mirror assembly components (``component_patterns``), pure and over fake COM.

The fakes follow the 2026-12-06 probes (com-api-pitfalls #81): components
on mark 1 and the edge on mark 2 for the patterns; ``MirrorComponents3``
for copies; new instances found by comparing the components before and
after.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import component_mass, io
from solidworks_mcp.adapters.solidworks import component_patterns as cp

# ---- pure helpers ------------------------------------------------------------------


def test_requests() -> None:
    assert cp.components_request([" a-1 ", "b-1"]) == ["a-1", "b-1"]
    for bad in ([], "a-1", [""], [3]):
        with pytest.raises(ValueError, match="components must be"):
            cp.components_request(bad)
    assert cp.edge_point((1, 2, 3), "edge_point_mm") == [1.0, 2.0, 3.0]
    with pytest.raises(ValueError, match="edge_point_mm must be a point"):
        cp.edge_point([1, 2], "edge_point_mm")
    assert cp.count_request(3) == 3
    for bad in (1, 1001, True, 2.0):
        with pytest.raises(ValueError, match="count must be"):
            cp.count_request(bad)
    assert cp.positive(60, "spacing_mm") == 60.0
    with pytest.raises(ValueError, match="spacing_mm must be above 0."):
        cp.positive(0, "spacing_mm")
    with pytest.raises(ValueError, match="angle_deg must be above 0 and at most 360"):
        cp.positive(400, "angle_deg", 360.0)
    assert cp.plane_name(" Right Plane ") == "Right Plane"
    with pytest.raises(ValueError, match="plane must be"):
        cp.plane_name("")
    assert cp.pick(["A-1", "b-1"], ["a-1"]) == ["A-1"]
    with pytest.raises(
        LookupError, match="No component named 'x'; the assembly has: no components"
    ):
        cp.pick([], ["x"])


# ---- fake COM ----------------------------------------------------------------------


class _Comp:
    def __init__(self, asm: _Asm, name: str, centre: list[float]) -> None:
        self.asm, self.name, self.centre = asm, name, centre

    def Select4(self, append: bool, data: Any, mode: bool) -> bool:  # noqa: N802
        if self.asm.refuse_select:
            return False
        self.asm.picked.append((data.Mark, self))
        return True


class _Data:
    Mark = 0


class _Manager:
    def CreateSelectData(self) -> _Data:  # noqa: N802
        return _Data()


class _Ext:
    def __init__(self, asm: _Asm) -> None:
        self.asm = asm

    def SelectByID2(self, name, kind, x, y, z, append, mark, callout, opt):  # noqa: N802, ANN001, ANN201
        if self.asm.no_edge:
            return False
        self.asm.edge = (round(x * 1000), round(y * 1000), round(z * 1000), mark)
        return True


class _FM:
    def __init__(self, asm: _Asm) -> None:
        self.asm = asm

    def _copy(self, count: int, step: list[float]) -> Any:
        if self.asm.silent:
            return object()
        for _, comp in [p for p in self.asm.picked if p[0] == 1]:
            for i in range(1, count):
                c = [comp.centre[k] + i * step[k] for k in range(3)]
                self.asm.add(f"{comp.name.split('-')[0]}-{len(self.asm.comps) + 1}", c)
        return object()

    def FeatureLinearPattern5(self, n, spacing, *rest):  # noqa: N802, ANN001, ANN201
        self.asm.calls.append(("linear", n, round(spacing * 1000, 3), rest[2]))
        return self._copy(n, [-spacing * 1000, 0, 0])

    def FeatureCircularPattern5(self, n, angle, *rest):  # noqa: N802, ANN001, ANN201
        self.asm.calls.append(("circular", n, round(angle, 4)))
        return self._copy(n, [0, 10, 0])


class _Feature:
    Name = "LocalLPattern1"


class _Asm:
    def __init__(self) -> None:
        self.comps: list[_Comp] = []
        self.picked: list[Any] = []
        self.calls: list[Any] = []
        self.edge: Any = None
        self.refuse_select = self.no_edge = self.silent = self.no_plane = False
        self.SelectionManager = _Manager()
        self.Extension = _Ext(self)
        self.FeatureManager = _FM(self)
        self.add("block-1", [0.0, 0.0, 0.0])

    def add(self, name: str, centre: list[float]) -> None:
        self.comps.append(_Comp(self, name, centre))

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.picked = []

    def FeatureByName(self, name: str) -> Any:  # noqa: N802
        return None if self.no_plane else ("plane", name)

    def FeatureByPositionReverse(self, i: int) -> _Feature:  # noqa: N802
        return _Feature()

    def MirrorComponents3(self, plane, comps, orient, *rest):  # noqa: N802, ANN001, ANN201
        if not self.silent:
            for comp in comps.value:
                self.add(
                    f"{comp.name.split('-')[0]}-{len(self.comps) + 1}",
                    [-v for v in comp.centre],
                )
        return ()


class _Mixin(cp.SolidWorksComponentPatternsMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Asm()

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


class _Props:
    def __init__(self, comp: _Comp) -> None:
        self.CenterOfMass = tuple(v / 1000.0 for v in comp.centre)


@pytest.fixture
def assembly(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setitem(
        sys.modules,
        "pythoncom",
        types.SimpleNamespace(VT_DISPATCH=9, VT_ARRAY=0x2000, VT_I4=3),
    )
    client = types.SimpleNamespace(
        VARIANT=lambda kind, value: types.SimpleNamespace(value=value)
    )
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    monkeypatch.setattr(
        io,
        "_component_pairs",
        lambda adapter, asm: [(c.name, c) for c in asm.comps] + [("x", None)],
    )
    monkeypatch.setattr(
        component_mass, "measure", lambda adapter, ext, items: _Props(items[0])
    )
    return _Mixin()


@pytest.mark.asyncio
async def test_linear(assembly: _Mixin) -> None:
    asm = assembly.currentModel

    made = await assembly.pattern_components_linear(
        ["BLOCK-1"], [0, 15, 10], 3, 60, True
    )

    assert made.data["added"] == {
        "block-2": [-60.0, 0.0, 0.0],
        "block-3": [-120.0, 0.0, 0.0],
    }
    assert made.data["feature"] == "LocalLPattern1" and made.data["seed"] == ["block-1"]
    assert asm.calls == [("linear", 3, 60.0, True)] and asm.edge == (0, 15, 10, 2)


@pytest.mark.asyncio
async def test_circular_and_mirror(assembly: _Mixin) -> None:
    turned = await assembly.pattern_components_circular(["block-1"], [20, 15, 0], 4)
    assembly.currentModel = _Asm()
    assembly.currentModel.comps[0].centre = [50.0, 0.0, 0.0]
    mirrored = await assembly.mirror_components(["block-1"], "Right Plane")

    assert turned.data["count"] == 4 and len(turned.data["added"]) == 3
    assert mirrored.data["added"] == {"block-2": [-50.0, -0.0, -0.0]}
    assert mirrored.data["plane"] == "Right Plane"


@pytest.mark.asyncio
async def test_refusals(assembly: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    asm = assembly.currentModel

    bad = await assembly.pattern_components_linear([], [0, 0, 0], 3, 60)
    bad_c = await assembly.pattern_components_circular(["block-1"], [0, 0, 0], 1)
    bad_m = await assembly.mirror_components(["block-1"], "")
    unknown = await assembly.pattern_components_linear(["nope-1"], [0, 0, 0], 3, 60)
    asm.refuse_select = True
    unselected = await assembly.pattern_components_linear(["block-1"], [0, 0, 0], 3, 60)
    asm.refuse_select, asm.no_edge = False, True
    off = await assembly.pattern_components_linear(["block-1"], [0, 0, 0], 3, 60)
    asm.no_edge, asm.silent = False, True
    silent = await assembly.pattern_components_linear(["block-1"], [0, 0, 0], 3, 60)
    silent_m = await assembly.mirror_components(["block-1"], "Right Plane")
    asm.no_plane = True
    no_plane = await assembly.mirror_components(["block-1"], "Side Plane")
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    part = await assembly.mirror_components(["block-1"], "Right Plane")
    assembly.currentModel = None
    nothing = await assembly.mirror_components(["block-1"], "Right Plane")

    assert "components must be" in (bad.error or "")
    assert "count must be" in (bad_c.error or "")
    assert "plane must be" in (bad_m.error or "")
    assert "No component named 'nope-1'" in (unknown.error or "")
    assert "did not select component 'block-1'" in (unselected.error or "")
    assert "is on no edge" in (off.error or "")
    assert "did not make the linear component pattern: 0 new" in (silent.error or "")
    assert "did not mirror the components" in (silent_m.error or "")
    assert "No plane named 'Side Plane'" in (no_plane.error or "")
    assert "needs an active assembly" in (part.error or "")
    assert nothing.error == "No active model"


def test_centres_and_last_feature(assembly: _Mixin) -> None:
    class _NoCentre:
        def __getattr__(self, name: str) -> Any:
            raise RuntimeError(name)

    assert cp.centres(assembly) == {"block-1": [0.0, 0.0, 0.0]}
    assembly.currentModel.FeatureByPositionReverse = lambda i: None
    assert cp.last_feature(assembly) is None
    import solidworks_mcp.adapters.solidworks.component_mass as cm

    original = cm.measure
    cm.measure = lambda adapter, ext, items: _NoCentre()
    try:
        assert cp.centres(assembly) == {"block-1": None}
    finally:
        cm.measure = original
