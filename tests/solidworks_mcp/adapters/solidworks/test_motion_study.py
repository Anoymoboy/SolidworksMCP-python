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
        "motor_type": "rotary",
        "motion": "constant",
        "relative_to": None,
        "speed_rpm": -60.0,
    }
    distance = ms.motor_request(
        "w",
        [0, 0, 0],
        profile={
            "motor_type": " Linear ",
            "motion": "DISTANCE",
            "distance_mm": -20,
            "duration_s": 0.5,
            "relative_to": " arm-1 ",
            "speed_mm_s": None,
        },
    )
    assert distance == {
        "component": "w",
        "point": [0.0, 0.0, 0.0],
        "motor_type": "linear",
        "motion": "distance",
        "relative_to": "arm-1",
        "distance_mm": -20.0,
        "start_s": 0.0,
        "duration_s": 0.5,
    }
    swing = ms.motor_request(
        "w",
        [0, 0, 0],
        profile={"motion": "oscillating", "amplitude_deg": 30, "frequency_hz": 2},
    )
    assert (swing["amplitude_deg"], swing["frequency_hz"]) == (30.0, 2.0)
    slide = ms.motor_request(
        "w", [0, 0, 0], profile={"motor_type": "linear", "speed_mm_s": 10}
    )
    assert slide["speed_mm_s"] == 10.0
    for args, profile, message in (
        (("", [0, 0, 0], 1), None, "component must name"),
        (("w", [0, 0], 1), None, "face_point_mm"),
        (("w", [0, 0, 0], 0), None, "speed_rpm must be"),
        (("w", [0, 0, 0], True), None, "speed_rpm must be"),
        (("w", [0, 0, 0], 2e5), None, "speed_rpm must be"),
        (("w", [0, 0, 0]), None, "speed_rpm must be"),
        (("w", [0, 0, 0]), {"motor_type": "spin"}, "motor_type must be"),
        (("w", [0, 0, 0]), {"motion": "ramp"}, "motion must be"),
        (("w", [0, 0, 0], 1), {"relative_to": "w"}, "relative_to must name"),
        (
            ("w", [0, 0, 0], 1),
            {"motion": "distance", "distance_deg": 90, "duration_s": 1},
            "A distance rotary motor takes distance_deg, start_s, duration_s, "
            "not speed_rpm",
        ),
        (
            ("w", [0, 0, 0]),
            {"motion": "distance", "distance_deg": 0, "duration_s": 1},
            "distance_deg must be",
        ),
        (
            ("w", [0, 0, 0]),
            {"motion": "distance", "distance_deg": 9, "start_s": -1, "duration_s": 1},
            "start_s must be",
        ),
        (
            ("w", [0, 0, 0]),
            {"motion": "distance", "distance_deg": 9},
            "duration_s must be above 0",
        ),
        (
            ("w", [0, 0, 0]),
            {"motion": "oscillating", "amplitude_deg": -5, "frequency_hz": 1},
            "amplitude_deg must be above 0",
        ),
        (
            ("w", [0, 0, 0]),
            {"motion": "oscillating", "amplitude_deg": 5, "frequency_hz": 2000},
            "frequency_hz must be",
        ),
    ):
        with pytest.raises(ValueError, match=message):
            ms.motor_request(*args, profile=profile)


def test_motor_travel() -> None:
    def travel(t: float, speed_rpm: float | None = None, **profile: Any) -> float:
        return ms.motor_travel(ms.motor_request("w", [0, 0, 0], speed_rpm, profile), t)

    assert travel(0.5, 60) == pytest.approx(180.0)
    assert travel(0.5, motor_type="linear", speed_mm_s=10) == pytest.approx(5.0)
    ramp = {"motion": "distance", "distance_deg": 90, "start_s": 0.2, "duration_s": 0.5}
    # Measured live: 21.750 deg at 0.36 s, 90 held after 0.7 s.
    assert travel(0.1, **ramp) == 0.0
    assert travel(0.36, **ramp) == pytest.approx(21.7498, abs=1e-3)
    assert travel(0.9, **ramp) == 90.0
    linear = {"motor_type": "linear", "motion": "distance", "distance_mm": 20}
    assert travel(0.36, start_s=0.2, duration_s=0.5, **linear) == pytest.approx(
        4.8333, abs=1e-3
    )
    swing = {"motion": "oscillating", "amplitude_deg": 30, "frequency_hz": 2}
    assert travel(0.12, **swing) == pytest.approx(14.0581, abs=1e-3)
    assert travel(0.25, **swing) == pytest.approx(30.0)
    slide = {"motor_type": "linear", "motion": "oscillating", "amplitude_mm": 4}
    assert travel(0.5, frequency_hz=1, **slide) == pytest.approx(4.0)


