"""Motion Analysis studies on assemblies (add-motion-study).

Measured live on SOLIDWORKS 2025 (``spikes/simulation/probe_motion.py`` and
``probe_motion_motor.py``; ``com-api-pitfalls.md`` #91):

* ``IModelDocExtension.GetMotionStudyManager`` gives the studies
  (``GetMotionStudyNames``, ``GetMotionStudy``, ``CreateMotionStudy``).
  ``IMotionStudy.StudyType`` 4 is Motion Analysis (1 Animation, the
  default); it stays 1 without SOLIDWORKS Motion.
* ``CreateDefinition(74)`` is gravity (``ISimulationGravityFeatureData``:
  ``Axis`` 0/1/2 for x/y/z, ``ReverseDirection`` True for the negative way,
  ``Strength`` 9.80665); ``CreateFeature`` adds it. ``CreateDefinition(78)``
  is a rotary motor: ``Location`` and ``DirectionReference`` both the
  cylindrical face (without the direction ``CreateFeature`` returns None),
  ``ConstantSpeedMotor(speed)`` in rad/s.
* ``SetDuration``, ``Calculate``. The results interfaces
  (``ICosmosMotionStudyResults`` plots) take no settings through late
  binding, so positions are read from the timeline: ``SetTime(t)`` then
  ``IComponent2.Transform2``. Motion Analysis keeps 25 frames per second
  (``ceil(25 duration)`` frames) and ``SetTime`` goes to the frame at or
  before ``t``. A block falling 0.5 s dropped 1 225.8 mm (g t^2 / 2); a disc
  on a 60 rad/s motor turned 7.2 rad in 0.12 s.
"""

from __future__ import annotations

import math
from typing import Any

#: ``swMotionStudyType_e``: Motion Analysis, Animation.
MOTION_ANALYSIS, ANIMATION = 4, 1
#: ``swFeatureNameID_e``: gravity, rotary motor.
GRAVITY, ROTARY_MOTOR = 74, 78
#: Motion Analysis output frames per second.
FPS = 25
#: Longest study (s), most rows returned per component, most frames tracked.
MAX_DURATION_S, MAX_SAMPLES, MAX_TRACKED = 600.0, 500, 2000
#: A frame-to-frame turn above this (deg) may be miscounted.
FAST_TURN_DEG = 150.0
#: Gravity directions, with ``(Axis, ReverseDirection)``.
GRAVITY_DIRECTIONS = {
    "-x": (0, True),
    "+x": (0, False),
    "-y": (1, True),
    "+y": (1, False),
    "-z": (2, True),
    "+z": (2, False),
}
_RPM_TO_RAD_S = 2 * math.pi / 60

# ---- pure helpers ------------------------------------------------------------------


def _positive(value: Any, label: str, high: float) -> float:
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 < value <= high
    ):
        raise ValueError(f"{label} must be a number above 0, at most {high:g}.")
    return float(value)


def motion_request(name: Any, duration_s: Any, gravity: Any) -> dict[str, Any]:
    """The checked study name, duration and gravity direction.

    Raises:
        ValueError: For a bad name, duration or direction.
    """
    label = str(name or "").strip()
    if not label:
        raise ValueError("name must name the motion study.")
    duration = _positive(duration_s, "duration_s", MAX_DURATION_S)
    direction = None
    if gravity is not None:
        direction = str(gravity).strip().casefold().replace(" ", "")
        direction = {"x": "+x", "y": "+y", "z": "+z"}.get(direction, direction)
        if direction not in GRAVITY_DIRECTIONS:
            raise ValueError(
                "gravity must be one of: -x, +x, -y, +y, -z, +z (or null for none)."
            )
    return {"name": label, "duration_s": duration, "gravity": direction}


