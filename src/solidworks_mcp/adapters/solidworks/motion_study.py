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
* ``CreateDefinition(79)`` is a linear spring
  (``ISimulationLinearSpringFeatureData``): ``SetEndPoints(face_a, face_b)``,
  ``SpringConstant`` in N/m and ``FreeLength`` in m (0 by default, not the
  gap; ``probe_motion_spring.py``). A 0.1872 kg block on a 10 N/m spring
  stretched 10 mm swung 75 + 10 cos(7.309 t) mm: 65.24 at 0.4 s.
* ``CreateDefinition(75)`` is a force (``ISimulationForceFeatureData``):
  ``ActionLocation`` and ``ActionDirection`` a face (the force along its
  outward normal; ``ReverseDirection`` flips it), ``ActionType`` 0 (action
  only), ``ForceFunctionType`` 0 (constant), ``FunctionConstantValue`` in N
  (``probe_motion_force.py``). 1 N on the 0.1872 kg block moved it
  F t^2 / (2 m): 106.84 mm at 0.2 s, 2 670.9 at 1 s.
* ``CreateDefinition(76)`` is a torque (the same data, ``ForceType`` 1) on a
  cylindrical face, N.m: 0.001 N.m turned a hinged 0.09802 kg disc
  (I = 1.96e-5) 58.45 deg in 0.2 s (alpha t^2 / 2).
  ``CreateDefinition(83)`` is a linear damper
  (``ISimulationDamperFeatureData``: ``SetEndPoints``, ``DampingConstant``
  N.s/m): 0.5 on the spring's block read 69.633 mm at 0.4 s (damped swing,
  hand 69.63). ``CreateFeature`` can hand back an older feature, so a new
  feature's name is the one ``GetMotionFeatures`` did not list before
  (``probe_motion_torque``, ``probe_motion_damper``).