def test_spring_request() -> None:
    made = ms.spring_request("a-1", [0, 30, 10], " b-1 ", [0, 0, 10], 0.01, 60)
    assert made == {
        "ends": [("a-1", [0.0, 30.0, 10.0]), ("b-1", [0.0, 0.0, 10.0])],
        "stiffness_n_mm": 0.01,
        "free_length_mm": 60.0,
    }
    for args, message in (
        (("", [0, 0, 0], "b", [0, 0, 0], 1, 0), "component_a must name"),
        (("a", [0, 0, 0], "", [0, 0, 0], 1, 0), "component_b must name"),
        (("a", [0, 0], "b", [0, 0, 0], 1, 0), "face_point_a_mm"),
        (("a", [0, 0, 0], "b", [0], 1, 0), "face_point_b_mm"),
        (("a", [0, 0, 0], "a", [0, 0, 0], 1, 0), "two components"),
        (("a", [0, 0, 0], "b", [0, 0, 0], 0, 0), "stiffness_n_mm must be"),
        (("a", [0, 0, 0], "b", [0, 0, 0], 1, -1), "free_length_mm must be"),
        (("a", [0, 0, 0], "b", [0, 0, 0], 1, True), "free_length_mm must be"),
    ):
        with pytest.raises(ValueError, match=message):
            ms.spring_request(*args)


def test_force_request() -> None:
    assert ms.force_request(" s-1 ", [0, 30, 10], -2) == {
        "component": "s-1",
        "point": [0.0, 30.0, 10.0],
        "force_n": -2.0,
    }
    for args, message in (
        (("", [0, 0, 0], 1), "component must name the component the force"),
        (("s", [0, 0], 1), "face_point_mm"),
        (("s", [0, 0, 0], 0), "force_n must be"),
        (("s", [0, 0, 0], False), "force_n must be"),
        (("s", [0, 0, 0], 2e9), "force_n must be"),
    ):
        with pytest.raises(ValueError, match=message):
            ms.force_request(*args)


def test_torque_and_damper_requests() -> None:
    assert ms.torque_request(" d-1 ", [20, 0, 5], -0.001)["torque_n_m"] == -0.001
    assert ms.damper_request("a-1", [0, 30, 10], "b-1", [0, 0, 10], 5e-4) == {
        "ends": [("a-1", [0.0, 30.0, 10.0]), ("b-1", [0.0, 0.0, 10.0])],
        "damping_n_s_mm": 5e-4,
    }
    for fn, args, message in (
        (ms.torque_request, ("", [0, 0, 0], 1), "the torque turns"),
        (ms.torque_request, ("d", [0, 0, 0], 0), "torque_n_m must be"),
        (ms.torque_request, ("d", [0, 0, 0], True), "torque_n_m must be"),
        (ms.damper_request, ("", [0, 0, 0], "b", [0, 0, 0], 1), "the damper joins"),
        (ms.damper_request, ("a", [0, 0, 0], "b", [0, 0, 0], 0), "damping_n_s_mm"),
    ):
        with pytest.raises(ValueError, match=message):
            fn(*args)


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
    def __init__(self, name: str, data: Any = None) -> None:
        self.Name, self.data = name, data

    def GetTypeName2(self) -> str:  # noqa: N802
        return "AEMGravity" if isinstance(self.data, _Gravity) else "AEMTorque"

    def GetDefinition(self) -> Any:  # noqa: N802
        return self.data


class _Gravity:
    def __init__(self) -> None:
        self.Axis, self.ReverseDirection, self.Strength = 2, True, 9.80665
        self.DirectionReference: Any = None