def motor_request(component: Any, face_point_mm: Any, speed_rpm: Any) -> dict[str, Any]:
    """The checked motor.

    Raises:
        ValueError: For a missing component, a bad point or speed.
    """
    from .sketch_edits import model_point

    name = str(component or "").strip()
    if not name:
        raise ValueError("component must name the component the motor turns.")
    point = model_point(face_point_mm, "face_point_mm")
    if (
        isinstance(speed_rpm, bool)
        or not isinstance(speed_rpm, (int, float))
        or not math.isfinite(speed_rpm)
        or speed_rpm == 0
        or abs(speed_rpm) > 1e5
    ):
        raise ValueError("speed_rpm must be a non-zero number of rpm, at most 1e5.")
    return {"component": name, "point": point, "speed_rpm": float(speed_rpm)}


def frame_times(duration_s: float, max_samples: int = MAX_TRACKED) -> list[float]:
    """The output frames' times, every ``k``-th so there are at most ``max_samples``."""
    frames = max(1, math.ceil(duration_s * FPS - 1e-9))
    step = duration_s / frames
    stride = max(1, math.ceil((frames + 1) / max_samples))
    picks = list(range(0, frames + 1, stride))
    if picks[-1] != frames:
        picks.append(frames)
    return [round(k * step, 9) for k in picks]


def _rotation(data: list[float]) -> list[list[float]]:
    return [data[0:3], data[3:6], data[6:9]]


def _relative(a: list[list[float]], b: list[list[float]]) -> list[list[float]]:
    """``a^T b``: the rotation from ``a`` to ``b``."""
    return [
        [sum(a[k][i] * b[k][j] for k in range(3)) for j in range(3)] for i in range(3)
    ]


def rotation_step(before: list[float], after: list[float]) -> tuple[float, list[float]]:
    """The angle (deg, 0-180) and unit axis of the turn between two transforms."""
    r = _relative(_rotation(before), _rotation(after))
    cos = max(-1.0, min(1.0, (r[0][0] + r[1][1] + r[2][2] - 1) / 2))
    angle = math.degrees(math.acos(cos))
    axis = [r[2][1] - r[1][2], r[0][2] - r[2][0], r[1][0] - r[0][1]]
    size = math.sqrt(sum(v * v for v in axis))
    if size < 1e-12:
        return angle, [0.0, 0.0, 0.0]
    return angle, [v / size for v in axis]


def track(transforms: list[list[float]], times: list[float]) -> list[dict[str, Any]]:
    """Rows of ``time_s``, ``origin_mm`` and the unwrapped ``rotation_deg``.

    The rotation is summed frame to frame about the first axis it turns
    about (a frame must turn less than 180 degrees), signed by that axis.
    """
    rows: list[dict[str, Any]] = []
    total, reference = 0.0, None
    for i, (data, t) in enumerate(zip(transforms, times, strict=True)):
        step = 0.0
        if i:
            angle, axis = rotation_step(transforms[i - 1], data)
            step = angle
            if angle > 1e-9:
                if reference is None:
                    reference = axis
                sign = (
                    1.0
                    if sum(a * r for a, r in zip(axis, reference, strict=True)) >= 0
                    else -1.0
                )
                total += sign * angle
        rows.append(
            {
                "time_s": round(t, 6),
                "origin_mm": [round(v * 1000.0, 4) for v in data[9:12]],
                "rotation_deg": round(total, 4),
                "step_deg": step,
            }
        )
    return rows


def sample(rows: list[dict[str, Any]], max_samples: int) -> list[dict[str, Any]]:
    """At most ``max_samples`` rows, evenly spread, first and last kept."""
    stride = max(1, math.ceil(len(rows) / max_samples))
    picked = rows[::stride]
    if picked[-1] is not rows[-1]:
        picked.append(rows[-1])
    return [{k: v for k, v in row.items() if k != "step_deg"} for row in picked]


