"""Motion Analysis studies (``motion_study``), pure and over fake COM.

The fakes follow the 2026-12-06 probes (com-api-pitfalls #91): the study
manager hands out studies; ``StudyType`` 4 is Motion Analysis; gravity and
motors are ``CreateDefinition`` data passed to ``CreateFeature``; positions
are read by ``SetTime`` and each component's ``Transform2``.
"""

from __future__ import annotations

import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import face_selection
from solidworks_mcp.adapters.solidworks import io as sw_io
from solidworks_mcp.adapters.solidworks import motion_study as ms

# ---- pure helpers ------------------------------------------------------------------


def test_motion_request() -> None:
    assert ms.motion_request(" Spin ", 1, "Y") == {
        "name": "Spin",
        "duration_s": 1.0,
        "gravity": "+y",
    }
    assert ms.motion_request("S", 0.5, None)["gravity"] is None
    for args, message in (
        (("", 1, None), "name must name"),
        (("S", 0, None), "duration_s must be"),
        (("S", True, None), "duration_s must be"),
        (("S", 1, "down"), "gravity must be one of"),
    ):
        with pytest.raises(ValueError, match=message):
            ms.motion_request(*args)


def test_motor_request() -> None:
    assert ms.motor_request(" wheel-1 ", [20, 0, 5], -60) == {
        "component": "wheel-1",
        "point": [20.0, 0.0, 5.0],
        "speed_rpm": -60.0,
    }
    for args, message in (
        (("", [0, 0, 0], 1), "component must name"),
        (("w", [0, 0], 1), "face_point_mm"),
        (("w", [0, 0, 0], 0), "speed_rpm must be"),
        (("w", [0, 0, 0], True), "speed_rpm must be"),
        (("w", [0, 0, 0], 2e5), "speed_rpm must be"),
    ):
        with pytest.raises(ValueError, match=message):
            ms.motor_request(*args)


def test_frame_times_and_sampling() -> None:
    assert ms.frame_times(0.5)[:3] == [0.0, round(0.5 / 13, 9), round(1 / 13, 9)]
    assert len(ms.frame_times(1.0)) == 26
    assert ms.frame_times(1.0, 6) == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    assert ms.frame_times(1.0, 4)[-1] == 1.0  # the last frame is always kept
    rows = [{"time_s": i, "step_deg": 0.0} for i in range(10)]
    assert [r["time_s"] for r in ms.sample(rows, 4)] == [0, 3, 6, 9]
    assert [r["time_s"] for r in ms.sample(rows, 3)] == [0, 4, 8, 9]
    assert "step_deg" not in ms.sample(rows, 3)[0]


def _turned(deg: float, origin: tuple[float, ...] = (0, 0, 0)) -> list[float]:
    c, s = math.cos(math.radians(deg)), math.sin(math.radians(deg))
    return [c, s, 0.0, -s, c, 0.0, 0.0, 0.0, 1.0, *origin]


def test_track_unwraps_and_summarises() -> None:
    times = [0.0, 0.5, 1.0, 1.5]
    rows = ms.track([_turned(a) for a in (0, 170, 340, 150)], times)
    assert [r["rotation_deg"] for r in rows] == [0.0, 170.0, 340.0, 510.0]
    back = ms.track([_turned(a) for a in (0, -30, -60)], times[:3])
    assert [r["rotation_deg"] for r in back] == [0.0, 30.0, 60.0]  # first turn is +
    mixed = ms.track([_turned(a) for a in (0, 30, 0)], times[:3])
    assert mixed[-1]["rotation_deg"] == 0.0
    fall = ms.track([_turned(0, (0, -v, 0)) for v in (0.0, 1.0)], [0.0, 0.5])
    assert fall[1]["origin_mm"] == [0.0, -1000.0, 0.0]
    got = ms.summary(rows)
    assert got["rotation_deg"] == 510.0 and got["average_speed_rpm"] == 56.6667
    assert "note" in got  # 170 deg steps
    still = ms.summary(fall)
    assert still["average_velocity_mm_s"] == [0.0, -2000.0, 0.0] and "note" not in still
    assert "average_velocity_mm_s" not in ms.summary(fall[:1])
    assert ms.rotation_step(_turned(0), _turned(0)) == (0.0, [0.0, 0.0, 0.0])