class _Motor:
    def __init__(self, drift: float = 0.0, kind: int = 78, stuck: bool = False) -> None:
        self.Velocity, self.drift = 1.0471975511966, drift
        self.Location = self.DirectionReference = self.RelativeComponent = None
        self.ReverseDirection, self.MotorType = False, int(kind == 78)
        self.MotionType, self.stuck, self.profile = 0, stuck, ()

    def _motion(self, motion: int) -> None:
        if not self.stuck:
            self.MotionType = motion

    def ConstantSpeedMotor(self, speed: float) -> None:  # noqa: N802
        self.Velocity = speed + self.drift
        self._motion(0)

    def DistanceMotor(self, distance: float, start: float, span: float) -> None:  # noqa: N802
        self.profile, self.Velocity = (distance, start, span), 0.0
        self._motion(1)

    def OscillatingMotor(self, amplitude: float, frequency: float) -> None:  # noqa: N802
        self.profile, self.Velocity = (amplitude, frequency), 0.0
        self._motion(2)


class _Spring:
    def __init__(self, drift: float = 0.0) -> None:
        self.SpringConstant, self.FreeLength, self.drift = 1.0, 0.0, drift
        self.ends: tuple[Any, ...] = ()

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "FreeLength" and getattr(self, "drift", 0):
            value += self.drift
        object.__setattr__(self, name, value)

    def SetEndPoints(self, a: Any, b: Any) -> None:  # noqa: N802
        self.ends = (a, b)


class _Force:
    def __init__(self, drift: float = 0.0) -> None:
        self.FunctionConstantValue, self.drift = 0.0, drift
        self.ActionLocation = self.ActionDirection = None
        self.ActionType = self.ForceFunctionType = 0
        self.ReverseDirection = False

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "FunctionConstantValue" and getattr(self, "drift", 0):
            value += self.drift
        object.__setattr__(self, name, value)