def summary(rows: list[dict[str, Any]]) -> dict[str, Any]:
    """Displacement and average speeds from the first row to the last."""
    first, last = rows[0], rows[-1]
    span = last["time_s"] - first["time_s"]
    moved = [b - a for a, b in zip(first["origin_mm"], last["origin_mm"], strict=True)]
    out: dict[str, Any] = {
        "displacement_mm": [round(v, 4) for v in moved],
        "rotation_deg": last["rotation_deg"],
    }
    if span > 0:
        out["average_velocity_mm_s"] = [round(v / span, 4) for v in moved]
        out["average_speed_rpm"] = round(last["rotation_deg"] / 360.0 / span * 60, 4)
    if max(row.get("step_deg", 0.0) for row in rows) > FAST_TURN_DEG:
        out["note"] = (
            "It turns close to half a turn or more between frames (25 per "
            "second), so rotation_deg may be miscounted: above about 600 rpm "
            "use the motor's own speed."
        )
    return out


# ---- COM side ---------------------------------------------------------------------


class MotionUnavailableError(RuntimeError):
    """SOLIDWORKS Motion is not there (licence or add-in)."""


def manager(adapter: Any) -> Any:
    """The active assembly's ``IMotionStudyManager``."""
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    ext = model.Extension
    flag(adapter, ext, "GetMotionStudyManager")
    mgr = _sw_type_info.flagged(ext.GetMotionStudyManager(), "IMotionStudyManager")
    flag(
        adapter,
        mgr,
        "GetMotionStudyNames",
        "GetMotionStudy",
        "CreateMotionStudy",
    )
    return mgr


def study_names(adapter: Any) -> list[str]:
    """The assembly's motion studies."""
    mgr = manager(adapter)
    return [str(n) for n in (adapter._attempt(lambda: mgr.GetMotionStudyNames()) or ())]


