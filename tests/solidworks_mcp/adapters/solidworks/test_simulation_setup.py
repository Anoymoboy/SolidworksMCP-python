"""Symmetry and torque helpers (``simulation_setup``), pure and over fake COM.

The fakes follow the 2026-12-03 probe (com-api-pitfalls #57): a reference
axis through a cylinder is ``Select4`` on the face, then ``InsertAxis2(True)``;
the new axis is ``FeatureByPositionReverse(0)``.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import features
from solidworks_mcp.adapters.solidworks import simulation_setup as setup

# ---- pure helpers ------------------------------------------------------------------


def _cyl(face_id: str, point: list[float], axis: list[float]) -> dict[str, Any]:
    return {
        "face_id": face_id,
        "surface": "cylinder",
        "axis_point_mm": point,
        "axis": axis,
    }


def test_axis_name_and_request_checks() -> None:
    assert setup.normalize_axis_name(None) is None
    assert setup.normalize_axis_name(" Axis1 ") == "Axis1"
    for bad in ("  ", 3):
        with pytest.raises(ValueError, match="reference axis's name"):
            setup.normalize_axis_name(bad)
    setup.check_torque_request("force", False, None)
    setup.check_torque_request("torque", False, "Axis1")
    with pytest.raises(ValueError, match="a force does not take it"):
        setup.check_torque_request("force", False, "Axis1")
    with pytest.raises(ValueError, match="per_length applies to a force"):
        setup.check_torque_request("torque", True, None)


def test_torque_axis_of_coaxial_cylinders() -> None:
    faces = [
        _cyl("a", [200.0, 0.0, 0.0], [-1.0, 0.0, 0.0]),
        _cyl("b", [50.0, 0.0, 0.0], [2.0, 0.0, 0.0]),  # same line, either sense
    ]
    assert setup.torque_axis(faces) == {
        "axis_point_mm": [200.0, 0.0, 0.0],
        "axis_direction": [-1.0, 0.0, 0.0],
    }


@pytest.mark.parametrize(
    ("faces", "message"),
    [
        ([{"face_id": "p", "surface": "plane"}], "needs cylindrical faces or axis"),
        (
            [{"face_id": "c", "surface": "cylinder", "axis": None}],
            "axis of cylinder 'c' could not be read",
        ),
        (
            [
                _cyl("a", [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]),
                _cyl("b", [0.0, 0.0, 0.0], [0.0, 1.0, 0.0]),
            ],
            "not coaxial",
        ),
        (
            [
                _cyl("a", [0.0, 0.0, 0.0], [1.0, 0.0, 0.0]),
                _cyl("b", [0.0, 5.0, 0.0], [1.0, 0.0, 0.0]),
            ],
            "'b' does not share the axis of 'a'",
        ),
        ([], "at least one face"),
        ([_cyl("z", [0.0, 0.0, 0.0], [0.0, 0.0, 0.0])], "direction is zero"),
    ],
)
def test_torque_axis_refusals(faces: list[dict[str, Any]], message: str) -> None:
    with pytest.raises(ValueError, match=message):
        setup.torque_axis(faces)


def test_reference_axis_geometry() -> None:
    got = setup.reference_axis_geometry([0.0, 0.0, 0.0, 0.0, 0.0, 0.2])
    assert got == {"axis_point_mm": [0.0, 0.0, 0.0], "axis_direction": [0.0, 0.0, 1.0]}
    assert setup.reference_axis_geometry(None) is None
    assert setup.reference_axis_geometry(["x"]) is None
    assert setup.reference_axis_geometry([0.0] * 3) is None
    assert setup.reference_axis_geometry([0.1] * 6) is None  # zero length


def test_torque_payload() -> None:
    plain = setup.torque_payload(
        {"reverse": False}, "Axis1", True, {"axis_point_mm": [1]}
    )
    assert plain["axis"] == {
        "name": "Axis1",
        "created": True,
        "axis_point_mm": [1],
        "axis_direction": None,
        "sense": "right-hand about axis_direction",
    }
    turned = setup.torque_payload({"reverse": True}, "A", False, None)
    assert turned["axis"]["sense"].endswith("(reversed)")
    assert turned["axis"]["axis_point_mm"] is None


# ---- COM side ------------------------------------------------------------------------


class _Sess:
    def __init__(self) -> None:
        self._adapter = SimpleNamespace()

    def flag(self, obj: Any, *names: str) -> Any:
        return obj

    def _try(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter's _attempt
            return default


class _Face:
    def __init__(self, ok: bool = True) -> None:
        self.ok = ok
        self.selected: list[tuple[bool, Any]] = []

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.selected.append((append, data))
        return self.ok


class _Doc:
    def __init__(self, newest: Any = "axis") -> None:
        self.calls: list[str] = []
        self.SelectionManager = SimpleNamespace(CreateSelectData=lambda: "data")
        self.newest = SimpleNamespace(Name="Axis1") if newest == "axis" else newest
        self.features: dict[str, Any] = {}

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.calls.append("clear")

    def InsertAxis2(self, auto: bool) -> bool:  # noqa: N802
        self.calls.append("insert")
        return True

    def FeatureByPositionReverse(self, i: int) -> Any:  # noqa: N802
        return self.newest

    def FeatureByName(self, name: str) -> Any:  # noqa: N802
        return self.features.get(name)


def _counts(monkeypatch: pytest.MonkeyPatch, *values: int | None) -> None:
    seq = iter(values)
    monkeypatch.setattr(features, "_feature_count", lambda adapter: next(seq))


def test_axis_through_face(monkeypatch: pytest.MonkeyPatch) -> None:
    _counts(monkeypatch, 19, 20)
    doc, face = _Doc(), _Face()

    feature, name = setup.axis_through_face(_Sess(), doc, face)

    assert name == "Axis1" and feature is doc.newest
    assert face.selected == [(False, "data")]
    assert doc.calls == ["clear", "insert", "clear"]


def test_axis_through_face_failures(monkeypatch: pytest.MonkeyPatch) -> None:
    _counts(monkeypatch, 19)
    with pytest.raises(RuntimeError, match="could not be selected"):
        setup.axis_through_face(_Sess(), _Doc(), _Face(ok=False))
    for counts in ((19, 19), (None, 20)):
        _counts(monkeypatch, *counts)
        with pytest.raises(RuntimeError, match="did not create a reference axis"):
            setup.axis_through_face(_Sess(), _Doc(), _Face())
    for newest in (None, SimpleNamespace(Name="")):
        _counts(monkeypatch, 1, 2)
        with pytest.raises(RuntimeError, match="could not be read back"):
            setup.axis_through_face(_Sess(), _Doc(newest), _Face())


def _axis_feature(kind: str, params: Any) -> Any:
    spec = SimpleNamespace(GetRefAxisParams=lambda: params)
    return SimpleNamespace(
        GetTypeName2=lambda: kind, GetSpecificFeature2=lambda: spec, Name="A"
    )


def test_named_axis() -> None:
    doc = _Doc()
    doc.features = {
        "Axis1": _axis_feature("RefAxis", [0.0, 0.0, 0.0, 0.1, 0.0, 0.0]),
        "Plane1": _axis_feature("RefPlane", None),
        "Odd": SimpleNamespace(),  # nothing readable: taken as found
    }

    feature, geometry = setup.named_axis(_Sess(), doc, "Axis1")
    assert feature is doc.features["Axis1"]
    assert geometry == {
        "axis_point_mm": [0.0, 0.0, 0.0],
        "axis_direction": [1.0, 0.0, 0.0],
    }
    assert setup.named_axis(_Sess(), doc, "Odd") == (doc.features["Odd"], None)
    for name in ("Plane1", "Nope"):
        with pytest.raises(LookupError, match=f"No reference axis named '{name}'"):
            setup.named_axis(_Sess(), doc, name)
