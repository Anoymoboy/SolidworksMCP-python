"""Beam and truss treatment of bodies in a SOLIDWORKS Simulation static study.

A new static study already treats every weldment member as a beam and every
other body as a solid. ``set_study_beams`` changes that per body (beam, truss
or solid), sets the beams' section values, and recalculates the study's
joints, which is what connects a beam end to a solid body it touches (a base
plate, a load block). Without the joint step nothing is connected and the
solver stops on a modal "Excessive displacements" box (COM pitfall #54).

Bodies are named by their part body name (``pipe 1.5 sch 40(1)[2]``), by the
study's name for them (``SolidBody 1(pipe 1.5 sch 40(1)[2])``) or by a point
on them (mm). ``BeamManager.GetBeamBodyByName(<study name>)`` returns the beam
of a body that is a beam and None otherwise, which is how a body's treatment
is read without changing it. No simulation element is ever selected (that
hangs SOLIDWORKS on weldment members).
"""

from __future__ import annotations

import math
import re
from typing import Any

#: ``CWBeamBody.BeamType`` for each element; ``solid`` is not a beam.
ELEMENTS: dict[str, int | None] = {"beam": 0, "truss": 1, "solid": None}
_ELEMENT_NAMES = {0: "beam", 1: "truss"}
_MM4_PER_M4 = 1e12
_WELD_MEMBER = "WeldMemberFeat"
_STUDY_BODY = re.compile(r"^SolidBody \d+\((?P<name>.*)\)$")


def normalize_element(value: Any) -> str:
    """``beam``, ``truss`` or ``solid`` (case-insensitive).

    Raises:
        ValueError: For anything else.
    """
    text = str(value or "").strip().lower()
    if text not in ELEMENTS:
        raise ValueError(f"element must be 'beam', 'truss' or 'solid', not {value!r}.")
    return text


def validate_bodies(bodies: Any) -> str | list[str | list[float]]:
    """``"all"`` or a non-empty list of body names and [x, y, z] mm points.

    Raises:
        ValueError: Naming the first bad item.
    """
    if bodies is None or (isinstance(bodies, str) and bodies.strip().lower() == "all"):
        return "all"
    if isinstance(bodies, str) or not isinstance(bodies, list) or not bodies:
        raise ValueError(
            "bodies must be 'all' or a list of body names and [x, y, z] mm points."
        )
    items: list[str | list[float]] = []
    for item in bodies:
        if isinstance(item, str) and item.strip():
            items.append(item.strip())
            continue
        try:
            point = [float(v) for v in item]
        except (TypeError, ValueError):
            point = []
        if len(point) != 3 or not all(math.isfinite(v) for v in point):
            raise ValueError(
                f"Body {item!r} must be a body name or a point [x, y, z] in mm."
            )
        items.append(point)
    return items


def validate_section(
    element: str,
    torsional_constant_mm4: Any = None,
    shear_factor_y: Any = None,
    shear_factor_z: Any = None,
) -> dict[str, float]:
    """The section values given, checked: each positive, none for ``solid``.

    Returns:
        dict[str, float]: Only the values that were given.

    Raises:
        ValueError: For a value that is not a positive number, or any value
            with ``element`` ``solid``.
    """
    given = {
        "torsional_constant_mm4": torsional_constant_mm4,
        "shear_factor_y": shear_factor_y,
        "shear_factor_z": shear_factor_z,
    }
    out: dict[str, float] = {}
    for key, value in given.items():
        if value is None:
            continue
        if element == "solid":
            raise ValueError(
                f"{key} applies to beams and trusses, not to element 'solid'."
            )
        try:
            number = float(value)
        except (TypeError, ValueError):
            number = float("nan")
        if not math.isfinite(number) or number <= 0:
            raise ValueError(f"{key} must be a positive number, not {value!r}.")
        out[key] = number
    return out


def mm4_to_m4(value: float) -> float:
    return value / _MM4_PER_M4


def m4_to_mm4(value: Any) -> float | None:
    try:
        return round(float(value) * _MM4_PER_M4, 3)
    except (TypeError, ValueError):
        return None


def part_body_name(study_body_name: str) -> str:
    """The part body inside a study body name (``SolidBody 1(X)`` -> ``X``)."""
    match = _STUDY_BODY.match(study_body_name)
    return match.group("name") if match else study_body_name


def find_body(name: str, study_names: list[str]) -> int | None:
    """Index of the study body named ``name`` (study or part name), or None."""
    wanted = name.strip().lower()
    for index, study_name in enumerate(study_names):
        if wanted in (study_name.lower(), part_body_name(study_name).lower()):
            return index
    return None


def element_name(beam_type: Any) -> str:
    """``beam`` / ``truss`` for a ``CWBeamBody.BeamType`` (beam when unreadable)."""
    try:
        return _ELEMENT_NAMES.get(int(beam_type), "beam")
    except (TypeError, ValueError):
        return "beam"