def _flagged_study(adapter: Any, study: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    study = _sw_type_info.flagged(study, "IMotionStudy")
    flag(
        adapter,
        study,
        "Activate",
        "CreateDefinition",
        "CreateFeature",
        "Calculate",
        "SetDuration",
        "GetDuration",
        "SetTime",
        "GetMotionFeaturesCount",
    )
    return study


def get_study(adapter: Any, name: str | None) -> Any:
    """The named motion study, or the active (else first) one.

    Raises:
        LookupError: Naming the studies there are.
    """
    names = study_names(adapter)
    mgr = manager(adapter)
    if name is None:
        for candidate in names:
            study = _flagged_study(adapter, mgr.GetMotionStudy(candidate))
            if adapter._attempt(lambda s=study: s.IsActive, False):
                return study
        if names:
            return _flagged_study(adapter, mgr.GetMotionStudy(names[0]))
    elif name in names:
        return _flagged_study(adapter, mgr.GetMotionStudy(name))
    raise LookupError(
        f"No motion study named {name!r}; the assembly has: "
        f"{', '.join(names) or 'none'}."
    )


def is_cylinder(adapter: Any, face: Any) -> bool:
    """True when an ``IFace2`` lies on a cylinder."""
    from .com_utils import flag
    from .io import _sw_type_info

    handle = _sw_type_info.flagged(face, "IFace2")
    flag(adapter, handle, "GetSurface")
    surface = adapter._attempt(lambda: handle.GetSurface())
    if surface is None:
        return False
    surface = _sw_type_info.flagged(surface, "ISurface")
    flag(adapter, surface, "IsCylinder")
    return bool(adapter._attempt(lambda: surface.IsCylinder(), False))


def component(adapter: Any, name: str) -> Any:
    """The top-level ``IComponent2`` named ``name``.

    Raises:
        LookupError: Naming the components there are.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    assembly = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    flag(adapter, assembly, "GetComponents")
    found = {}
    for raw in adapter._attempt(lambda: assembly.GetComponents(True)) or ():
        comp = _sw_type_info.flagged(raw, "IComponent2")
        found[str(adapter._attempt(lambda c=comp: c.Name2, ""))] = comp
    if name not in found:
        raise LookupError(
            f"No component named {name!r}; the assembly has: {', '.join(found)}."
        )
    return found[name]


class SolidWorksMotionStudyMixin:
    """Motion Analysis studies: gravity, rotary motors, positions over time."""

    currentModel: Any
    _handle_com_operation: Any

    def _motion_check(self, operation: str) -> Any:
        from .io import _doc_type
        from .simulation import _invalid

        if not self.currentModel:
            return _invalid("No active model")
        if _doc_type(self) not in (None, 2):
            return _invalid(f"{operation} works on an assembly.")
        return None

    async def create_motion_study(
        self, name: str, duration_s: float, gravity: str | None = "-y"
    ) -> Any:
        """See ``SolidWorksAdapter.create_motion_study``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = motion_request(name, duration_s, gravity)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = self._motion_check("create_motion_study")
        if failure:
            return failure

        def _create() -> dict[str, Any]:
            mgr = manager(self)
            if request["name"] in study_names(self):
                study = _flagged_study(self, mgr.GetMotionStudy(request["name"]))
            else:
                study = _flagged_study(self, mgr.CreateMotionStudy())
                study.Name = request["name"]
            study.Activate()
            study.StudyType = MOTION_ANALYSIS
            if self._attempt(lambda: int(study.StudyType)) != MOTION_ANALYSIS:
                raise MotionUnavailableError(
                    "SOLIDWORKS did not make the study Motion Analysis: it needs "
                    "SOLIDWORKS Motion (Premium or Simulation), with the "
                    "SOLIDWORKS Motion add-in on under Tools > Add-ins."
                )
            study.SetDuration(request["duration_s"])
            reply: dict[str, Any] = {
                "name": str(self._attempt(lambda: study.Name) or request["name"]),
                "study_type": "motion_analysis",
                "duration_s": float(self._attempt(lambda: study.GetDuration(), 0.0)),
                "gravity": None,
            }
            direction = request["gravity"]
            if direction is not None:
                from .io import _sw_type_info

                data = _sw_type_info.flagged(
                    study.CreateDefinition(GRAVITY), "ISimulationGravityFeatureData"
                )
                axis, reverse = GRAVITY_DIRECTIONS[direction]
                data.Axis = axis
                data.ReverseDirection = reverse
                feature = study.CreateFeature(data)
                if feature is None:
                    raise RuntimeError("SOLIDWORKS did not add gravity to the study.")
                reply["gravity"] = {
                    "direction": direction,
                    "strength_m_s2": float(self._attempt(lambda: data.Strength, 0.0)),
                    "feature": str(self._attempt(lambda: feature.Name) or "Gravity"),
                }
            return reply

        return run_clean(self, "create_motion_study", _create)

    async def add_motion_motor(
        self,
        component_name: str,
        face_point_mm: list[float],
        speed_rpm: float,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_motion_motor``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = motor_request(component_name, face_point_mm, speed_rpm)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = self._motion_check("add_motion_motor")
        if failure:
            return failure

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .face_selection import FaceEdgeSelector
            from .io import _sw_type_info

            target = get_study(self, study)
            target.Activate()
            comp = component(self, request["component"])
            flag(self, comp, "IsFixed")
            if self._attempt(lambda: bool(comp.IsFixed()), False):
                raise ValueError(
                    f"{request['component']} is fixed, so a motor cannot turn it: "
                    "mate it so it can turn (e.g. concentric) and float it with "
                    "set_component_state."
                )
            selector = FaceEdgeSelector(self)
            face = selector.face_at_point(
                selector.component_faces(comp), request["point"]
            )
            if not is_cylinder(self, face.handle):
                raise ValueError(
                    f"The face of {request['component']} at {request['point']} mm is "
                    "not cylindrical: a rotary motor goes on a cylindrical face, its "
                    "axis the turning axis."
                )
            data = _sw_type_info.flagged(
                target.CreateDefinition(ROTARY_MOTOR), "ISimulationMotorFeatureData"
            )
            flag(self, data, "ConstantSpeedMotor")
            data.Location = face.handle
            data.DirectionReference = face.handle
            rad_s = request["speed_rpm"] * _RPM_TO_RAD_S
            data.ConstantSpeedMotor(abs(rad_s))
            if rad_s < 0:
                data.ReverseDirection = True
            read = self._attempt(lambda: float(data.Velocity))
            if read is None or abs(read - abs(rad_s)) > 1e-6 * abs(rad_s):
                raise RuntimeError(
                    f"SOLIDWORKS set the motor to {read} rad/s, not {abs(rad_s)}."
                )
            before = int(self._attempt(lambda: target.GetMotionFeaturesCount(), 0))
            feature = target.CreateFeature(data)
            after = int(self._attempt(lambda: target.GetMotionFeaturesCount(), 0))
            if feature is None or after <= before:
                raise RuntimeError("SOLIDWORKS did not add the motor.")
            return {
                "study": str(self._attempt(lambda: target.Name) or ""),
                "motor": str(self._attempt(lambda: feature.Name) or "RotaryMotor"),
                "component": request["component"],
                "speed_rpm": request["speed_rpm"],
                "speed_rad_s": round(rad_s, 6),
            }

        return run_clean(self, "add_motion_motor", _add)

    async def run_motion_study(self, study: str | None = None) -> Any:
        """See ``SolidWorksAdapter.run_motion_study``."""
        import time

        from .com_utils import run_clean

        failure = self._motion_check("run_motion_study")
        if failure:
            return failure

        def _run() -> dict[str, Any]:
            target = get_study(self, study)
            target.Activate()
            if self._attempt(lambda: int(target.StudyType)) != MOTION_ANALYSIS:
                raise ValueError(
                    f"Motion study {target.Name!r} is not a Motion Analysis study: "
                    "make it with create_motion_study."
                )
            started = time.perf_counter()
            if not target.Calculate():
                raise RuntimeError(
                    f"SOLIDWORKS could not calculate motion study {target.Name!r} "
                    "(check the mates leave something free to move)."
                )
            duration = float(self._attempt(lambda: target.GetDuration(), 0.0))
            return {
                "study": str(target.Name),
                "duration_s": duration,
                "frames": max(1, math.ceil(duration * FPS - 1e-9)),
                "features": int(
                    self._attempt(lambda: target.GetMotionFeaturesCount(), 0)
                ),
                "solve_seconds": round(time.perf_counter() - started, 2),
            }

        return run_clean(self, "run_motion_study", _run)

    async def get_motion_results(
        self,
        components: list[str],
        study: str | None = None,
        max_samples: int = 50,
    ) -> Any:
        """See ``SolidWorksAdapter.get_motion_results``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        names = [str(c).strip() for c in (components or []) if str(c).strip()]
        if not names:
            return _invalid("components must name one or more components.")
        if (
            isinstance(max_samples, bool)
            or not isinstance(max_samples, int)
            or not (2 <= max_samples <= MAX_SAMPLES)
        ):
            return _invalid(
                f"max_samples must be a whole number from 2 to {MAX_SAMPLES}."
            )
        failure = self._motion_check("get_motion_results")
        if failure:
            return failure

        def _read() -> dict[str, Any]:
            target = get_study(self, study)
            target.Activate()
            comps = {n: component(self, n) for n in names}
            duration = float(self._attempt(lambda: target.GetDuration(), 0.0))
            times = frame_times(duration)
            frame = duration / max(1, math.ceil(duration * FPS - 1e-9))
            transforms: dict[str, list[list[float]]] = {n: [] for n in names}
            for t in times:
                target.SetTime(t + frame * 1e-3)
                for n, comp in comps.items():
                    data = list(
                        self._attempt(lambda c=comp: c.Transform2.ArrayData) or ()
                    )
                    if len(data) < 12:
                        raise RuntimeError(f"SOLIDWORKS did not place {n} at {t} s.")
                    transforms[n].append(data)
            results = {}
            for n in names:
                rows = track(transforms[n], times)
                results[n] = {**summary(rows), "frames": sample(rows, max_samples)}
            return {
                "study": str(target.Name),
                "duration_s": duration,
                "components": results,
            }

        return run_clean(self, "get_motion_results", _read)