# ---- fake COM ----------------------------------------------------------------------


class _Feature:
    def __init__(self, name: str) -> None:
        self.Name = name


class _Gravity:
    def __init__(self) -> None:
        self.Axis, self.ReverseDirection, self.Strength = 2, True, 9.80665


class _Motor:
    def __init__(self, drift: float = 0.0) -> None:
        self.Velocity, self.drift = 1.0471975511966, drift
        self.Location = self.DirectionReference = None
        self.ReverseDirection = False

    def ConstantSpeedMotor(self, speed: float) -> None:  # noqa: N802
        self.Velocity = speed + self.drift


class _Component:
    def __init__(self, name: str, fixed: bool = False) -> None:
        self.Name2, self.fixed = name, fixed
        self.Transform2 = SimpleNamespace(ArrayData=_turned(0))

    def IsFixed(self) -> bool:  # noqa: N802
        return self.fixed


class _Study:
    def __init__(self, name: str, owner: _Assembly) -> None:
        self.Name, self.owner = name, owner
        self.StudyType, self.IsActive = 1, False
        self.features: list[Any] = []
        self.duration, self.calc, self.stuck_type = 5.0, True, False
        self.no_feature = self.no_count = False

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "StudyType" and getattr(self, "stuck_type", False):
            return
        object.__setattr__(self, name, value)

    def Activate(self) -> bool:  # noqa: N802
        for s in self.owner.studies:
            s.IsActive = False
        self.IsActive = True
        return True

    def CreateDefinition(self, kind: int) -> Any:  # noqa: N802
        return _Gravity() if kind == ms.GRAVITY else _Motor(self.owner.motor_drift)

    def CreateFeature(self, data: Any) -> Any:  # noqa: N802
        if self.no_feature:
            return None
        if not self.no_count:
            self.features.append(data)
        kind = "Gravity" if isinstance(data, _Gravity) else "RotaryMotor1"
        return _Feature(kind)

    def GetMotionFeaturesCount(self) -> int:  # noqa: N802
        return len(self.features)

    def SetDuration(self, t: float) -> bool:  # noqa: N802
        self.duration = t
        return True

    def GetDuration(self) -> float:  # noqa: N802
        return self.duration

    def Calculate(self) -> bool:  # noqa: N802
        return self.calc

    def SetTime(self, t: float) -> bool:  # noqa: N802
        motors = [f for f in self.features if isinstance(f, _Motor)]
        for comp in self.owner.components.values():
            if comp.Name2 == "gone-1":
                comp.Transform2 = None
                continue
            turn = (
                math.degrees(motors[0].Velocity * t)
                if motors and comp.Name2 == "wheel-1"
                else 0
            )
            drop = 9.80665 * t * t / 2 if comp.Name2 == "block-1" else 0.0
            comp.Transform2 = SimpleNamespace(ArrayData=_turned(turn, (0, -drop, 0)))
        return True


class _Manager:
    def __init__(self, owner: _Assembly) -> None:
        self.owner = owner

    def GetMotionStudyNames(self) -> tuple[str, ...]:  # noqa: N802
        return tuple(s.Name for s in self.owner.studies)

    def GetMotionStudy(self, name: str) -> _Study:  # noqa: N802
        return self.owner.study(name)

    def CreateMotionStudy(self) -> _Study:  # noqa: N802
        study = _Study(f"Motion Study {len(self.owner.studies) + 1}", self.owner)
        study.stuck_type = self.owner.no_motion
        self.owner.studies.append(study)
        return study