def treatment_of(elements: list[str]) -> str:
    """The study's ``body_treatment`` from its bodies' elements."""
    beams = sum(1 for e in elements if e != "solid")
    if beams == 0:
        return "solid"
    return "beam" if beams == len(elements) else "mixed"


def beams_payload(
    study: str, rows: list[dict[str, Any]], changed: list[str], joints: Any
) -> dict[str, Any]:
    """``set_study_beams`` reply: every body, what changed and the joint step."""
    elements = [row["element"] for row in rows]
    return {
        "study": study,
        "bodies": rows,
        "changed": changed,
        "beam_count": sum(1 for e in elements if e != "solid"),
        "body_treatment": treatment_of(elements),
        "joints_recalculated": joints == 0,
    }


def body_row(
    study_name: str,
    element: str,
    torsional_constant_m4: Any = None,
    shear_y: Any = None,
    shear_z: Any = None,
) -> dict[str, Any]:
    """One body of the reply; section values for beams and trusses only."""
    row: dict[str, Any] = {
        "name": part_body_name(study_name),
        "study_body": study_name,
        "element": element,
    }
    if element != "solid":
        row["torsional_constant_mm4"] = m4_to_mm4(torsional_constant_m4)
        row["shear_factor_y"] = _number(shear_y)
        row["shear_factor_z"] = _number(shear_z)
    return row


def _number(value: Any) -> float | None:
    try:
        return round(float(value), 6)
    except (TypeError, ValueError):
        return None


def no_body_message(item: Any) -> str:
    if isinstance(item, str):
        return (
            f"Body {item!r} is not a body of the study (use a body name from "
            "set_study_beams' reply or a point on the body, mm)."
        )
    return f"Point {item!r} is on no body of the study (give a point on a body's face, mm)."


# ---- COM side ---------------------------------------------------------------------

_STATIC = 0  # swsAnalysisStudyType_e.swsAnalysisStudyTypeStatic