* Motor profiles (2026-12-12, com-api-pitfalls #118): ``CreateDefinition(77)``
  is a linear motor (``MotorType`` 0; a flat face, moving along its outward
  normal), 78 rotary (``MotorType`` 1). ``DistanceMotor(distance, start,
  duration)`` (rad or m, s) sets ``MotionType`` 1: a cubic ramp
  ``d (3x^2 - 2x^3)``, ``x = (t - start) / duration``, then the motor holds
  the part there (90 deg from 0.2 s to 0.7 s read 21.750 deg at 0.36 s).
  ``OscillatingMotor(amplitude, frequency)`` (rad or m, Hz) sets
  ``MotionType`` 2: the part swings between its start and ``amplitude``
  away, ``amplitude (1 - cos 2 pi f t) / 2`` (30 deg, 2 Hz read 14.058 at
  0.12 s). ``RelativeComponent`` drives it relative to another component:
  60 rpm on a disc already turning at 60 rpm turned 720 deg in 1 s.
* Motion Analysis needs the SOLIDWORKS Motion add-in loaded:
  ``ISldWorks.LoadAddIn(<install folder>\\cmotionsw.dll)`` returns 0 and the
  study then takes ``StudyType`` 4 (``GetAddInObject`` still gives None).
"""

from __future__ import annotations

import math
from typing import Any

#: ``swMotionStudyType_e``: Motion Analysis, Animation.
MOTION_ANALYSIS, ANIMATION = 4, 1
#: ``swFeatureNameID_e``: gravity, rotary motor, linear spring.
GRAVITY, ROTARY_MOTOR, LINEAR_SPRING, LINEAR_FORCE = 74, 78, 79, 75
TORQUE, LINEAR_DAMPER = 76, 83
#: Motor kinds, with their ``swFeatureNameID_e``.
MOTOR_KINDS = {"rotary": 78, "linear": 77}
#: ``ISimulationMotorFeatureData.MotionType`` of each motion.
MOTOR_MOTIONS = {"constant": 0, "distance": 1, "oscillating": 2}
#: The SOLIDWORKS Motion add-in, in the install folder.
MOTION_ADDIN_DLL = "cmotionsw.dll"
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


def gravity_conflict(name: str, has: str, asked: str | None) -> str:
    """The refusal of a gravity an existing study cannot be given.

    There is no known way to remove a motion feature through the API, and a
    second gravity would act on top of the first.
    """
    return (
        f"Motion study {name!r} already has {has}, and gravity "
        f"{asked or 'null'} was asked for: this tool cannot change or remove a "
        "study's gravity. Create a study with another name, or edit it in the "
        "MotionManager."
    )


#: Profile fields each motion takes, by motor kind.
_MOTOR_FIELDS = {
    ("rotary", "constant"): ("speed_rpm",),
    ("linear", "constant"): ("speed_mm_s",),
    ("rotary", "distance"): ("distance_deg", "start_s", "duration_s"),
    ("linear", "distance"): ("distance_mm", "start_s", "duration_s"),
    ("rotary", "oscillating"): ("amplitude_deg", "frequency_hz"),
    ("linear", "oscillating"): ("amplitude_mm", "frequency_hz"),
}
_ALL_MOTOR_FIELDS = sorted({f for fields in _MOTOR_FIELDS.values() for f in fields})


def _number(value: Any, label: str, low: float, high: float, zero: bool) -> float:
    """``value`` as a float with ``low <= |value| <= high`` (0 allowed if ``zero``)."""
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or abs(value) > high
        or value < low
        or (value == 0 and not zero)
    ):
        raise ValueError(label)
    return float(value)


def motor_request(
    component: Any,
    face_point_mm: Any,
    speed_rpm: Any = None,
    profile: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """The checked motor.

    ``profile`` holds ``motor_type`` (rotary, linear), ``motion`` (constant,
    distance, oscillating), ``relative_to`` and the motion's own fields
    (``_MOTOR_FIELDS``); a rotary constant-speed motor needs only
    ``speed_rpm``.

    Raises:
        ValueError: For a missing component, a bad point, kind, motion or
            value, or a field the motion does not take.
    """
    from .sketch_edits import model_point

    name = str(component or "").strip()
    if not name:
        raise ValueError("component must name the component the motor drives.")
    point = model_point(face_point_mm, "face_point_mm")
    given = {k: v for k, v in dict(profile or {}).items() if v is not None}
    kind = str(given.pop("motor_type", "rotary")).strip().lower()
    if kind not in MOTOR_KINDS:
        raise ValueError("motor_type must be 'rotary' or 'linear'.")
    motion = str(given.pop("motion", "constant")).strip().lower()
    if motion not in MOTOR_MOTIONS:
        raise ValueError("motion must be 'constant', 'distance' or 'oscillating'.")
    relative = str(given.pop("relative_to", "") or "").strip() or None
    if relative == name:
        raise ValueError("relative_to must name another component, not the one driven.")
    if speed_rpm is not None:
        given["speed_rpm"] = speed_rpm
    allowed = _MOTOR_FIELDS[(kind, motion)]
    unknown = sorted(set(given) - set(allowed))
    if unknown:
        raise ValueError(
            f"A {motion} {kind} motor takes {', '.join(allowed)}, not "
            f"{', '.join(unknown)}."
        )
    request: dict[str, Any] = {
        "component": name,
        "point": point,
        "motor_type": kind,
        "motion": motion,
        "relative_to": relative,
    }
    unit = "rpm" if kind == "rotary" else "mm/s"
    if motion == "constant":
        field = allowed[0]
        request[field] = _number(
            given.get(field),
            f"{field} must be a non-zero speed in {unit}, at most 1e5.",
            -1e5,
            1e5,
            zero=False,
        )
    elif motion == "distance":
        field = allowed[0]
        request[field] = _number(
            given.get(field),
            f"{field} must be a non-zero distance, at most 1e5; negative "
            "goes the other way.",
            -1e5,
            1e5,
            zero=False,
        )
        request["start_s"] = _number(
            given.get("start_s", 0.0),
            f"start_s must be 0 to {MAX_DURATION_S:g} s.",
            0.0,
            MAX_DURATION_S,
            zero=True,
        )
        request["duration_s"] = _number(
            given.get("duration_s"),
            f"duration_s must be above 0 and at most {MAX_DURATION_S:g} s.",
            0.0,
            MAX_DURATION_S,
            zero=False,
        )
    else:
        field = allowed[0]
        request[field] = _number(
            given.get(field),
            f"{field} must be above 0 and at most 1e5: the part swings between "
            "its start and that far away.",
            0.0,
            1e5,
            zero=False,
        )
        request["frequency_hz"] = _number(
            given.get("frequency_hz"),
            "frequency_hz must be above 0 and at most 1000 Hz.",
            0.0,
            1000.0,
            zero=False,
        )
    return request


def motor_travel(request: dict[str, Any], t: float) -> float:
    """How far a motor has driven its part at ``t`` s (deg or mm).

    Constant speed runs from 0 s; a distance motor ramps along the cubic
    SOLIDWORKS uses and then holds; an oscillating one swings between the
    start and its amplitude.
    """
    motion = request["motion"]
    if motion == "constant":
        if request["motor_type"] == "rotary":
            return request["speed_rpm"] * 6.0 * t
        return request["speed_mm_s"] * t
    if motion == "distance":
        distance = request.get("distance_deg", request.get("distance_mm"))
        x = min(max((t - request["start_s"]) / request["duration_s"], 0.0), 1.0)
        return distance * (3 * x * x - 2 * x * x * x)
    amplitude = request.get("amplitude_deg", request.get("amplitude_mm"))
    return amplitude * (1 - math.cos(2 * math.pi * request["frequency_hz"] * t)) / 2


def spring_request(
    component_a: Any,
    face_point_a_mm: Any,
    component_b: Any,
    face_point_b_mm: Any,
    stiffness_n_mm: Any,
    free_length_mm: Any,
) -> dict[str, Any]:
    """The checked spring.

    Raises:
        ValueError: For a missing component, a bad point, stiffness or length.
    """
    from .sketch_edits import model_point

    ends = []
    for label, name, point in (
        ("component_a", component_a, face_point_a_mm),
        ("component_b", component_b, face_point_b_mm),
    ):
        text = str(name or "").strip()
        if not text:
            raise ValueError(f"{label} must name a component the spring joins.")
        ends.append((text, model_point(point, f"face_point_{label[-1]}_mm")))
    if ends[0][0] == ends[1][0]:
        raise ValueError("component_a and component_b must be two components.")
    stiffness = _positive(stiffness_n_mm, "stiffness_n_mm", 1e6)
    if (
        isinstance(free_length_mm, bool)
        or not isinstance(free_length_mm, (int, float))
        or not math.isfinite(free_length_mm)
        or not 0 <= free_length_mm <= 1e5
    ):
        raise ValueError("free_length_mm must be a length from 0 to 1e5 mm.")
    return {
        "ends": ends,
        "stiffness_n_mm": stiffness,
        "free_length_mm": float(free_length_mm),
    }


def force_request(
    component_name: Any, face_point_mm: Any, force_n: Any
) -> dict[str, Any]:
    """The checked force.

    Raises:
        ValueError: For a missing component, a bad point or force.
    """
    from .sketch_edits import model_point

    name = str(component_name or "").strip()
    if not name:
        raise ValueError("component must name the component the force pushes.")
    point = model_point(face_point_mm, "face_point_mm")
    if (
        isinstance(force_n, bool)
        or not isinstance(force_n, (int, float))
        or not math.isfinite(force_n)
        or force_n == 0
        or abs(force_n) > 1e9
    ):
        raise ValueError("force_n must be a non-zero number of newtons, at most 1e9.")
    return {"component": name, "point": point, "force_n": float(force_n)}


def torque_request(
    component_name: Any, face_point_mm: Any, torque_n_m: Any
) -> dict[str, Any]:
    """The checked torque.

    Raises:
        ValueError: For a missing component, a bad point or torque.
    """
    from .sketch_edits import model_point

    name = str(component_name or "").strip()
    if not name:
        raise ValueError("component must name the component the torque turns.")
    point = model_point(face_point_mm, "face_point_mm")
    if (
        isinstance(torque_n_m, bool)
        or not isinstance(torque_n_m, (int, float))
        or not math.isfinite(torque_n_m)
        or torque_n_m == 0
        or abs(torque_n_m) > 1e9
    ):
        raise ValueError("torque_n_m must be a non-zero number of N.m, at most 1e9.")
    return {"component": name, "point": point, "torque_n_m": float(torque_n_m)}


def damper_request(
    component_a: Any,
    face_point_a_mm: Any,
    component_b: Any,
    face_point_b_mm: Any,
    damping_n_s_mm: Any,
) -> dict[str, Any]:
    """The checked damper (the ends checked as a spring's).

    Raises:
        ValueError: For a missing component, a bad point or damping.
    """
    try:
        ends = spring_request(
            component_a, face_point_a_mm, component_b, face_point_b_mm, 1.0, 0.0
        )["ends"]
    except ValueError as exc:
        raise ValueError(str(exc).replace("spring", "damper")) from None
    damping = _positive(damping_n_s_mm, "damping_n_s_mm", 1e6)
    return {"ends": ends, "damping_n_s_mm": damping}


def frame_times(duration_s: float, max_samples: int = MAX_TRACKED) -> list[float]:
    """The output frames' times, every ``k``-th so there are at most ``max_samples``."""
    frames = max(1, math.ceil(duration_s * FPS - 1e-9))
    step = duration_s / frames
    stride = max(1, math.ceil((frames + 1) / max_samples))
    picks = list(range(0, frames + 1, stride))
    if picks[-1] != frames:
        picks.append(frames)
    return [round(k * step, 9) for k in picks]


def trace_request(
    component_name: str,
    point_mm: list[float] | None,
    samples: int | None,
    reference_mm: list[float] | None,
) -> tuple[str, list[float], list[float] | None]:
    """Check the component name, sample count and both coordinate triples."""
    from .sketch_edits import model_point

    name = (component_name or "").strip()
    if not name:
        raise ValueError("component must name the component to trace.")
    if samples is not None and (
        not isinstance(samples, int) or not 2 <= samples <= 1000
    ):
        raise ValueError("samples must be a whole number from 2 to 1000.")
    point = (
        model_point(point_mm, "point_mm") if point_mm is not None else [0.0, 0.0, 0.0]
    )
    reference = (
        model_point(reference_mm, "reference_mm") if reference_mm is not None else None
    )
    if not all(math.isfinite(v) for v in point + (reference or [])):
        raise ValueError("Motion trace coordinates must be finite.")
    return name, point, reference


def trace_times(duration: float, samples: int | None) -> list[float]:
    """Include both ends, with no display limit on native frames."""
    intervals = samples - 1 if samples else max(1, math.ceil(duration * FPS - 1e-9))
    return [duration * (i / intervals) for i in range(intervals + 1)]


#: Added to every motion result. Playing a study moves the components, so
#: comparing their places, as for the other studies, would prove nothing.
UNCHECKED = {
    "geometry_since_solve": "unknown",
    "freshness_note": (
        "Whether the assembly changed since the study was calculated is not "
        "checked: after any change call run_motion_study first"
    ),
}


def point_trace(
    study: str,
    name: str,
    point: list[float],
    reference: list[float] | None,
    times: list[float],
    transforms: list[list[float]],
) -> dict[str, Any]:
    """Apply scale before rotation and translation. Measure the sampled polyline."""
    from itertools import pairwise

    from .simulation_probe import transform_point

    positions = []
    for data in transforms:
        scale = data[12] if len(data) > 12 else 1.0
        positions.append(transform_point(data, [scale * v for v in point]))
    result: dict[str, Any] = {
        "study": study,
        "component": name,
        "point_mm": point,
        "duration_s": times[-1],
        "path": [
            {"time_s": t, "x_mm": x, "y_mm": y, "z_mm": z}
            for t, (x, y, z) in zip(times, positions, strict=True)
        ],
        **UNCHECKED,
        "path_length_mm": math.fsum(math.dist(a, b) for a, b in pairwise(positions)),
        "bounding_box_mm": {
            "min": [min(axis) for axis in zip(*positions, strict=True)],
            "max": [max(axis) for axis in zip(*positions, strict=True)],
        },
    }
    if reference is not None:
        result["reference_mm"] = reference
        result["max_distance_mm"] = max(math.dist(p, reference) for p in positions)
    return result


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


def _read_transforms(
    adapter: Any,
    target: Any,
    comps: dict[str, Any],
    times: list[float],
    duration: float,
) -> dict[str, list[list[float]]]:
    """Read all requested components at each time. Nudge frame boundaries (#91)."""
    frame = duration / max(1, math.ceil(duration * FPS - 1e-9))
    transforms: dict[str, list[list[float]]] = {n: [] for n in comps}
    for t in times:
        at_frame = frame and abs(t - round(t / frame) * frame) < 1e-9
        seek = min(duration, t + frame * 1e-3) if at_frame and t else t
        if not target.SetTime(seek):
            raise RuntimeError(f"SOLIDWORKS could not set motion time to {t} s.")
        for n, comp in comps.items():
            data = list(adapter._attempt(lambda c=comp: c.Transform2.ArrayData) or ())
            if len(data) < 12:
                raise RuntimeError(f"SOLIDWORKS did not place {n} at {t} s.")
            transforms[n].append(data)
    return transforms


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
        "GetTime",
        "GetResults",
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


def feature_names(adapter: Any, study: Any) -> list[str]:
    """The study's motion feature names (empty when unreadable)."""
    from .com_utils import flag

    flag(adapter, study, "GetMotionFeatures")
    features = adapter._attempt(lambda: study.GetMotionFeatures()) or ()
    return [str(adapter._attempt(lambda f=f: f.Name) or "") for f in features]


def kept_gravity(
    adapter: Any, study: Any, name: str, asked: str | None
) -> dict[str, Any] | None:
    """The gravity an existing ``study`` already has, as the reply gives it.

    None when it has none. A gravity feature's type is ``AEMGravity``; its
    name counts when the type cannot be read.

    Raises:
        ValueError: When the gravity there is not the one ``asked`` for, or
            cannot be read.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    if not int(adapter._attempt(lambda: study.GetMotionFeaturesCount(), 0) or 0):
        return None
    flag(adapter, study, "GetMotionFeatures")
    listed = adapter._attempt(lambda: list(study.GetMotionFeatures()))
    if listed is None:
        raise ValueError(
            gravity_conflict(name, "motion features that could not be read", asked)
        )
    found: list[dict[str, Any]] = []
    for raw in listed:
        feature = _sw_type_info.flagged(raw, "IFeature")
        flag(adapter, feature, "GetTypeName2", "GetDefinition")
        label = str(adapter._attempt(lambda f=feature: f.Name) or "")
        kind = str(adapter._attempt(lambda f=feature: f.GetTypeName2()) or label)
        if "gravity" not in kind.casefold():
            continue
        data = _sw_type_info.flagged(
            adapter._attempt(lambda f=feature: f.GetDefinition()),
            "ISimulationGravityFeatureData",
        )
        axis = adapter._attempt(
            lambda d=data: (
                (int(d.Axis), bool(d.ReverseDirection))
                if d.DirectionReference is None
                else None  # along an edge or a face's normal, not an axis
            )
        )
        found.append(
            {
                "direction": next(
                    (k for k, v in GRAVITY_DIRECTIONS.items() if v == axis), None
                ),
                "strength_m_s2": float(
                    adapter._attempt(lambda d=data: d.Strength, 0.0) or 0.0
                ),
                "feature": label or "Gravity",
            }
        )
    if not found:
        return None
    if len(found) == 1 and asked is not None and found[0]["direction"] == asked:
        return found[0]
    has = ", ".join(
        f"gravity {g['direction'] or 'in a direction that could not be read'} "
        f"({g['feature']})"
        for g in found
    )
    raise ValueError(gravity_conflict(name, has, asked))


def new_feature(adapter: Any, study: Any, data: Any, kind: str, fallback: str) -> str:
    """Add ``data`` to ``study`` and return the new feature's name.

    ``CreateFeature`` can hand back an older feature, so the name is the one
    the study did not have before.

    Raises:
        RuntimeError: When the study's feature count does not grow.
    """
    before = int(adapter._attempt(lambda: study.GetMotionFeaturesCount(), 0))
    names = set(feature_names(adapter, study))
    feature = study.CreateFeature(data)
    after = int(adapter._attempt(lambda: study.GetMotionFeaturesCount(), 0))
    if feature is None or after <= before:
        raise RuntimeError(f"SOLIDWORKS did not add the {kind}.")
    added = [n for n in feature_names(adapter, study) if n and n not in names]
    if added:
        return added[-1]
    return str(adapter._attempt(lambda: feature.Name) or fallback)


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


def _drive(adapter: Any, data: Any, request: dict[str, Any]) -> dict[str, Any]:
    """Give the motor data its motion; the reply's profile fields.

    Raises:
        RuntimeError: When SOLIDWORKS did not take the speed or the motion.
    """
    rotary = request["motor_type"] == "rotary"
    to_si = math.radians if rotary else (lambda mm: mm / 1000.0)
    motion = request["motion"]
    reply: dict[str, Any]
    if motion == "constant":
        if rotary:
            value = request["speed_rpm"] * _RPM_TO_RAD_S
            reply = {"speed_rpm": request["speed_rpm"], "speed_rad_s": round(value, 6)}
        else:
            value = request["speed_mm_s"] / 1000.0
            reply = {"speed_mm_s": request["speed_mm_s"]}
        data.ConstantSpeedMotor(abs(value))
        read = adapter._attempt(lambda: float(data.Velocity))
        if read is None or abs(read - abs(value)) > 1e-6 * abs(value):
            raise RuntimeError(
                f"SOLIDWORKS set the motor to {read}, not {abs(value)} "
                f"{'rad/s' if rotary else 'm/s'}."
            )
    elif motion == "distance":
        field = "distance_deg" if rotary else "distance_mm"
        value = request[field]
        data.DistanceMotor(abs(to_si(value)), request["start_s"], request["duration_s"])
        reply = {
            field: value,
            "start_s": request["start_s"],
            "duration_s": request["duration_s"],
        }
    else:
        field = "amplitude_deg" if rotary else "amplitude_mm"
        value = request[field]
        data.OscillatingMotor(to_si(value), request["frequency_hz"])
        reply = {field: value, "frequency_hz": request["frequency_hz"]}
    if value < 0:
        data.ReverseDirection = True
    read_motion = adapter._attempt(lambda: int(data.MotionType))
    if read_motion != MOTOR_MOTIONS[motion]:
        raise RuntimeError(
            f"SOLIDWORKS did not take the {motion} motion (MotionType "
            f"{read_motion}, not {MOTOR_MOTIONS[motion]})."
        )
    return reply


def load_motion_addin(adapter: Any) -> bool:
    """Load the SOLIDWORKS Motion add-in for this session; True if SOLIDWORKS took it.

    ``LoadAddIn`` gives 0 when loaded, 2 when it already was.
    """
    import ntpath  # SolidWorks paths are Windows paths, on any host

    from .com_utils import flag

    app = getattr(adapter, "swApp", None)
    if app is None:
        return False
    flag(adapter, app, "LoadAddIn", "GetExecutablePath")
    exe = str(adapter._attempt(lambda: app.GetExecutablePath(), "") or "")
    folder = ntpath.dirname(exe) if exe.lower().endswith(".exe") else exe
    if not folder:
        return False
    dll = ntpath.join(folder, MOTION_ADDIN_DLL)
    return adapter._attempt(lambda: app.LoadAddIn(dll)) in (0, 2)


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
            direction = request["gravity"]
            kept = None
            if request["name"] in study_names(self):
                study = _flagged_study(self, mgr.GetMotionStudy(request["name"]))
                study.Activate()
                kept = kept_gravity(self, study, request["name"], direction)
            else:
                study = _flagged_study(self, mgr.CreateMotionStudy())
                study.Name = request["name"]
                study.Activate()
            study.StudyType = MOTION_ANALYSIS
            if self._attempt(
                lambda: int(study.StudyType)
            ) != MOTION_ANALYSIS and load_motion_addin(self):
                study.StudyType = MOTION_ANALYSIS
            if self._attempt(lambda: int(study.StudyType)) != MOTION_ANALYSIS:
                raise MotionUnavailableError(
                    "SOLIDWORKS did not make the study Motion Analysis: it needs "
                    "SOLIDWORKS Motion (Premium or Simulation), and the "
                    "SOLIDWORKS Motion add-in did not load; turn it on under "
                    "Tools > Add-ins."
                )
            study.SetDuration(request["duration_s"])
            reply: dict[str, Any] = {
                "name": str(self._attempt(lambda: study.Name) or request["name"]),
                "study_type": "motion_analysis",
                "duration_s": float(self._attempt(lambda: study.GetDuration(), 0.0)),
                "gravity": kept,
            }
            if direction is not None and kept is None:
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
        speed_rpm: float | None = None,
        study: str | None = None,
        profile: dict[str, Any] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_motion_motor``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = motor_request(component_name, face_point_mm, speed_rpm, profile)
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
                    f"{request['component']} is fixed, so a motor cannot move it: "
                    "mate it so it can move (e.g. concentric for a hinge) and "
                    "float it with set_component_state."
                )
            relative = request["relative_to"]
            other = component(self, relative) if relative else None
            selector = FaceEdgeSelector(self)
            face = selector.face_at_point(
                selector.component_faces(comp), request["point"]
            )
            rotary = request["motor_type"] == "rotary"
            if rotary and not is_cylinder(self, face.handle):
                raise ValueError(
                    f"The face of {request['component']} at {request['point']} mm is "
                    "not cylindrical: a rotary motor goes on a cylindrical face, its "
                    "axis the turning axis."
                )
            if not rotary and not any(abs(v) > 1e-9 for v in face.normal):
                raise ValueError(
                    f"The face of {request['component']} at {request['point']} mm is "
                    "not flat: a linear motor moves its part along a flat face's "
                    "outward normal."
                )
            data = _sw_type_info.flagged(
                target.CreateDefinition(MOTOR_KINDS[request["motor_type"]]),
                "ISimulationMotorFeatureData",
            )
            flag(self, data, "ConstantSpeedMotor", "DistanceMotor", "OscillatingMotor")
            data.Location = face.handle
            data.DirectionReference = face.handle
            if other is not None:
                data.RelativeComponent = other
            reply = _drive(self, data, request)
            name = new_feature(
                self, target, data, "motor", "RotaryMotor" if rotary else "LinearMotor"
            )
            return {
                "study": str(self._attempt(lambda: target.Name) or ""),
                "motor": name,
                "component": request["component"],
                "motor_type": request["motor_type"],
                "motion": request["motion"],
                "relative_to": relative,
                **reply,
            }

        return run_clean(self, "add_motion_motor", _add)

    async def add_motion_spring(
        self,
        component_a: str,
        face_point_a_mm: list[float],
        component_b: str,
        face_point_b_mm: list[float],
        stiffness_n_mm: float,
        free_length_mm: float,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_motion_spring``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = spring_request(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                stiffness_n_mm,
                free_length_mm,
            )
        except ValueError as exc:
            return _invalid(str(exc))
        failure = self._motion_check("add_motion_spring")
        if failure:
            return failure

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .face_selection import FaceEdgeSelector
            from .io import _sw_type_info

            target = get_study(self, study)
            target.Activate()
            selector = FaceEdgeSelector(self)
            handles = []
            for name, point in request["ends"]:
                comp = component(self, name)
                handles.append(
                    selector.face_at_point(selector.component_faces(comp), point).handle
                )
            data = _sw_type_info.flagged(
                target.CreateDefinition(LINEAR_SPRING),
                "ISimulationLinearSpringFeatureData",
            )
            flag(self, data, "SetEndPoints")
            data.SetEndPoints(handles[0], handles[1])
            data.SpringConstant = request["stiffness_n_mm"] * 1000.0
            data.FreeLength = request["free_length_mm"] / 1000.0
            stiffness = self._attempt(lambda: float(data.SpringConstant) / 1000.0)
            length = self._attempt(lambda: float(data.FreeLength) * 1000.0)
            if (
                stiffness is None
                or length is None
                or abs(stiffness - request["stiffness_n_mm"])
                > 1e-9 * request["stiffness_n_mm"]
                or abs(length - request["free_length_mm"]) > 1e-6
            ):
                raise RuntimeError(
                    f"SOLIDWORKS set the spring to {stiffness} N/mm, {length} mm, "
                    f"not {request['stiffness_n_mm']} N/mm, "
                    f"{request['free_length_mm']} mm."
                )
            name = new_feature(self, target, data, "spring", "LinearSpring")
            return {
                "study": str(self._attempt(lambda: target.Name) or ""),
                "spring": name,
                "components": [name for name, _point in request["ends"]],
                "stiffness_n_mm": round(stiffness, 9),
                "free_length_mm": round(length, 6),
            }

        return run_clean(self, "add_motion_spring", _add)

    async def add_motion_force(
        self,
        component_name: str,
        face_point_mm: list[float],
        force_n: float,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_motion_force``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = force_request(component_name, face_point_mm, force_n)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = self._motion_check("add_motion_force")
        if failure:
            return failure

        def _add() -> dict[str, Any]:
            from .face_selection import FaceEdgeSelector
            from .io import _sw_type_info

            target = get_study(self, study)
            target.Activate()
            comp = component(self, request["component"])
            selector = FaceEdgeSelector(self)
            face = selector.face_at_point(
                selector.component_faces(comp), request["point"]
            )
            if not any(abs(v) > 1e-9 for v in face.normal):
                raise ValueError(
                    f"The face of {request['component']} at {request['point']} mm "
                    "is not flat: a force acts along a flat face's normal."
                )
            data = _sw_type_info.flagged(
                target.CreateDefinition(LINEAR_FORCE), "ISimulationForceFeatureData"
            )
            data.ActionLocation = face.handle
            data.ActionDirection = face.handle
            data.ActionType = 0
            data.ForceFunctionType = 0
            data.FunctionConstantValue = abs(request["force_n"])
            if request["force_n"] < 0:
                data.ReverseDirection = True
            read = self._attempt(lambda: float(data.FunctionConstantValue))
            if read is None or abs(read - abs(request["force_n"])) > 1e-9 * abs(
                request["force_n"]
            ):
                raise RuntimeError(
                    f"SOLIDWORKS set the force to {read} N, not {abs(request['force_n'])}."
                )
            name = new_feature(self, target, data, "force", "Force")
            sign = -1.0 if request["force_n"] < 0 else 1.0
            return {
                "study": str(self._attempt(lambda: target.Name) or ""),
                "force": name,
                "component": request["component"],
                "force_n": request["force_n"],
                "direction": [round(sign * v, 6) + 0.0 for v in face.normal],
            }

        return run_clean(self, "add_motion_force", _add)

    async def add_motion_torque(
        self,
        component_name: str,
        face_point_mm: list[float],
        torque_n_m: float,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_motion_torque``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = torque_request(component_name, face_point_mm, torque_n_m)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = self._motion_check("add_motion_torque")
        if failure:
            return failure

        def _add() -> dict[str, Any]:
            from .face_selection import FaceEdgeSelector
            from .io import _sw_type_info

            target = get_study(self, study)
            target.Activate()
            comp = component(self, request["component"])
            selector = FaceEdgeSelector(self)
            face = selector.face_at_point(
                selector.component_faces(comp), request["point"]
            )
            if not is_cylinder(self, face.handle):
                raise ValueError(
                    f"The face of {request['component']} at {request['point']} mm is "
                    "not cylindrical: a torque turns about a cylindrical face's axis."
                )
            data = _sw_type_info.flagged(
                target.CreateDefinition(TORQUE), "ISimulationForceFeatureData"
            )
            data.ActionLocation = face.handle
            data.ActionDirection = face.handle
            data.ActionType = 0
            data.ForceFunctionType = 0
            value = abs(request["torque_n_m"])
            data.FunctionConstantValue = value
            if request["torque_n_m"] < 0:
                data.ReverseDirection = True
            read = self._attempt(lambda: float(data.FunctionConstantValue))
            if read is None or abs(read - value) > 1e-9 * value:
                raise RuntimeError(
                    f"SOLIDWORKS set the torque to {read} N.m, not {value}."
                )
            name = new_feature(self, target, data, "torque", "Torque")
            return {
                "study": str(self._attempt(lambda: target.Name) or ""),
                "torque": name,
                "component": request["component"],
                "torque_n_m": request["torque_n_m"],
            }

        return run_clean(self, "add_motion_torque", _add)

    async def add_motion_damper(
        self,
        component_a: str,
        face_point_a_mm: list[float],
        component_b: str,
        face_point_b_mm: list[float],
        damping_n_s_mm: float,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_motion_damper``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            request = damper_request(
                component_a,
                face_point_a_mm,
                component_b,
                face_point_b_mm,
                damping_n_s_mm,
            )
        except ValueError as exc:
            return _invalid(str(exc))
        failure = self._motion_check("add_motion_damper")
        if failure:
            return failure

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .face_selection import FaceEdgeSelector
            from .io import _sw_type_info

            target = get_study(self, study)
            target.Activate()
            selector = FaceEdgeSelector(self)
            handles = [
                selector.face_at_point(
                    selector.component_faces(component(self, end)), point
                ).handle
                for end, point in request["ends"]
            ]
            data = _sw_type_info.flagged(
                target.CreateDefinition(LINEAR_DAMPER), "ISimulationDamperFeatureData"
            )
            flag(self, data, "SetEndPoints")
            data.SetEndPoints(handles[0], handles[1])
            data.DampingConstant = request["damping_n_s_mm"] * 1000.0
            read = self._attempt(lambda: float(data.DampingConstant) / 1000.0)
            want = request["damping_n_s_mm"]
            if read is None or abs(read - want) > 1e-9 * want:
                raise RuntimeError(
                    f"SOLIDWORKS set the damper to {read} N.s/mm, not {want}."
                )
            name = new_feature(self, target, data, "damper", "LinearDamper")
            return {
                "study": str(self._attempt(lambda: target.Name) or ""),
                "damper": name,
                "components": [end for end, _point in request["ends"]],
                "damping_n_s_mm": round(read, 12),
            }

        return run_clean(self, "add_motion_damper", _add)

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
            transforms = _read_transforms(self, target, comps, times, duration)
            results = {}
            for n in names:
                rows = track(transforms[n], times)
                results[n] = {**summary(rows), "frames": sample(rows, max_samples)}
            return {
                "study": str(target.Name),
                "duration_s": duration,
                "components": results,
                **UNCHECKED,
            }

        return run_clean(self, "get_motion_results", _read)

    async def trace_motion_point(
        self,
        component_name: str,
        point_mm: list[float] | None = None,
        study: str | None = None,
        samples: int | None = None,
        reference_mm: list[float] | None = None,
    ) -> Any:
        """See SolidWorksAdapter.trace_motion_point."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            name, point, reference = trace_request(
                component_name, point_mm, samples, reference_mm
            )
        except ValueError as exc:
            return _invalid(str(exc))
        failure = self._motion_check("trace_motion_point")
        if failure:
            return failure

        def _read() -> dict[str, Any]:
            target = get_study(self, study)
            target.Activate()
            duration = float(target.GetDuration())
            if (
                target.StudyType != MOTION_ANALYSIS
                or duration <= 0
                or target.GetResults(MOTION_ANALYSIS) is None
            ):
                raise ValueError(
                    f"Motion study {target.Name!r} has no results; call run_motion_study first."
                )
            comps = {name: component(self, name)}
            times = trace_times(duration, samples)
            original = float(target.GetTime())
            try:
                transforms = _read_transforms(self, target, comps, times, duration)
            finally:
                # Measured live: SetTime returns False when the timeline is
                # already at that time (the last sample is the end), so the
                # time read back decides.
                if not target.SetTime(original) and not math.isclose(
                    float(target.GetTime()), original, abs_tol=1e-6
                ):
                    raise RuntimeError(
                        f"SOLIDWORKS could not restore motion time to {original} s."
                    )
            return point_trace(
                str(target.Name), name, point, reference, times, transforms[name]
            )

        return run_clean(self, "trace_motion_point", _read)
