"""Component placement (``component_transform``), pure and over fake COM.

The fakes follow the 2026-12-11 probe (com-api-pitfalls #116): ``Transform2``
holds a row-vector rotation (the column-vector matrix transposed), the
translation in metres and a scale; setting it moves the component, and mates
can hold it where it was.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import component_transform as ct
from solidworks_mcp.adapters.solidworks import io, simulation

_IDENTITY = [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0]
_TURN_Z = [[0.0, -1.0, 0.0], [1.0, 0.0, 0.0], [0.0, 0.0, 1.0]]

# ---- pure helpers ------------------------------------------------------------------


def test_requests() -> None:
    assert ct.rotation_request(None) is None
    assert ct.rotation_request((0, "90", 0)) == [0.0, 90.0, 0.0]
    assert ct.position_request(None) is None
    assert ct.position_request([1, 2, 3]) == [1.0, 2.0, 3.0]
    for bad in ([1, 2], "abc", [1, "x", 2]):
        with pytest.raises(ValueError, match="rotation must be"):
            ct.rotation_request(bad)
        with pytest.raises(ValueError, match="position must be"):
            ct.position_request(bad)
    assert ct.anchor_request(None) == "center"
    assert ct.anchor_request(" Centre ") == "center"
    assert ct.anchor_request("ORIGIN") == "origin"
    with pytest.raises(ValueError, match="anchor must be one of center, origin"):
        ct.anchor_request("corner")


def test_rotation_matrix_and_angles_round_trip() -> None:
    turned = ct.rotation_matrix([0, 0, 90])
    assert [[round(v, 9) + 0.0 for v in row] for row in turned] == _TURN_Z
    assert ct.angles(turned) == [0.0, 0.0, 90.0]
    for case in ([30, -20, 45], [-170, 10, 100], [0, 0, 0]):
        assert ct.angles(ct.rotation_matrix(case)) == pytest.approx(case, abs=1e-6)
    # Gimbal lock (ry = 90): everything else goes into rz.
    locked = ct.angles(ct.rotation_matrix([0, 90, 30]))
    assert locked[1] == pytest.approx(90.0) and locked[0] == 0.0


def test_arrays_are_transposed_and_in_metres() -> None:
    data = ct.to_array(_TURN_Z, [200.0, 50.0, 0.0])
    # The probe's readback for a +90 degree turn about Z.
    assert [round(v, 9) + 0.0 for v in data[:12]] == [
        0.0,
        1.0,
        0.0,
        -1.0,
        0.0,
        0.0,
        0.0,
        0.0,
        1.0,
        0.2,
        0.05,
        0.0,
    ]
    assert data[12:] == [1.0, 0.0, 0.0, 0.0]
    matrix, origin = ct.from_array(data)
    assert matrix == _TURN_Z and origin == pytest.approx([200.0, 50.0, 0.0])
    for bad in (None, [1, 2], ["x"] * 16):
        with pytest.raises(ValueError, match="could not be read"):
            ct.from_array(bad)


def test_describe_placement_and_same_place() -> None:
    shown = ct.describe(_TURN_Z, [200.0, 50.0, 0.0], [20.0, 15.0, 10.0])
    assert shown["origin_mm"] == [200.0, 50.0, 0.0]
    assert shown["center_mm"] == [185.0, 70.0, 10.0]
    assert shown["rotation_deg"] == [0.0, 0.0, 90.0]
    assert shown["axes"]["x"] == [0.0, 1.0, 0.0]
    assert ct.describe(_TURN_Z, [0, 0, 0], None)["center_mm"] is None

    assert ct.placement([1, 2, 3], _TURN_Z, "origin", None) == [1, 2, 3]
    assert ct.placement([185, 70, 10], _TURN_Z, "center", [20, 15, 10]) == [
        200.0,
        50.0,
        0.0,
    ]
    with pytest.raises(ValueError, match="use anchor 'origin'"):
        ct.placement([0, 0, 0], _TURN_Z, "center", None)

    here = (_TURN_Z, [1.0, 2.0, 3.0])
    assert ct.same_place(here, (_TURN_Z, [1.0, 2.0, 3.0005]))
    assert not ct.same_place(here, (_TURN_Z, [1.0, 2.0, 3.1]))
    assert not ct.same_place(here, (ct.rotation_matrix([0, 0, 0]), [1.0, 2.0, 3.0]))


# ---- fake COM ----------------------------------------------------------------------


class _Tf:
    def __init__(self, data: list[float]) -> None:
        self.ArrayData = list(data)


class _Doc:
    def __init__(self, kind: int, box: Any) -> None:
        self.kind, self.box = kind, box

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetPartBox(self, exact: bool) -> Any:  # noqa: N802
        assert exact is True
        return self.box

    def GetBox(self, options: int) -> Any:  # noqa: N802
        return self.box


class _Comp:
    def __init__(self, doc: Any, origin_m: list[float], *, held: bool = False) -> None:
        self.doc, self.held, self.fixed = doc, held, False
        self._tf = _Tf([*_IDENTITY, *origin_m, 1.0, 0, 0, 0])

    @property
    def Transform2(self) -> _Tf:  # noqa: N802
        return self._tf

    @Transform2.setter
    def Transform2(self, value: _Tf) -> None:  # noqa: N802
        if not self.held:
            self._tf = value

    def GetModelDoc2(self) -> Any:  # noqa: N802
        return self.doc

    def IsFixed(self) -> bool:  # noqa: N802
        if self.fixed is None:
            raise RuntimeError("unreadable")
        return self.fixed


class _Maths:
    def __init__(self) -> None:
        self.refuse = False

    def CreateTransform(self, data: list[float]) -> Any:  # noqa: N802
        return None if self.refuse else _Tf(data)


class _Asm:
    def __init__(self) -> None:
        self.rebuilds = 0
        block = _Doc(1, [0.0, 0.0, 0.0, 0.04, 0.03, 0.02])
        self.pairs: list[tuple[str, Any]] = [
            ("block-1", _Comp(block, [-0.02, -0.015, -0.01])),
            ("arm-1", _Comp(block, [0.08, -0.015, -0.01])),
            ("pinned-1", _Comp(block, [0.0, 0.0, 0.0], held=True)),
            ("ghost-1", None),
        ]

    def EditRebuild3(self) -> bool:  # noqa: N802
        self.rebuilds += 1
        return True


class _Mixin(ct.SolidWorksComponentTransformMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Asm()
        self.maths = _Maths()

    @property
    def swApp(self) -> Any:  # noqa: N802
        return type("App", (), {"GetMathUtility": lambda _s: self.maths})()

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


@pytest.fixture
def assembly(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    monkeypatch.setattr(io, "_component_pairs", lambda adapter, asm: asm.pairs)
    monkeypatch.setattr(simulation, "_variant", lambda kind, value: list(value))
    return _Mixin()


@pytest.mark.asyncio
async def test_read_a_placement(assembly: _Mixin) -> None:
    read = await assembly.get_component_transform(" ARM-1 ")

    assert read.data == {
        "component": "arm-1",
        "origin_mm": [80.0, -15.0, -10.0],
        "center_mm": [100.0, 0.0, 0.0],
        "rotation_deg": [0.0, 0.0, 0.0],
        "axes": {"x": [1.0, 0.0, 0.0], "y": [0.0, 1.0, 0.0], "z": [0.0, 0.0, 1.0]},
        "fixed": False,
    }


@pytest.mark.asyncio
async def test_move_and_turn_by_centre_and_by_origin(assembly: _Mixin) -> None:
    by_centre = await assembly.set_component_transform(
        "arm-1", [185.0, 70.0, 10.0], [0, 0, 90]
    )
    turned_in_place = await assembly.set_component_transform(
        "block-1", None, [0, 0, 90], "origin"
    )
    moved_only = await assembly.set_component_transform(
        "block-1", [5.0, 5.0, 5.0], None, "origin"
    )

    data = by_centre.data
    assert data["moved_as_asked"] and "note" not in data
    assert data["origin_mm"] == [200.0, 50.0, 0.0]
    assert data["center_mm"] == [185.0, 70.0, 10.0]
    assert data["rotation_deg"] == [0.0, 0.0, 90.0]
    assert data["before"]["center_mm"] == [100.0, 0.0, 0.0]
    assert data["asked"] == {
        "position_mm": [185.0, 70.0, 10.0],
        "rotation_deg": [0.0, 0.0, 90.0],
    }
    assert turned_in_place.data["origin_mm"] == [-20.0, -15.0, -10.0]
    assert turned_in_place.data["rotation_deg"] == [0.0, 0.0, 90.0]
    assert moved_only.data["origin_mm"] == [5.0, 5.0, 5.0]
    assert moved_only.data["rotation_deg"] == [0.0, 0.0, 90.0]
    assert assembly.currentModel.rebuilds == 3


@pytest.mark.asyncio
async def test_mates_hold_a_component(assembly: _Mixin) -> None:
    held = await assembly.set_component_transform("pinned-1", [50.0, 0.0, 0.0])

    assert held.is_success
    assert held.data["moved_as_asked"] is False
    assert "its mates hold it" in held.data["note"]
    assert held.data["center_mm"] == [20.0, 15.0, 10.0]


@pytest.mark.asyncio
async def test_refusals(assembly: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    calls = {
        "bad position": assembly.set_component_transform("arm-1", [1, 2]),
        "bad anchor": assembly.set_component_transform("arm-1", [1, 2, 3], None, "x"),
        "no name": assembly.set_component_transform(" ", [1, 2, 3]),
        "nothing": assembly.set_component_transform("arm-1"),
        "unknown": assembly.set_component_transform("nope-1", [1, 2, 3]),
        "read no name": assembly.get_component_transform(""),
    }
    errors = {k: (await v).error for k, v in calls.items()}
    assembly.maths.refuse = True
    errors["no transform"] = (
        await assembly.set_component_transform("arm-1", [1, 2, 3])
    ).error
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    errors["part"] = (await assembly.get_component_transform("arm-1")).error
    errors["part set"] = (await assembly.set_component_transform("a", [1, 2, 3])).error
    assembly.currentModel = None
    errors["none"] = (await assembly.get_component_transform("arm-1")).error

    assert "position must be" in errors["bad position"]
    assert "anchor must be one of" in errors["bad anchor"]
    assert errors["no name"] == errors["read no name"] == "component is required."
    assert errors["nothing"] == "Give position_mm, rotation_deg or both."
    assert "No component named 'nope-1'" in errors["unknown"]
    assert "would not make the placement transform" in errors["no transform"]
    assert errors["part"] == "get_component_transform needs an active assembly."
    assert errors["part set"] == "set_component_transform needs an active assembly."
    assert errors["none"] == "No active model"


def test_centres_and_fixed_state(assembly: _Mixin) -> None:
    box = [0.0, 0.0, 0.0, 0.04, 0.03, 0.02]
    centre = [20.0, 15.0, 10.0]
    assert ct.part_center(assembly, _Comp(_Doc(1, box), [0, 0, 0])) == centre
    assert ct.part_center(assembly, _Comp(_Doc(2, box), [0, 0, 0])) == centre
    for doc in (None, _Doc(3, box), _Doc(1, None), _Doc(1, [1.0, 2.0])):
        assert ct.part_center(assembly, _Comp(doc, [0, 0, 0])) is None

    comp = _Comp(None, [0, 0, 0])
    comp.fixed = True
    assert ct.is_fixed(assembly, comp) is True
    comp.fixed = None
    assert ct.is_fixed(assembly, comp) is None


@pytest.mark.asyncio
async def test_a_component_without_a_known_centre(assembly: _Mixin) -> None:
    assembly.currentModel.pairs[1] = ("arm-1", _Comp(None, [0.0, 0.0, 0.0]))

    by_centre = await assembly.set_component_transform("arm-1", [1, 2, 3])
    by_origin = await assembly.set_component_transform(
        "arm-1", None, [90, 0, 0], "origin"
    )

    assert "use anchor 'origin'" in (by_centre.error or "")
    assert by_origin.data["origin_mm"] == [0.0, 0.0, 0.0]
    assert by_origin.data["center_mm"] is None


def test_an_inserted_component_is_placed_as_asked(assembly: _Mixin) -> None:
    asm = assembly.currentModel

    unturned = io._place_inserted(assembly, asm, "arm-1", [100, 0, 0], None, "center")
    by_origin = io._place_inserted(
        assembly, asm, "arm-1", [100.0, 0.0, 0.0], [0, 0, 90], "origin"
    )
    by_centre = io._place_inserted(
        assembly, asm, "block-1", [0.0, 0.0, 0.0], [0, 0, 90], "center"
    )

    assert unturned["origin_mm"] == [80.0, -15.0, -10.0]
    assert unturned["center_mm"] == [100.0, 0.0, 0.0]
    assert by_origin["origin_mm"] == [100.0, 0.0, 0.0]
    assert by_origin["rotation_deg"] == [0.0, 0.0, 90.0]
    assert by_centre["center_mm"] == [0.0, 0.0, 0.0]
    assert by_centre["origin_mm"] == [15.0, -20.0, -10.0]
    assert (
        io._place_inserted(assembly, asm, "ghost-1", [0, 0, 0], None, "center") is None
    )
    asm.pairs[1][1]._tf = _Tf([1.0])
    assert io._place_inserted(assembly, asm, "arm-1", [0, 0, 0], None, "center") is None