class _Assembly:
    def __init__(self, doc_type: int = 2) -> None:
        self.doc_type = doc_type
        self.studies = [_Study("Motion Study 1", self)]
        self.components = {
            n: _Component(n, fixed=n == "base-1")
            for n in ("base-1", "wheel-1", "block-1", "gone-1")
        }
        self.motor_drift, self.no_motion = 0.0, False
        self.Extension = SimpleNamespace(GetMotionStudyManager=lambda: _Manager(self))

    def study(self, name: str) -> _Study:
        return next(s for s in self.studies if s.Name == name)

    def GetType(self) -> int:  # noqa: N802
        return self.doc_type

    def GetComponents(self, top: bool) -> list[_Component]:  # noqa: N802
        return list(self.components.values())


class _Adapter(ms.SolidWorksMotionStudyMixin):
    def __init__(self, model: Any = "default") -> None:
        self.currentModel = _Assembly() if model == "default" else model

    def _handle_com_operation(self, name, operation, *args):  # noqa: ANN001, ANN202
        try:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS, data=operation(*args)
            )
        except Exception as e:  # noqa: BLE001 - mirror the real adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )

    def _attempt(self, operation, default=None):  # noqa: ANN001, ANN202
        try:
            return operation()
        except Exception:  # noqa: BLE001
            return default

    def _get_attr_or_call(self, obj, name):  # noqa: ANN001, ANN202
        value = getattr(obj, name)
        return value() if callable(value) else value


@pytest.fixture
def faces(monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"cylinder": True}
    face = SimpleNamespace(handle=SimpleNamespace(name="cylinder"))
    monkeypatch.setattr(sw_io._sw_type_info, "flagged", lambda obj, *names: obj)
    monkeypatch.setattr(
        face_selection.FaceEdgeSelector, "component_faces", lambda self, comp: [face]
    )
    monkeypatch.setattr(
        face_selection.FaceEdgeSelector, "face_at_point", lambda self, fs, point: face
    )
    monkeypatch.setattr(ms, "is_cylinder", lambda adapter, f: state["cylinder"])
    return state


@pytest.mark.asyncio
async def test_a_wheel_turns_and_a_block_falls(faces: dict[str, Any]) -> None:
    adapter = _Adapter()

    made = await adapter.create_motion_study("Spin", 1.0, "-y")
    again = await adapter.create_motion_study("Spin", 1.0, None)
    motor = await adapter.add_motion_motor("wheel-1", [20, 0, 5], 60)
    ran = await adapter.run_motion_study()
    read = await adapter.get_motion_results(["wheel-1", "block-1"], max_samples=6)

    assert made.data == {
        "name": "Spin",
        "study_type": "motion_analysis",
        "duration_s": 1.0,
        "gravity": {"direction": "-y", "strength_m_s2": 9.80665, "feature": "Gravity"},
    }
    assert again.data["gravity"] is None
    study = adapter.currentModel.study("Spin")
    assert study.StudyType == ms.MOTION_ANALYSIS
    gravity = study.features[0]
    assert (gravity.Axis, gravity.ReverseDirection) == (1, True)
    assert motor.data == {
        "study": "Spin",
        "motor": "RotaryMotor1",
        "component": "wheel-1",
        "speed_rpm": 60.0,
        "speed_rad_s": 6.283185,
    }
    assert study.features[1].Location is study.features[1].DirectionReference
    assert ran.data["frames"] == 25 and ran.data["features"] == 2
    wheel = read.data["components"]["wheel-1"]
    assert wheel["rotation_deg"] == pytest.approx(360.0)
    assert [r["time_s"] for r in wheel["frames"]] == [0.0, 0.2, 0.4, 0.6, 0.8, 1.0]
    block = read.data["components"]["block-1"]
    assert block["displacement_mm"][1] == pytest.approx(-4903.3, abs=1)  # SetTime nudge