class SolidWorksSimulationBeamMixin:
    """``set_study_beams`` on the active part (see the module docstring)."""

    currentModel: Any

    async def set_study_beams(
        self,
        bodies: Any = "all",
        element: str = "beam",
        torsional_constant_mm4: float | None = None,
        shear_factor_y: float | None = None,
        shear_factor_z: float | None = None,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.set_study_beams``."""
        from .simulation import (
            SimulationSession,
            _invalid,
            _out_int,
            _part_problem,
            study_type_name,
        )

        try:
            items = validate_bodies(bodies)
            kind = normalize_element(element)
            section = validate_section(
                kind, torsional_constant_mm4, shear_factor_y, shear_factor_z
            )
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _part_problem(self, "set_study_beams")
        if failure:
            return failure

        def _set(sess: SimulationSession) -> dict[str, Any]:
            target = sess.study(study)
            kind_name = study_type_name(sess._try(lambda: target.AnalysisType, _STATIC))
            if kind_name != "static":
                raise ValueError(
                    f"set_study_beams needs a static study; {target.Name!r} is "
                    f"{kind_name}."
                )
            solids, _owners = _study_solids(sess, target)  # keep _owners alive
            if not solids:
                raise ValueError("The study has no bodies to treat as beams.")
            names = [str(sess._try(lambda s=s: s.SolidBodyName, "")) for s in solids]
            manager = sess.flag(
                target.BeamManager, "GetBeamBodyByName", "GetJointGroup"
            )

            def beam_of(index: int) -> Any:
                beam = sess._try(
                    lambda: manager.GetBeamBodyByName(names[index], _out_int())
                )
                if beam is None:
                    return None
                return sess.flag(
                    beam, "BeamBeginEdit", "BeamEndEdit", "ConvertToSolidBody"
                )

            chosen = _chosen(sess, items, names, beam_of, self.currentModel)
            changed = []
            for index in chosen:
                beam = beam_of(index)
                if kind == "solid":
                    if beam is not None:
                        beam.ConvertToSolidBody()
                        changed.append(part_body_name(names[index]))
                    continue
                converted = beam is None
                if converted:
                    code = solids[index].ConvertToBeamBody()
                    beam = beam_of(index)
                    if beam is None:
                        raise RuntimeError(
                            f"SOLIDWORKS did not make {part_body_name(names[index])!r} "
                            f"a beam (error {code})."
                        )
                was = element_name(sess._try(lambda b=beam: b.BeamType))
                beam.BeamBeginEdit()
                beam.BeamType = ELEMENTS[kind]
                if "torsional_constant_mm4" in section:
                    beam.BeamTorsionalConstant = mm4_to_m4(
                        section["torsional_constant_mm4"]
                    )
                if "shear_factor_y" in section:
                    beam.BeamShearY = section["shear_factor_y"]
                if "shear_factor_z" in section:
                    beam.BeamShearZ = section["shear_factor_z"]
                code = beam.BeamEndEdit()
                if code not in (0, None):
                    raise RuntimeError(
                        f"SOLIDWORKS did not edit beam {part_body_name(names[index])!r} "
                        f"(error {code})."
                    )
                if converted or was != kind or section:
                    changed.append(part_body_name(names[index]))
            joints = _recalculate_joints(sess, manager)
            rows = []
            for index, name in enumerate(names):
                beam = beam_of(index)
                if beam is None:
                    rows.append(body_row(name, "solid"))
                    continue
                rows.append(
                    body_row(
                        name,
                        element_name(sess._try(lambda b=beam: b.BeamType)),
                        sess._try(lambda b=beam: b.BeamTorsionalConstant),
                        sess._try(lambda b=beam: b.BeamShearY),
                        sess._try(lambda b=beam: b.BeamShearZ),
                    )
                )
            return beams_payload(str(target.Name), rows, changed, joints)

        return self._sim("set_study_beams", _set)  # type: ignore[attr-defined]


def _study_solids(sess: Any, study: Any) -> tuple[list[Any], list[Any]]:
    """``(bodies, owners)``: every ``ICWSolidBody`` of the study, flagged.

    Keep ``owners`` (the solid manager and its components) referenced while
    the bodies are used. Live (SOLIDWORKS 2025, 2026-12-02): once the
    ``ICWSolidComponent`` a body came from is released, that body's
    ``ConvertToBeamBody`` throws RPC_E_SERVERFAULT. This is why
    ``SimulationSession.solid_bodies``, which drops its components, is not
    used here.
    """
    from .simulation import _out_int

    manager = sess.flag(study.SolidManager, "GetComponentAt")
    owners: list[Any] = [manager]
    bodies = []
    for i in range(int(manager.ComponentCount or 0)):
        comp = sess.flag(manager.GetComponentAt(i, _out_int()), "GetSolidBodyAt")
        owners.append(comp)
        for j in range(int(comp.SolidBodyCount or 0)):
            body = comp.GetSolidBodyAt(j, _out_int())
            if body is not None:
                bodies.append(sess.flag(body, "ConvertToBeamBody"))
    return bodies, owners


def _chosen(
    sess: Any, items: Any, names: list[str], beam_of: Any, model: Any
) -> list[int]:
    """Indices of the bodies ``items`` names, all resolved before any change.

    ``"all"``: the structural members (part bodies built by a weldment
    member feature) and any body already a beam.

    Raises:
        LookupError: Naming the first item that is not a body of the study.
    """
    if items == "all":
        members = _member_names(sess, model)
        return [
            i
            for i, name in enumerate(names)
            if part_body_name(name) in members or beam_of(i) is not None
        ]
    chosen: list[int] = []
    for item in items:
        if isinstance(item, str):
            index = find_body(item, names)
        else:
            index = _body_at(sess, item, names)
        if index is None:
            raise LookupError(no_body_message(item))
        if index not in chosen:
            chosen.append(index)
    return chosen


def _member_names(sess: Any, model: Any) -> set[str]:
    """Names of the part's solid bodies built by a weldment member feature."""
    part = sess.flag(model, "GetBodies2")
    names = set()
    for body in sess._try(lambda: part.GetBodies2(0, False), None) or ():
        sess.flag(body, "GetFeatures")
        for feature in sess._try(lambda b=body: b.GetFeatures(), None) or ():
            sess.flag(feature, "GetTypeName2")
            if sess._try(lambda f=feature: f.GetTypeName2()) == _WELD_MEMBER:
                names.add(str(sess._try(lambda b=body: b.Name, "")))
                break
    return names


def _body_at(sess: Any, point: list[float], names: list[str]) -> int | None:
    """Index of the study body whose face the mm point lies on, or None."""
    try:
        faces, _summaries = sess.resolve_faces([point])
    except LookupError:
        return None
    face = sess.flag(faces[0], "GetBody")
    body = sess._try(lambda: face.GetBody())
    name = sess._try(lambda: body.Name) if body is not None else None
    return find_body(str(name), names) if name else None


def _recalculate_joints(sess: Any, manager: Any) -> Any:
    """Recalculate the study's joints so beam ends connect to touching solids.

    Returns:
        Any: ``JointsEndEdit``'s code (0 when done), or None with no beams.
    """
    if not int(sess._try(lambda: manager.BeamCount, 0) or 0):
        return None
    from .simulation import _out_int

    group = sess.flag(
        manager.GetJointGroup(_out_int()),
        "JointsBeginEdit",
        "JointsEndEdit",
        "CalculateJoints",
    )
    group.JointsBeginEdit()
    group.IncludeAllSelectedBeam = True
    group.IncludeTreatAsJointForClearanceLessThan = True
    group.CalculateJoints()
    return group.JointsEndEdit()
