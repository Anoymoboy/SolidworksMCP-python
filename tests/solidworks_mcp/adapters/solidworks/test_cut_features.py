"""Revolved, swept and lofted cuts (``cut_features``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #63): the sketches
are selected by name under the marks each call reads, then the cut is built
and judged by ``part_features.build_feature``.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import cut_features as cf
from solidworks_mcp.adapters.solidworks import features, io
from solidworks_mcp.adapters.solidworks import part_features as pf

# ---- pure helpers ------------------------------------------------------------------


def test_inputs() -> None:
    assert cf.cut_angle(360) == 360.0 and cf.cut_angle(0.5) == 0.5
    for bad in (0, -10, 361, True, "90", None):
        with pytest.raises(ValueError, match="angle_deg must be more than 0"):
            cf.cut_angle(bad)
    assert cf.sketch_name(" Sketch2 ", "sketch") == "Sketch2"
    for bad in ("", " ", None, 3):
        with pytest.raises(ValueError, match="path must be a sketch's name"):
            cf.sketch_name(bad, "path")


def test_sweep_inputs() -> None:
    assert cf.sweep_inputs("P", None, None) == ("P", None, None)
    assert cf.sweep_inputs("P", " Q ", None) == ("P", "Q", None)
    assert cf.sweep_inputs("P", None, 6) == ("P", None, 6.0)
    with pytest.raises(ValueError, match="not both"):
        cf.sweep_inputs("P", "Q", 6)
    with pytest.raises(ValueError, match="must be different sketches"):
        cf.sweep_inputs("P", "P", None)
    with pytest.raises(ValueError, match="circular_diameter_mm"):
        cf.sweep_inputs("P", None, 0)


def test_loft_profiles_and_missing() -> None:
    assert cf.loft_profiles(("A", " B ")) == ["A", "B"]
    for bad in (["A"], "AB", None):
        with pytest.raises(ValueError, match="two or more"):
            cf.loft_profiles(bad)
    with pytest.raises(ValueError, match="listed once"):
        cf.loft_profiles(["A", "A"])
    assert cf.missing(["A"], ["A", "B"], "lofted cut") is None
    assert cf.missing(["A", "C"], [], "lofted cut") == (
        "No sketch 'A', 'C' for the lofted cut (sketches: none)."
    )


# ---- fake COM ----------------------------------------------------------------------


class _Manager:
    def __init__(self, doc: _Part) -> None:
        self.doc = doc

    def FeatureRevolve2(self, *args: Any) -> Any:  # noqa: N802
        self.doc.calls.append(("revolve", args))
        return object()

    def InsertCutSwept5(self, *args: Any) -> Any:  # noqa: N802
        self.doc.calls.append(("sweep", args))
        return object()

    def InsertCutBlend(self, *args: Any) -> Any:  # noqa: N802
        self.doc.calls.append(("loft", args))
        return object()


class _Part:
    def __init__(self) -> None:
        self.calls: list[Any] = []
        self.sketches = ["Sketch1", "Sketch2", "Sketch3"]
        self.selectable = True
        self.FeatureManager = _Manager(self)

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.calls.append("clear")


class _Mixin(cf.SolidWorksCutFeaturesMixin):
    def __init__(self) -> None:
        self.currentModel = _Part()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _part_feature(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def part(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(
        features,
        "_profile_feature_names",
        lambda adapter: adapter.currentModel.sketches,
    )

    def select(adapter: Any, name: str, mark: int, append: bool) -> bool:
        adapter.currentModel.calls.append(("select", name, mark, append))
        return adapter.currentModel.selectable

    monkeypatch.setattr(features, "_select_named_feature", select)

    def build(adapter: Any, build: Any, hint: str) -> dict[str, Any]:
        build({})
        return {"name": "Cut1", "change": {"volume_delta_mm3": -100.0}}

    monkeypatch.setattr(pf, "build_feature", build)
    return _Mixin()


def _call(doc: _Part, kind: str) -> tuple[Any, ...]:
    return next(c[1] for c in doc.calls if isinstance(c, tuple) and c[0] == kind)


@pytest.mark.asyncio
async def test_revolve_cut(part: _Mixin) -> None:
    doc = part.currentModel

    default = await part.create_cut_revolve()
    part._last_sketch_name = "Sketch2"
    tracked = await part.create_cut_revolve(90, both_directions=True, reverse=True)

    assert default.data == {
        "name": "Cut1",
        "sketch": "Sketch3",
        "angle_deg": 360.0,
        "both_directions": False,
        "reverse": False,
        "change": {"volume_delta_mm3": -100.0},
    }
    assert ("select", "Sketch3", 0, False) in doc.calls
    first = _call(doc, "revolve")
    assert first[:5] == (True, True, False, True, False)  # one way, solid, cut
    assert first[8] == pytest.approx(2 * math.pi) and first[9] == 0.0
    assert tracked.data["sketch"] == "Sketch2"
    last = [c[1] for c in doc.calls if isinstance(c, tuple) and c[0] == "revolve"][-1]
    assert last[0] is False and last[4] is True
    assert last[8] == last[9] == pytest.approx(math.pi / 2)


@pytest.mark.asyncio
async def test_revolve_refusals(part: _Mixin) -> None:
    doc = part.currentModel

    bad_angle = await part.create_cut_revolve(0)
    bad_name = await part.create_cut_revolve(sketch=" ")
    unknown = await part.create_cut_revolve(sketch="Sketch9")
    doc.selectable = False
    unselected = await part.create_cut_revolve(sketch="Sketch1")
    doc.sketches = []
    none = await part.create_cut_revolve()

    assert "angle_deg must be more than 0" in (bad_angle.error or "")
    assert "sketch must be a sketch's name" in (bad_name.error or "")
    assert "No sketch 'Sketch9' for the revolved cut" in (unknown.error or "")
    assert "The sketch 'Sketch1' could not be selected" in (unselected.error or "")
    assert cf.NO_REVOLVE_SKETCH in (none.error or "")


@pytest.mark.asyncio
async def test_sweep_cut(part: _Mixin) -> None:
    doc = part.currentModel

    default = await part.create_cut_sweep("Sketch3")
    circle = await part.create_cut_sweep("Sketch2", circular_diameter_mm=6)

    assert default.data["profile"] == "Sketch2" and default.data["path"] == "Sketch3"
    assert default.data["circular_diameter_mm"] is None
    assert ("select", "Sketch2", 1, False) in doc.calls
    assert ("select", "Sketch3", 4, True) in doc.calls
    assert ("select", "Sketch2", 4, False) in doc.calls  # the path alone
    sweeps = [c[1] for c in doc.calls if isinstance(c, tuple) and c[0] == "sweep"]
    assert len(sweeps[0]) == 22 and sweeps[0][19] is False
    assert sweeps[1][19] is True and sweeps[1][20] == pytest.approx(0.006)
    assert circle.data["profile"] is None and circle.data["circular_diameter_mm"] == 6.0


@pytest.mark.asyncio
async def test_sweep_refusals(part: _Mixin) -> None:
    doc = part.currentModel

    both = await part.create_cut_sweep("Sketch1", "Sketch2", 6)
    unknown = await part.create_cut_sweep("Sketch9", "Sketch2")
    doc.sketches = ["Sketch1"]
    no_profile = await part.create_cut_sweep("Sketch1")

    assert "not both" in (both.error or "")
    assert "No sketch 'Sketch9' for the swept cut" in (unknown.error or "")
    assert cf.NO_SWEEP_PROFILE in (no_profile.error or "")


@pytest.mark.asyncio
async def test_loft_cut(part: _Mixin) -> None:
    doc = part.currentModel

    result = await part.create_cut_loft(["Sketch2", "Sketch3"])
    few = await part.create_cut_loft(["Sketch2"])
    unknown = await part.create_cut_loft(["Sketch2", "Sketch7"])

    assert result.data == {
        "name": "Cut1",
        "profiles": ["Sketch2", "Sketch3"],
        "change": {"volume_delta_mm3": -100.0},
    }
    assert ("select", "Sketch2", 1, False) in doc.calls
    assert ("select", "Sketch3", 1, True) in doc.calls
    assert len(_call(doc, "loft")) == 12
    assert "two or more" in (few.error or "")
    assert "No sketch 'Sketch7' for the lofted cut" in (unknown.error or "")