@pytest.mark.asyncio
async def test_a_reversed_motor(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    await adapter.create_motion_study("Motion Study 1", 1.0)
    back = await adapter.add_motion_motor("wheel-1", [20, 0, 5], -30)

    assert back.data["speed_rad_s"] == pytest.approx(-math.pi)
    assert adapter.currentModel.study("Motion Study 1").features[1].ReverseDirection


@pytest.mark.asyncio
async def test_motion_refusals(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    bad = await adapter.create_motion_study("S", -1)
    bad_motor = await adapter.add_motion_motor("", [0, 0, 0], 1)
    no_names = await adapter.get_motion_results([" "])
    bad_samples = await adapter.get_motion_results(["wheel-1"], max_samples=1)
    none = await _Adapter(model=None).run_motion_study()
    part = await _Adapter(model=_Assembly(doc_type=1)).create_motion_study("S", 1)
    for method in ("add_motion_motor", "get_motion_results"):
        args = ("wheel-1", [0, 0, 0], 1) if method == "add_motion_motor" else (["w"],)
        assert (await getattr(_Adapter(model=None), method)(*args)).error

    nameless = await adapter.run_motion_study("Nope")
    animation = await adapter.run_motion_study()
    await adapter.create_motion_study("Spin", 1.0)
    fixed = await adapter.add_motion_motor("base-1", [0, 0, 0], 60)
    faces["cylinder"] = False
    flat = await adapter.add_motion_motor("wheel-1", [0, 0, 10], 60)
    faces["cylinder"] = True
    missing = await adapter.add_motion_motor("ghost-1", [0, 0, 0], 60)
    adapter.currentModel.motor_drift = 1.0
    drifted = await adapter.add_motion_motor("wheel-1", [20, 0, 5], 60)
    adapter.currentModel.motor_drift = 0.0
    study = adapter.currentModel.study("Spin")
    study.no_count = True
    uncounted = await adapter.add_motion_motor("wheel-1", [20, 0, 5], 60)
    study.no_count, study.no_feature = False, True
    no_gravity = await adapter.create_motion_study("Spin", 1.0, "-y")
    study.no_feature, study.calc = False, False
    no_calc = await adapter.run_motion_study("Spin")
    unplaced = await adapter.get_motion_results(["gone-1"], "Spin")
    adapter.currentModel.studies.clear()
    empty = await adapter.run_motion_study()

    locked = _Adapter()
    locked.currentModel.no_motion = True
    unavailable = await locked.create_motion_study("Fresh", 1.0)

    assert "duration_s must be" in (bad.error or "")
    assert "component must name" in (bad_motor.error or "")
    assert "components must name" in (no_names.error or "")
    assert "max_samples must be" in (bad_samples.error or "")
    assert none.error == "No active model"
    assert part.error == "create_motion_study works on an assembly."
    assert "No motion study named 'Nope'" in (nameless.error or "")
    assert "is not a Motion Analysis study" in (animation.error or "")
    assert "base-1 is fixed" in (fixed.error or "")
    assert "is not cylindrical" in (flat.error or "")
    assert "No component named 'ghost-1'" in (missing.error or "")
    assert "set the motor to" in (drifted.error or "")
    assert "did not add the motor" in (uncounted.error or "")
    assert "did not add gravity" in (no_gravity.error or "")
    assert "could not calculate" in (no_calc.error or "")
    assert "did not place gone-1" in (unplaced.error or "")
    assert "has: none" in (empty.error or "")
    assert "did not make the study Motion Analysis" in (unavailable.error or "")


def test_is_cylinder() -> None:
    adapter = _Adapter()
    surface = SimpleNamespace(IsCylinder=lambda: True)
    assert ms.is_cylinder(adapter, SimpleNamespace(GetSurface=lambda: surface))
    assert not ms.is_cylinder(adapter, SimpleNamespace(GetSurface=lambda: None))