class _Damper:
    def __init__(self, drift: float = 0.0) -> None:
        self.DampingConstant, self.drift = 0.0, drift
        self.ends: tuple[Any, ...] = ()

    def __setattr__(self, name: str, value: Any) -> None:
        if name == "DampingConstant" and getattr(self, "drift", 0):
            value += self.drift
        object.__setattr__(self, name, value)

    def SetEndPoints(self, a: Any, b: Any) -> None:  # noqa: N802
        self.ends = (a, b)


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
        self.time = 0.16
        self.solved = False
        self.fail_at = None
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
        if kind == ms.LINEAR_SPRING:
            return _Spring(self.owner.spring_drift)
        if kind in (ms.LINEAR_FORCE, ms.TORQUE):
            return _Force(self.owner.spring_drift)
        if kind == ms.LINEAR_DAMPER:
            return _Damper(self.owner.spring_drift)
        if kind == ms.GRAVITY:
            return _Gravity()
        return _Motor(self.owner.motor_drift, kind, self.owner.stuck_motion)

    def CreateFeature(self, data: Any) -> Any:  # noqa: N802
        if self.no_feature:
            return None
        if not self.no_count:
            self.features.append(data)
        kind = {_Gravity: "Gravity", _Spring: "LinearSpring1", _Force: "Force1"}.get(
            type(data), "RotaryMotor1"
        )
        if isinstance(data, _Motor) and not data.MotorType:
            kind = "LinearMotor1"
        return _Feature(kind)

    def GetMotionFeaturesCount(self) -> int:  # noqa: N802
        return len(self.features)

    def GetMotionFeatures(self) -> Any:  # noqa: N802
        if not self.owner.list_features:
            raise RuntimeError("not listed")
        # Newest first, as an unordered list would allow.
        return [_Feature(f"Feature{i + 1}", f) for i, f in enumerate(self.features)][
            ::-1
        ]

    def SetDuration(self, t: float) -> bool:  # noqa: N802
        self.duration = t
        return True

    def GetDuration(self) -> float:  # noqa: N802
        return self.duration

    def Calculate(self) -> bool:  # noqa: N802
        self.solved = self.calc
        return self.calc

    def GetTime(self) -> float:  # noqa: N802
        return self.time

    def GetResults(self, kind: int) -> object | None:  # noqa: N802
        assert kind == 4
        return object() if self.solved else None

    def SetTime(self, t: float) -> bool:  # noqa: N802
        if t == self.fail_at:
            return False
        if getattr(self, "refuse_same", False) and t == self.time:
            return False  # SOLIDWORKS refuses to move to where it already is
        self.time = t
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
        self.motor_drift, self.no_motion, self.spring_drift = 0.0, False, 0.0
        self.stuck_motion = False
        self.list_features = False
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
    face = SimpleNamespace(handle=SimpleNamespace(name="face"), normal=(0.0, 1.0, 0.0))
    state["face"] = face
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
    motor = await adapter.add_motion_motor("wheel-1", [20, 0, 5], 60)
    ran = await adapter.run_motion_study()
    read = await adapter.get_motion_results(["wheel-1", "block-1"], max_samples=6)

    assert made.data == {
        "name": "Spin",
        "study_type": "motion_analysis",
        "duration_s": 1.0,
        "gravity": {"direction": "-y", "strength_m_s2": 9.80665, "feature": "Gravity"},
    }
    study = adapter.currentModel.study("Spin")
    assert study.StudyType == ms.MOTION_ANALYSIS
    gravity = study.features[0]
    assert (gravity.Axis, gravity.ReverseDirection) == (1, True)
    assert motor.data == {
        "study": "Spin",
        "motor": "RotaryMotor1",
        "component": "wheel-1",
        "motor_type": "rotary",
        "motion": "constant",
        "relative_to": None,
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
    # Playing the study moves the parts, so a change of them proves nothing.
    assert read.data["geometry_since_solve"] == "unknown"
    assert "run_motion_study" in read.data["freshness_note"]


@pytest.mark.asyncio
async def test_a_reused_study_keeps_its_gravity_or_is_refused(
    faces: dict[str, Any],
) -> None:
    """Gravity cannot be removed, and a second one would add to the first."""
    adapter = _Adapter()
    model = adapter.currentModel
    model.list_features = True
    await adapter.create_motion_study("Spin", 1.0, "-y")
    await adapter.add_motion_motor("wheel-1", [20, 0, 5], 60)
    study = model.study("Spin")
    gravity = study.features[0]

    off = await adapter.create_motion_study("Spin", 2.0, None)
    turned = await adapter.create_motion_study("Spin", 2.0, "+z")
    refused_at = study.duration
    same = await adapter.create_motion_study("Spin", 2.0, "-y")
    gravity.DirectionReference = "an edge"  # Axis is then not its direction
    unread = await adapter.create_motion_study("Spin", 3.0, "-y")
    gravity.DirectionReference = None
    study.features.append(_Gravity())
    twice = await adapter.create_motion_study("Spin", 3.0, "-y")
    model.list_features = False
    unlisted = await adapter.create_motion_study("Spin", 3.0, "-y")

    assert "'Spin' already has gravity -y (Feature1), and gravity null was" in (
        off.error or ""
    )
    assert "and gravity +z was asked for" in (turned.error or "")
    assert "Create a study with another name" in (turned.error or "")
    assert refused_at == 1.0  # a refusal changes nothing
    assert same.data["gravity"] == {
        "direction": "-y",
        "strength_m_s2": 9.80665,
        "feature": "Feature1",
    }
    assert same.data["duration_s"] == 2.0
    assert "in a direction that could not be read" in (unread.error or "")
    assert "gravity -z (Feature3), gravity -y (Feature1)" in (twice.error or "")
    assert "motion features that could not be read" in (unlisted.error or "")
    assert study.duration == 2.0 and len(study.features) == 3


@pytest.mark.asyncio
async def test_a_reused_study_without_gravity_takes_one(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    adapter.currentModel.list_features = True
    await adapter.create_motion_study("Spin", 1.0, None)
    await adapter.add_motion_motor("wheel-1", [20, 0, 5], 60)

    off = await adapter.create_motion_study("Spin", 1.0, None)
    down = await adapter.create_motion_study("Spin", 1.0, "-y")

    assert off.data["gravity"] is None
    assert down.data["gravity"]["direction"] == "-y"
    kinds = [type(f) for f in adapter.currentModel.study("Spin").features]
    assert kinds == [_Motor, _Gravity]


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
    study.features.clear()  # with a gravity there, a second is never tried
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


@pytest.mark.asyncio
async def test_motor_profiles(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    await adapter.create_motion_study("Drive", 1.0, None)

    turn = await adapter.add_motion_motor(
        "wheel-1",
        [20, 0, 5],
        profile={
            "motion": "distance",
            "distance_deg": -90,
            "start_s": 0.2,
            "duration_s": 0.5,
            "relative_to": "block-1",
        },
    )
    slide = await adapter.add_motion_motor(
        "block-1", [0, 30, 10], profile={"motor_type": "linear", "speed_mm_s": -10}
    )
    swing = await adapter.add_motion_motor(
        "block-1",
        [0, 30, 10],
        profile={
            "motor_type": "linear",
            "motion": "oscillating",
            "amplitude_mm": 5,
            "frequency_hz": 2,
        },
    )
    faces["face"].normal = (0.0, 0.0, 0.0)
    curved = await adapter.add_motion_motor(
        "block-1", [0, 30, 10], profile={"motor_type": "linear", "speed_mm_s": 10}
    )
    ghost = await adapter.add_motion_motor(
        "wheel-1", [20, 0, 5], 60, profile={"relative_to": "ghost-1"}
    )
    adapter.currentModel.stuck_motion = True
    stuck = await adapter.add_motion_motor(
        "wheel-1",
        [20, 0, 5],
        profile={"motion": "oscillating", "amplitude_deg": 5, "frequency_hz": 1},
    )

    features = adapter.currentModel.study("Drive").features
    assert turn.data == {
        "study": "Drive",
        "motor": "RotaryMotor1",
        "component": "wheel-1",
        "motor_type": "rotary",
        "motion": "distance",
        "relative_to": "block-1",
        "distance_deg": -90.0,
        "start_s": 0.2,
        "duration_s": 0.5,
    }
    assert features[0].profile == pytest.approx((math.pi / 2, 0.2, 0.5))
    assert features[0].ReverseDirection and features[0].MotionType == 1
    assert features[0].RelativeComponent.Name2 == "block-1"
    assert slide.data["motor"] == "LinearMotor1"
    assert slide.data["speed_mm_s"] == -10.0 and "speed_rad_s" not in slide.data
    assert features[1].Velocity == pytest.approx(0.01) and features[1].ReverseDirection
    assert swing.data["amplitude_mm"] == 5.0 and swing.data["frequency_hz"] == 2.0
    assert features[2].profile == pytest.approx((0.005, 2.0))
    assert not features[2].ReverseDirection
    assert "is not flat: a linear motor moves" in (curved.error or "")
    assert "No component named 'ghost-1'" in (ghost.error or "")
    assert "did not take the oscillating motion (MotionType 0, not 2)" in (
        stuck.error or ""
    )


class _App:
    def __init__(self, owner: _Assembly, exe: str, code: int = 0) -> None:
        self.owner, self.exe, self.code, self.loaded = owner, exe, code, []

    def GetExecutablePath(self) -> str:  # noqa: N802
        return self.exe

    def LoadAddIn(self, dll: str) -> int:  # noqa: N802
        self.loaded.append(dll)
        if self.code == 0:
            self.owner.no_motion = False
            for study in self.owner.studies:
                study.stuck_type = False
        return self.code


@pytest.mark.asyncio
async def test_motion_addin_is_loaded_when_needed() -> None:
    adapter = _Adapter()
    adapter.currentModel.no_motion = True
    app = _App(adapter.currentModel, "C:\\SW\\SOLIDWORKS")
    adapter.swApp = app

    made = await adapter.create_motion_study("Fresh", 1.0, None)

    assert made.data["study_type"] == "motion_analysis"
    assert app.loaded == ["C:\\SW\\SOLIDWORKS\\cmotionsw.dll"]
    assert adapter.currentModel.study("Fresh").StudyType == ms.MOTION_ANALYSIS


def test_load_motion_addin() -> None:
    adapter = _Adapter()
    assert not ms.load_motion_addin(adapter)  # no swApp
    owner = adapter.currentModel
    adapter.swApp = _App(owner, "")
    assert not ms.load_motion_addin(adapter)
    adapter.swApp = _App(owner, "C:\\SW\\sldworks.exe", code=2)
    assert ms.load_motion_addin(adapter)
    assert adapter.swApp.loaded == ["C:\\SW\\cmotionsw.dll"]
    adapter.swApp = _App(owner, "C:\\SW", code=-1)
    assert not ms.load_motion_addin(adapter)


def test_is_cylinder() -> None:
    adapter = _Adapter()
    surface = SimpleNamespace(IsCylinder=lambda: True)
    assert ms.is_cylinder(adapter, SimpleNamespace(GetSurface=lambda: surface))
    assert not ms.is_cylinder(adapter, SimpleNamespace(GetSurface=lambda: None))


@pytest.mark.asyncio
async def test_a_spring(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    await adapter.create_motion_study("Bounce", 2.0, None)

    made = await adapter.add_motion_spring(
        "base-1", [0, 30, 10], "block-1", [0, 0, 10], 0.01, 60
    )
    bad = await adapter.add_motion_spring(
        "base-1", [0, 0, 0], "base-1", [0, 0, 0], 1, 0
    )
    none = await _Adapter(model=None).add_motion_spring(
        "a-1", [0, 0, 0], "b-1", [0, 0, 0], 1, 0
    )
    ghost = await adapter.add_motion_spring(
        "base-1", [0, 0, 0], "ghost-1", [0, 0, 0], 1, 0
    )
    adapter.currentModel.spring_drift = 0.001
    drifted = await adapter.add_motion_spring(
        "base-1", [0, 0, 0], "block-1", [0, 0, 0], 1, 0
    )
    adapter.currentModel.spring_drift = 0.0
    study = adapter.currentModel.study("Bounce")
    study.no_count = True
    uncounted = await adapter.add_motion_spring(
        "base-1", [0, 0, 0], "block-1", [0, 0, 0], 1, 0
    )

    assert made.data == {
        "study": "Bounce",
        "spring": "LinearSpring1",
        "components": ["base-1", "block-1"],
        "stiffness_n_mm": 0.01,
        "free_length_mm": 60.0,
    }
    spring = study.features[0]
    assert spring.SpringConstant == 10.0 and spring.FreeLength == 0.06
    assert len(spring.ends) == 2
    assert "two components" in (bad.error or "")
    assert none.error == "No active model"
    assert "No component named 'ghost-1'" in (ghost.error or "")
    assert "set the spring to" in (drifted.error or "")
    assert "did not add the spring" in (uncounted.error or "")


@pytest.mark.asyncio
async def test_a_force(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    await adapter.create_motion_study("Push", 1.0, None)

    made = await adapter.add_motion_force("block-1", [0, 30, 10], 1)
    back = await adapter.add_motion_force("block-1", [0, 30, 10], -2)
    bad = await adapter.add_motion_force("block-1", [0, 30, 10], 0)
    none = await _Adapter(model=None).add_motion_force("b", [0, 0, 0], 1)
    ghost = await adapter.add_motion_force("ghost-1", [0, 0, 0], 1)
    faces["face"].normal = (0.0, 0.0, 0.0)
    curved = await adapter.add_motion_force("block-1", [0, 0, 0], 1)
    faces["face"].normal = (0.0, 1.0, 0.0)
    adapter.currentModel.spring_drift = 0.5
    drifted = await adapter.add_motion_force("block-1", [0, 30, 10], 1)
    adapter.currentModel.spring_drift = 0.0
    study = adapter.currentModel.study("Push")
    study.no_count = True
    uncounted = await adapter.add_motion_force("block-1", [0, 30, 10], 1)

    assert made.data == {
        "study": "Push",
        "force": "Force1",
        "component": "block-1",
        "force_n": 1.0,
        "direction": [0.0, 1.0, 0.0],
    }
    force = study.features[0]
    assert force.ActionLocation is force.ActionDirection
    assert force.FunctionConstantValue == 1.0 and not force.ReverseDirection
    assert back.data["direction"] == [0.0, -1.0, 0.0]
    assert study.features[1].ReverseDirection
    assert "force_n must be" in (bad.error or "")
    assert none.error == "No active model"
    assert "No component named 'ghost-1'" in (ghost.error or "")
    assert "is not flat" in (curved.error or "")
    assert "set the force to" in (drifted.error or "")
    assert "did not add the force" in (uncounted.error or "")


@pytest.mark.asyncio
async def test_a_torque_and_a_damper(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    await adapter.create_motion_study("Load", 1.0, None)
    adapter.currentModel.list_features = True

    torque = await adapter.add_motion_torque("wheel-1", [20, 0, 5], -0.001)
    damper = await adapter.add_motion_damper(
        "base-1", [0, 30, 10], "block-1", [0, 0, 10], 5e-4
    )
    bad = await adapter.add_motion_torque("wheel-1", [20, 0, 5], 0)
    bad_damper = await adapter.add_motion_damper("a", [0, 0, 0], "a", [0, 0, 0], 1)
    none = await _Adapter(model=None).add_motion_torque("w", [0, 0, 0], 1)
    no_doc = await _Adapter(model=None).add_motion_damper(
        "a", [0, 0, 0], "b", [0, 0, 0], 1
    )
    faces["cylinder"] = False
    flat = await adapter.add_motion_torque("wheel-1", [0, 0, 10], 1)
    faces["cylinder"] = True
    adapter.currentModel.spring_drift = 0.5
    drifted = await adapter.add_motion_torque("wheel-1", [20, 0, 5], 1)
    damp_drift = await adapter.add_motion_damper(
        "base-1", [0, 0, 0], "block-1", [0, 0, 0], 1
    )

    study = adapter.currentModel.study("Load")
    assert torque.data == {
        "study": "Load",
        "torque": "Feature1",
        "component": "wheel-1",
        "torque_n_m": -0.001,
    }
    assert study.features[0].ReverseDirection
    assert study.features[0].FunctionConstantValue == 0.001
    assert damper.data == {
        "study": "Load",
        "damper": "Feature2",
        "components": ["base-1", "block-1"],
        "damping_n_s_mm": 5e-4,
    }
    assert study.features[1].DampingConstant == 0.5
    assert "torque_n_m must be" in (bad.error or "")
    assert "two components" in (bad_damper.error or "")
    assert none.error == no_doc.error == "No active model"
    assert "a torque turns about" in (flat.error or "")
    assert "set the torque to" in (drifted.error or "")
    assert "set the damper to" in (damp_drift.error or "")


def test_trace_scale_rotation_then_translation() -> None:
    transform = [*_turned(90, (0.01, -0.02, 0.03)), 2.0, 0.0, 0.0, 0.0]
    result = ms.point_trace(
        "Spin", "wheel", [3, 4, 5], None, [0.0, 1.0], [transform, transform]
    )
    assert result["path"][0] == pytest.approx(
        {"time_s": 0, "x_mm": 2, "y_mm": -14, "z_mm": 40}
    )
    assert result["path_length_mm"] == 0
    assert "max_distance_mm" not in result
    assert len(ms.trace_times(100, None)) == 2501
    assert len(ms.trace_times(1, 1000)) == 1000


@pytest.mark.asyncio
async def test_trace_restores_time_even_on_error(faces: dict[str, Any]) -> None:
    adapter = _Adapter()
    assert (await _Adapter(None).trace_motion_point("wheel-1")).error
    assert (await adapter.trace_motion_point(" ")).error
    assert (await adapter.trace_motion_point("wheel-1", samples=1001)).error
    assert (
        await adapter.trace_motion_point("wheel-1", reference_mm=[0, 0, math.inf])
    ).error
    await adapter.create_motion_study("Spin", 1.0, None)
    await adapter.add_motion_motor("wheel-1", [20, 0, 5], 60)
    study = adapter.currentModel.study("Spin")
    early = await adapter.trace_motion_point("wheel-1")
    assert "has no results" in early.error
    await adapter.run_motion_study()
    read = await adapter.trace_motion_point("wheel-1", [10, 0, 5], "Spin", 6, [0, 0, 5])
    assert read.is_success, read.error
    assert study.time == 0.16
    assert read.data["max_distance_mm"] == pytest.approx(10)
    assert read.data["geometry_since_solve"] == "unknown"
    assert read.data["path"][1]["y_mm"] == pytest.approx(
        10 * math.sin(math.radians(72)), abs=0.004
    )
    assert (await adapter.trace_motion_point("gone-1")).error
    assert study.time == 0.16
    study.fail_at = 1.0
    assert "could not set" in (await adapter.trace_motion_point("wheel-1")).error
    assert study.time == 0.16
    study.fail_at = 0.16
    assert (
        "could not restore"
        in (await adapter.trace_motion_point("wheel-1", samples=2)).error
    )
    study.fail_at = None
    study.refuse_same = True
    assert study.time == 1.0
    assert (await adapter.trace_motion_point("wheel-1", samples=2)).is_success
    assert study.time == 1.0
