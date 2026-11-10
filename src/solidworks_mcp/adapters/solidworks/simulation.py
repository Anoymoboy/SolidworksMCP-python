"""SOLIDWORKS Simulation linear static studies (add-static-simulation).

Simulation is a separate COM library (``Simulation\\cosworks.tlb``) reached
through ``ISldWorks.GetAddInObject("SldWorks.Simulation").CosmosWorks``.
What the calls below take and return was measured live on SOLIDWORKS 2025
(``spikes/simulation/``; ``com-api-pitfalls.md`` #37):

* ByRef out-parameters are ``VARIANT(VT_BYREF | ...)``; entity arrays are
  ``VARIANT(VT_ARRAY | VT_VARIANT, [...])``; a null reference is
  ``VARIANT(VT_DISPATCH, None)`` (phase 0, ``spikes/simulation/FINDINGS.md``).
* A positive normal force or pressure pushes into the face; a negative value
  pulls - the reverse-direction flags do nothing. Pressure is set in Pa
  (``ICWPressure.Unit`` does not stick).
* ``ICWStudyManager.ActiveStudy`` is an index (-1 with no study).
* The study's material name cannot be read back from Simulation, so the
  part's material is the one reported (``set_study_material`` sets both).

The module has two halves: pure helpers (validation, units, payloads; no
COM, unit-tested directly) and the COM side (:class:`SimulationSession` and
the adapter mixin).
"""

from __future__ import annotations

import math
from typing import Any

#: Study types this change supports (more join later).
STUDY_TYPES = ("static",)
#: Fixture types, with their ``swsRestraintType_e`` values. ``fixed`` locks
#: every degree of freedom (on shells, rotations too); ``immovable`` locks
#: translations only, so shell edges stay free to rotate (a pinned edge).
FIXTURE_TYPES = {"fixed": 0, "immovable": 1}
#: Load types this change supports.
LOAD_TYPES = ("force", "pressure")
#: Mesh qualities, with their ``ICWMesh.Quality`` values.
MESH_QUALITIES = {"high": 1, "draft": 0}
#: ``swsFOS_NonCompositeCriterion_e.swsFOSNonCompositeCriterion_Automatic``.
FOS_CRITERION_AUTOMATIC = 4
#: SolidWorks' default mesh tolerance as a fraction of the element size.
MESH_TOLERANCE_RATIO = 0.05

#: ``swsRunAnalysisError_e`` names (``cosworks.tlb``), without the prefix.
RUN_ERRORS = {
    1: "UseHighQualityMesh",
    2: "DefineRigidVirtualWallContact",
    3: "DefineInitialTemperature",
    4: "MultipleLoadsUseSameTimeCurve",
    5: "SetUpDropTestStudy",
    6: "NeedOneOrMoreStaticStudies",
    7: "NoFatigueEvent",
    8: "TimeDependentOrAmplitideOnlyLoads",
    9: "NoSNCurve",
    11: "MeshNotIdentical",
    12: "NoValidShell",
    13: "EXMaterialPropertyNotDefined",
    14: "EXValue",
    15: "PoissonsRatio",
    16: "ThermalConductivityNotDefined",
    17: "RemoveOrChangeCreep",
    18: "MaterialNotDefinedForShells",
    19: "MaterialNotDefined",
    20: "MaterialNotDefinedForComponents",
    21: "NoSolidBody",
    22: "AuthorizationFailed",
    23: "MeshNotFound",
    24: "AnalysisFailed",
    25: "StudyNotExist",
    26: "PadaptiveNotSupportLargeDisplacement",
    27: "PadaptiveNotSupportCyclicSymmetry",
    28: "PadaptiveNotSupportNoPenetration",
    29: "PadaptiveNotSupportRemoteLoadMassGapContactConnector",
    30: "InvalidLBC",
}
#: ``swsStudyMeshError_e`` names (``cosworks.tlb``), without the prefix.
MESH_ERRORS = {
    1: "NoValidShells",
    2: "NoSolidBody",
    3: "ElementSizeTooSmall",
    4: "ElementSizeTooBig",
    5: "SpecifyPositiveValue",
    6: "SpecifyElementSizeScaleFactor",
    7: "SpecifyToleranceScaleFactor",
}
#: Run errors that mean the licence or add-in refused the solve.
UNAVAILABLE_RUN_ERRORS = frozenset({22})
#: Run errors that mean a body has no material.
MATERIAL_RUN_ERRORS = frozenset({13, 19, 20})

#: The message every "Simulation is not available" failure starts with; the
#: error classifier maps it to ``simulation_unavailable``.
UNAVAILABLE_PREFIX = "SOLIDWORKS Simulation is not available"


class SimulationUnavailableError(RuntimeError):
    """The Simulation add-in is missing, could not be loaded, or is unlicensed."""

    def __init__(self, detail: str) -> None:
        super().__init__(f"{UNAVAILABLE_PREFIX}: {detail}")


# ---- validation ---------------------------------------------------------------


def _choice(value: Any, allowed: tuple[str, ...] | dict[str, Any], label: str) -> str:
    text = str(value).strip().lower() if value is not None else ""
    if text not in allowed:
        raise ValueError(
            f"{label} must be one of {', '.join(allowed)} (got {value!r})."
        )
    return text


def normalize_study_type(value: Any) -> str:
    """Lower-case ``study_type``; raises ``ValueError`` when unsupported."""
    return _choice(value if value is not None else "static", STUDY_TYPES, "study_type")


def normalize_fixture_type(value: Any) -> str:
    """Lower-case ``fixture_type``; raises ``ValueError`` when unsupported."""
    return _choice(
        value if value is not None else "fixed", FIXTURE_TYPES, "fixture_type"
    )


def normalize_quality(value: Any) -> str:
    """Lower-case mesh ``quality``; raises ``ValueError`` when unknown."""
    return _choice(value if value is not None else "high", MESH_QUALITIES, "quality")


def validate_study_name(name: Any) -> str:
    """Stripped study name; raises ``ValueError`` when blank."""
    text = str(name or "").strip()
    if not text:
        raise ValueError("A study name is required.")
    return text


def validate_faces(faces: Any) -> list[str | list[float]]:
    """Check a ``faces`` list: each item a ``face_id`` or an ``[x, y, z]`` mm point.

    Returns:
        list: The items, points as lists of floats.

    Raises:
        ValueError: When the list is empty or an item is neither form.
    """
    if not isinstance(faces, (list, tuple)) or not faces:
        raise ValueError(
            "faces must be a non-empty list of face_ids (from list_faces) or "
            "[x, y, z] points in mm."
        )
    items: list[str | list[float]] = []
    for item in faces:
        if isinstance(item, str) and item.strip():
            items.append(item.strip())
            continue
        if (
            isinstance(item, (list, tuple))
            and len(item) == 3
            and all(
                isinstance(c, (int, float)) and not isinstance(c, bool) for c in item
            )
        ):
            items.append([float(c) for c in item])
            continue
        raise ValueError(
            f"Face {item!r} is neither a face_id from list_faces nor an "
            "[x, y, z] point in mm."
        )
    return items


def normalize_load(
    load_type: Any, value: Any, direction: Any
) -> tuple[str, float, str]:
    """Check an ``add_load`` request; return ``(load_type, value, direction)``.

    A force's direction is ``normal`` or a reference plane's name; a
    pressure's is ``normal``. ``value`` must be a positive number.

    Raises:
        ValueError: With a sentence saying what is wrong.
    """
    kind = _choice(load_type, LOAD_TYPES, "load_type")
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(
            f"value must be a positive number (got {value!r}); use reverse to "
            "flip the direction."
        )
    where = str(direction).strip() if direction is not None else "normal"
    if not where or where.lower() == "normal":
        where = "normal"
    elif kind == "pressure":
        raise ValueError(
            f"A pressure acts normal to its faces; direction must be 'normal' "
            f"(got {direction!r})."
        )
    return kind, float(value), where


def validate_element_size(value: Any) -> float | None:
    """``element_size_mm`` as a float, or None for the default size."""
    if value is None:
        return None
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError(f"element_size_mm must be a positive number (got {value!r}).")
    return float(value)


# ---- units and payloads ---------------------------------------------------------


def mpa_to_pa(value: float) -> float:
    """MPa (N/mm2) to Pa."""
    return value * 1e6


def pa_to_mpa(value: float | None) -> float | None:
    """Pa to MPa (N/mm2), keeping None."""
    return None if value is None else value / 1e6


def signed(value: float, reverse: bool) -> float:
    """The value to send: negated to reverse a load (live: flags do nothing)."""
    return -value if reverse else value


def min_max(raw: Any, digits: int = 7) -> dict[str, Any] | None:
    """``{"min": {value, node}, "max": {value, node}}`` from a 4-value result.

    Simulation's ``GetMinMax*`` calls return ``(min node, min, max node,
    max)``. Anything else gives None (the value is unreadable, not zero).
    """
    try:
        values = [float(v) for v in raw]
    except (TypeError, ValueError):
        return None
    if len(values) < 4:
        return None
    return {
        "min": {"value": round(values[1], digits), "node": int(values[0])},
        "max": {"value": round(values[3], digits), "node": int(values[2])},
    }


def results_payload(
    displacement: dict[str, Any], von_mises: Any, fos: Any
) -> dict[str, Any]:
    """The ``get_study_results`` payload from the raw Simulation returns.

    Args:
        displacement: ``{"ux"|"uy"|"uz"|"ures": raw 4-value result}`` (mm).
        von_mises: Raw 4-value von Mises result (MPa).
        fos: Raw ``[min, max]`` factor of safety, or None.
    """
    ures = min_max(displacement.get("ures"))
    fos_values: list[float] = []
    try:
        fos_values = [float(v) for v in fos or []]
    except (TypeError, ValueError):
        fos_values = []
    return {
        "displacement_mm": {
            "max_resultant": None if ures is None else ures["max"],
            "ux": min_max(displacement.get("ux")),
            "uy": min_max(displacement.get("uy")),
            "uz": min_max(displacement.get("uz")),
        },
        "von_mises_mpa": min_max(von_mises, digits=4),
        "factor_of_safety": {
            "min": round(fos_values[0], 4) if fos_values else None,
            "criterion": "automatic",
        },
    }


def missing_for_run(
    material: str | None, fixture_count: int, load_count: int
) -> list[str]:
    """What a study still needs before ``run_study`` (empty when ready)."""
    missing = []
    if not material:
        missing.append("a material (set_study_material)")
    if fixture_count < 1:
        missing.append("a fixture (add_fixture)")
    if load_count < 1:
        missing.append("a load (add_load)")
    return missing


def error_name(table: dict[int, str], code: Any) -> str:
    """``"<name> (<code>)"`` for a Simulation error code."""
    try:
        number = int(code)
    except (TypeError, ValueError):
        return str(code)
    return f"{table.get(number, 'unknown error')} ({number})"


#: ``swsAnalysisStudyType_e`` values this server names (others: ``other``).
ANALYSIS_TYPES = {0: "static", 1: "frequency", 2: "buckling", 3: "thermal"}


def study_type_name(analysis_type: Any) -> str:
    """``static``/``frequency``/... for an ``ICWStudy.AnalysisType``."""
    try:
        return ANALYSIS_TYPES.get(int(analysis_type), "other")
    except (TypeError, ValueError):
        return "other"


def study_summary(
    name: str,
    *,
    analysis_type: Any = 0,
    active: bool,
    material: str | None,
    fixture_count: int,
    load_count: int,
    mesh_state: Any,
    node_count: Any,
    element_count: Any,
    has_results: bool,
) -> dict[str, Any]:
    """One ``list_studies`` entry (mesh counts only when meshed)."""
    meshed = mesh_state == 1
    return {
        "name": name,
        "study_type": study_type_name(analysis_type),
        "active": active,
        "material": material or None,
        "fixture_count": fixture_count,
        "load_count": load_count,
        "meshed": meshed,
        "node_count": int(node_count) if meshed and node_count is not None else None,
        "element_count": (
            int(element_count) if meshed and element_count is not None else None
        ),
        "has_results": has_results,
    }


# ---- COM side ---------------------------------------------------------------------

_ADDIN_PROGID = "SldWorks.Simulation"
_ADDIN_DLL = ("Simulation", "cosworks.dll")
_PART = 1  # swDocumentTypes_e.swDocPART
_FORCE_NORMAL, _FORCE_DIRECTIONAL = 1, 0  # swsForceType_e
_PRESSURE_NORMAL = 0  # swsPressureType_e
_REF_PLANE = 2  # AddForce3 RefDirType: face or plane
_UCODE_NORMAL_TO_PLANE = 4  # AddForce3 Ucode: the 3rd component (normal to plane)
_MESH_MM = 0  # swsLinearUnit_e.swsLinearUnitMillimeters
_MESH_CURRENT = 1  # swsMeshState_e.swsMeshStateExistsAndCurrent
_VON_MISES, _N_PER_MM2 = 9, 3  # swsStressComponent_e, swsStrengthUnit_e
_DISPLACEMENTS = (("ux", 0), ("uy", 1), ("uz", 2), ("ures", 3))
_FOS_SHELL_TOP = 1  # swsFOS_ShellFaceOption_e (ignored for solids)


def _variant(kind: str, value: Any) -> Any:
    """A pywin32 VARIANT of the given shape (replaced in unit tests)."""
    import pythoncom
    from win32com.client import VARIANT

    vt = {
        "out_int": pythoncom.VT_BYREF | pythoncom.VT_I4,
        "out_double": pythoncom.VT_BYREF | pythoncom.VT_R8,
        "entities": pythoncom.VT_ARRAY | pythoncom.VT_VARIANT,
        "doubles": pythoncom.VT_ARRAY | pythoncom.VT_R8,
        "dispatch": pythoncom.VT_DISPATCH,
    }[kind]
    return VARIANT(vt, value)


def _out_int() -> Any:
    return _variant("out_int", -1)


def _out_double() -> Any:
    return _variant("out_double", 0.0)


def _code(out: Any) -> Any:
    return getattr(out, "value", out)


class SimulationSession:
    """Simulation objects for the active part, inside one COM operation.

    Args:
        adapter: A connected ``PyWin32Adapter`` (``swApp``, ``currentModel``,
            ``_attempt``).
    """

    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter
        self._doc: Any = None

    def _try(self, fn: Any, default: Any = None) -> Any:
        return self._adapter._attempt(fn, default=default)

    def flag(self, obj: Any, *names: str) -> Any:
        """Flag ``names`` as methods on ``obj`` and return it."""
        from .com_utils import flag

        flag(self._adapter, obj, *names)
        return obj

    def addin(self, load: bool) -> Any:
        """The Simulation add-in object; loaded when ``load`` (else None).

        Raises:
            SimulationUnavailableError: When ``load`` and it cannot be had.
        """
        import os

        app = self.flag(
            self._adapter.swApp, "GetAddInObject", "LoadAddIn", "GetExecutablePath"
        )
        addin = self._try(lambda: app.GetAddInObject(_ADDIN_PROGID))
        if addin is not None or not load:
            return addin
        exe = str(self._try(lambda: app.GetExecutablePath(), "") or "")
        folder = os.path.dirname(exe) if exe.lower().endswith(".exe") else exe
        dll = os.path.join(folder, *_ADDIN_DLL)
        self._try(lambda: app.LoadAddIn(dll))
        addin = self._try(lambda: app.GetAddInObject(_ADDIN_PROGID))
        if addin is None:
            raise SimulationUnavailableError(
                f"the add-in could not be loaded from {dll}. Enable SOLIDWORKS "
                "Simulation under Tools > Add-ins (it needs a licence that "
                "includes Simulation)."
            )
        return addin

    def manager(self) -> Any:
        """``ICWStudyManager`` of the active part (loads the add-in if needed)."""
        if self._doc is None:
            addin = self.addin(load=True)
            cosmos = self._try(lambda: addin.CosmosWorks)
            doc = self._try(lambda: cosmos.ActiveDoc) if cosmos is not None else None
            if doc is None:
                raise SimulationUnavailableError(
                    "Simulation did not return the active part (check the add-in "
                    "is licensed and the part is the active document)."
                )
            self._doc = doc
        return self.flag(self._doc.StudyManager, "GetStudy", "CreateNewStudy3")

    def studies(self) -> list[tuple[int, Any]]:
        """``(index, study)`` for every study."""
        mgr = self.manager()
        count = int(self._try(lambda: mgr.StudyCount, 0) or 0)
        out = []
        for i in range(count):
            study = self._try(lambda i=i: mgr.GetStudy(i))
            if study is not None:
                out.append((i, self.flag(study, "RunAnalysis", "CreateMesh")))
        return out

    def active_index(self) -> int:
        """``ICWStudyManager.ActiveStudy`` (live: an index, -1 for none)."""
        mgr = self.manager()
        return int(self._try(lambda: mgr.ActiveStudy, -1))

    def study(self, name: str | None) -> Any:
        """The named study, or the active one when ``name`` is None.

        Raises:
            LookupError: Naming the studies that exist.
        """
        studies = self.studies()
        if name is None:
            index = self.active_index()
            for i, study in studies:
                if i == index:
                    return study
            raise LookupError(
                "The active part has no simulation study; call create_study first."
            )
        for _i, study in studies:
            if self._try(lambda s=study: s.Name) == name:
                return study
        names = ", ".join(str(self._try(lambda s=s: s.Name)) for _i, s in studies)
        raise LookupError(f"No study named {name!r} (studies: {names or 'none'}).")

    def recreate(self, name: str) -> Any:
        """Delete study ``name`` and create it again (empty), as the active one.

        A study created after the part has its material inherits it - the
        reliable way to give an empty study a material (see
        ``set_study_material``).

        Raises:
            RuntimeError: When SolidWorks does not re-create it.
        """
        mgr = self.flag(self.manager(), "DeleteStudy")
        self._try(lambda: mgr.DeleteStudy(name))
        err = _out_int()
        study = mgr.CreateNewStudy3(name, 0, 0, err)
        if study is None or _code(err) not in (0, None):
            raise RuntimeError(
                f"SOLIDWORKS did not re-create study {name!r} (error {_code(err)})."
            )
        mgr.ActiveStudy = int(mgr.StudyCount) - 1  # the re-created study
        return study

    def part_material(self) -> str | None:
        """The part's material name (what the studies report), or None."""
        from .documentation import _read_material
        from .io import _sw_type_info

        part = _sw_type_info.flagged(self._adapter.currentModel, "IPartDoc")
        name, _library = self._try(lambda: _read_material(part, None), ("", ""))
        return name or None

    def solid_bodies(self, study: Any) -> list[Any]:
        """Every ``ICWSolidBody`` of the study."""
        manager = self.flag(study.SolidManager, "GetComponentAt")
        bodies = []
        for i in range(int(self._try(lambda: manager.ComponentCount, 0) or 0)):
            comp = self._try(lambda i=i: manager.GetComponentAt(i, _out_int()))
            if comp is None:
                continue
            self.flag(comp, "GetSolidBodyAt")
            for j in range(int(self._try(lambda c=comp: c.SolidBodyCount, 0) or 0)):
                body = self._try(lambda c=comp, j=j: c.GetSolidBodyAt(j, _out_int()))
                if body is not None:
                    bodies.append(self.flag(body, "SetLibraryMaterial"))
        return bodies

    def counts(self, study: Any) -> tuple[int, int]:
        """``(fixtures, loads)`` of a study (live: a fixture has RestraintType)."""
        lbc = self.flag(study.LoadsAndRestraintsManager, "GetLoadsAndRestraints")
        fixtures = loads = 0
        for i in range(int(self._try(lambda: lbc.Count, 0) or 0)):
            item = self._try(lambda i=i: lbc.GetLoadsAndRestraints(i, _out_int()))
            if item is None:
                continue
            if self._try(lambda o=item: o.RestraintType) is not None:
                fixtures += 1
            else:
                loads += 1
        return fixtures, loads

    def resolve_faces(self, items: list[Any]) -> tuple[list[Any], list[dict[str, Any]]]:
        """``(faces, summaries)`` for validated ``faces`` items, all or nothing.

        Raises:
            LookupError: Naming the first item that is not a face of the part.
        """
        from .face_selection import FaceEdgeSelector, FaceInspector

        inspector = FaceInspector(self._adapter)
        selector = FaceEdgeSelector(self._adapter)
        listed = None
        handles = []
        for item in items:
            if isinstance(item, str):
                handles.append(inspector.resolve(item))
                continue
            if listed is None:
                listed = selector.faces()
            try:
                handles.append(selector.face_at_point(listed, item).handle)
            except LookupError:
                raise LookupError(
                    f"Face {item!r} is not a face of the active part (use a "
                    "face_id from list_faces or a point on the face, mm)."
                ) from None
        return handles, [inspector.summary(face) for face in handles]


def _part_problem(adapter: Any, operation: str) -> Any:
    """ERROR result unless a part is active (as the selection tools check)."""
    from ..base import AdapterResult, AdapterResultStatus
    from .io import _doc_type

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    doc_type = _doc_type(adapter)
    if doc_type is not None and doc_type != _PART:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=(
                f"{operation} requires an active part document "
                f"(active document type is {doc_type})."
            ),
        )
    return None


def _invalid(message: str) -> Any:
    from ..base import AdapterResult, AdapterResultStatus

    return AdapterResult(status=AdapterResultStatus.ERROR, error=message)


def _mesh(
    sess: SimulationSession, target: Any, quality: str, size: float | None
) -> dict[str, Any]:
    """Mesh ``target``; the default size and tolerance when ``size`` is None."""
    mesh = sess.flag(target.Mesh, "GetDefaultElementSizeAndTolerance")
    mesh.Quality = MESH_QUALITIES[quality]
    if size is None:
        element, tolerance = _out_double(), _out_double()
        mesh.GetDefaultElementSizeAndTolerance(_MESH_MM, element, tolerance)
        size, tol = float(_code(element)), float(_code(tolerance))
    else:
        tol = size * MESH_TOLERANCE_RATIO
    code = target.CreateMesh(_MESH_MM, size, tol)
    if code not in (0, None):
        raise RuntimeError(f"Meshing failed: {error_name(MESH_ERRORS, code)}.")
    return {
        "quality": quality,
        "element_size_mm": round(size, 4),
        "node_count": int(mesh.NodeCount),
        "element_count": int(mesh.ElementCount),
    }


class SolidWorksSimulationMixin:
    """Linear static studies on the active part (see the module docstring)."""

    currentModel: Any
    swApp: Any

    def _sim(self, operation: str, fn: Any) -> Any:
        from .com_utils import run_clean

        return run_clean(self, operation, lambda: fn(SimulationSession(self)))

    async def create_study(self, name: str, study_type: str = "static") -> Any:
        """See ``SolidWorksAdapter.create_study``."""
        try:
            name = validate_study_name(name)
            kind = normalize_study_type(study_type)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _part_problem(self, "create_study")
        if failure:
            return failure

        def _create(sess: SimulationSession) -> dict[str, Any]:
            # Live: Simulation does not see a body built since the last rebuild
            # (CreateNewStudy3 returns swsNewStudyErrorNoSolidBody = 1).
            model = sess.flag(self.currentModel, "ForceRebuild3")
            sess._try(lambda: model.ForceRebuild3(False))
            mgr = sess.manager()
            for _i, study in sess.studies():
                if study.Name == name:
                    raise ValueError(f"A study named {name!r} already exists.")
            err = _out_int()
            study = mgr.CreateNewStudy3(name, 0, 0, err)
            if study is None or _code(err) not in (0, None):
                raise RuntimeError(
                    f"SOLIDWORKS did not create the study (error {_code(err)})."
                )
            index = int(mgr.StudyCount) - 1
            if int(mgr.ActiveStudy) != index:
                mgr.ActiveStudy = index
            return {"name": name, "study_type": kind, "material": sess.part_material()}

        return self._sim("create_study", _create)

    async def set_study_material(
        self,
        material_name: str,
        database: str | None = None,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.set_study_material``."""
        name = str(material_name or "").strip()
        if not name:
            return _invalid("material_name is required.")
        failure = _part_problem(self, "set_study_material")
        if failure:
            return failure

        def _apply(sess: SimulationSession) -> dict[str, Any]:
            from .documentation import (
                find_library_material,
                library_files,
                material_library_folders,
                material_properties,
            )
            from .io import _sw_type_info

            target = sess.study(study)
            files = library_files(material_library_folders(self, self.swApp))
            found = find_library_material(files, name, database)
            if found is None:
                raise LookupError(
                    f"Material {name!r} not found in "
                    f"{database or 'the material libraries'!r}; use "
                    "list_available_materials for the exact name and library."
                )
            path, library = found
            study_name = str(target.Name)
            # 1. The part's material - reliable, and what new studies take.
            part = _sw_type_info.flagged(self.currentModel, "IPartDoc")
            db_name = database or (
                "SOLIDWORKS Materials"
                if library.lower() == "solidworks materials"
                else library
            )
            part.SetMaterialPropertyName2("", db_name, name)
            if (sess.part_material() or "").lower() != name.lower():
                raise RuntimeError(f"SOLIDWORKS did not apply {name!r} to the part.")
            # 2. The study. Live, ICWSolidBody.SetLibraryMaterial throws
            # RPC_E_SERVERFAULT at random and retrying does not help, but a
            # study created after the part has its material inherits it. So an
            # empty study (the usual create -> material order) is re-created;
            # only a study that already has fixtures or loads tries the call.
            fixtures, loads = sess.counts(target)
            if fixtures == 0 and loads == 0:
                sess.recreate(study_name)
            else:
                bodies = sess.solid_bodies(target)
                applied = bool(bodies) and all(
                    sess._try(lambda b=b: b.SetLibraryMaterial(path, name), False)
                    for b in bodies
                )
                if not applied:
                    raise RuntimeError(
                        f"The part now uses {name!r}, but Simulation refused to "
                        f"change study {study_name!r}, which already has fixtures "
                        "or loads. Create a new study with create_study (it takes "
                        "the part's material) and add them again."
                    )
            props = material_properties(path, name) or {}
            return {
                "study": study_name,
                "material": name,
                "database": db_name,
                "elastic_modulus_mpa": props.get("elastic_modulus_mpa"),
                "poisson_ratio": props.get("poisson_ratio"),
                "yield_strength_mpa": props.get("yield_strength_mpa"),
            }

        return self._sim("set_study_material", _apply)

    async def add_fixture(
        self,
        faces: list[Any],
        fixture_type: str = "fixed",
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_fixture``."""
        try:
            items = validate_faces(faces)
            kind = normalize_fixture_type(fixture_type)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _part_problem(self, "add_fixture")
        if failure:
            return failure

        def _fix(sess: SimulationSession) -> dict[str, Any]:
            target = sess.study(study)
            handles, summaries = sess.resolve_faces(items)
            lbc = sess.flag(target.LoadsAndRestraintsManager, "AddRestraint")
            err = _out_int()
            restraint = lbc.AddRestraint(
                FIXTURE_TYPES[kind],
                _variant("entities", handles),
                _variant("dispatch", None),
                err,
            )
            if restraint is None or _code(err) not in (0, None):
                raise RuntimeError(
                    f"SOLIDWORKS did not add the fixture (error {_code(err)})."
                )
            fixtures, _loads = sess.counts(target)
            return {
                "study": target.Name,
                "name": f"{kind.capitalize()}-{fixtures}",
                "fixture_type": kind,
                "faces": summaries,
            }

        return self._sim("add_fixture", _fix)

    async def add_load(
        self,
        faces: list[Any],
        load_type: str,
        value: float,
        direction: str = "normal",
        reverse: bool = False,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_load``."""
        try:
            items = validate_faces(faces)
            kind, amount, where = normalize_load(load_type, value, direction)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _part_problem(self, "add_load")
        if failure:
            return failure
        sent = signed(amount, bool(reverse))

        def _load(sess: SimulationSession) -> dict[str, Any]:
            target = sess.study(study)
            plane = None
            if where != "normal":
                model = sess.flag(self.currentModel, "FeatureByName")
                plane = sess._try(lambda: model.FeatureByName(where))
                if plane is None:
                    raise LookupError(f"No reference plane named {where!r}.")
            handles, summaries = sess.resolve_faces(items)
            lbc = sess.flag(
                target.LoadsAndRestraintsManager, "AddForce3", "AddPressure"
            )
            err = _out_int()
            entities = _variant("entities", handles)
            null = _variant("dispatch", None)
            none: list[float] = []
            if kind == "pressure":
                load = lbc.AddPressure(_PRESSURE_NORMAL, entities, null, err)
                if load is not None and _code(err) in (0, None):
                    sess.flag(load, "PressureBeginEdit", "PressureEndEdit")
                    load.PressureBeginEdit()
                    load.Value = mpa_to_pa(sent)  # live: only Pa sticks
                    if load.PressureEndEdit() not in (0, None):
                        raise RuntimeError("SOLIDWORKS refused the pressure value.")
            elif plane is None:
                load = lbc.AddForce3(
                    _FORCE_NORMAL, 0, -1, 0, 0, 0,
                    _variant("doubles", none), _variant("doubles", none),
                    False, False, 0, 0, 0, sent,
                    _variant("doubles", [1.0] * 6),
                    False, False, entities, null, False, err,
                )  # fmt: skip
            else:
                load = lbc.AddForce3(
                    _FORCE_DIRECTIONAL, 0, _REF_PLANE, 0, 0, 0,
                    _variant("doubles", none), _variant("doubles", none),
                    False, False, 0, 0, _UCODE_NORMAL_TO_PLANE, 0.0,
                    _variant("doubles", [0.0, 0.0, sent]),
                    False, False, entities, _variant("dispatch", plane), False, err,
                )  # fmt: skip
            if load is None or _code(err) not in (0, None):
                raise RuntimeError(
                    f"SOLIDWORKS did not add the {kind} (error {_code(err)})."
                )
            _fixtures, loads = sess.counts(target)
            return {
                "study": target.Name,
                "name": f"{kind.capitalize()}-{loads}",
                "load_type": kind,
                "value": amount,
                "units": "N" if kind == "force" else "MPa",
                "direction": where,
                "reverse": bool(reverse),
                "faces": summaries,
            }

        return self._sim("add_load", _load)

    async def mesh_study(
        self,
        quality: str = "high",
        element_size_mm: float | None = None,
        study: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.mesh_study``."""
        try:
            level = normalize_quality(quality)
            size = validate_element_size(element_size_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _part_problem(self, "mesh_study")
        if failure:
            return failure

        def _do(sess: SimulationSession) -> dict[str, Any]:
            target = sess.study(study)
            return {"study": target.Name, **_mesh(sess, target, level, size)}

        return self._sim("mesh_study", _do)

    async def run_study(self, study: str | None = None) -> Any:
        """See ``SolidWorksAdapter.run_study``."""
        import time

        failure = _part_problem(self, "run_study")
        if failure:
            return failure

        def _run(sess: SimulationSession) -> dict[str, Any]:
            target = sess.study(study)
            fixtures, loads = sess.counts(target)
            missing = missing_for_run(sess.part_material(), fixtures, loads)
            if missing:
                raise ValueError(
                    f"Study {target.Name!r} needs {', '.join(missing)} before it "
                    "can run."
                )
            state = sess._try(lambda: target.Mesh.MeshState)
            defaulted = state != _MESH_CURRENT
            if defaulted:
                _mesh(sess, target, "high", None)
            started = time.perf_counter()
            code = target.RunAnalysis()
            elapsed = time.perf_counter() - started
            if code in UNAVAILABLE_RUN_ERRORS:
                raise SimulationUnavailableError(
                    f"the solve was refused: {error_name(RUN_ERRORS, code)}."
                )
            if code in MATERIAL_RUN_ERRORS:
                raise RuntimeError(
                    f"The solve failed: {error_name(RUN_ERRORS, code)}. The study "
                    "has no material: call set_study_material (setting only the "
                    "part's material does not reach a study created earlier)."
                )
            if code not in (0, None):
                raise RuntimeError(f"The solve failed: {error_name(RUN_ERRORS, code)}.")
            return {
                "study": target.Name,
                "solve_seconds": round(elapsed, 2),
                "meshed_with_defaults": defaulted,
            }

        return self._sim("run_study", _run)

    async def get_study_results(self, study: str | None = None) -> Any:
        """See ``SolidWorksAdapter.get_study_results``."""
        failure = _part_problem(self, "get_study_results")
        if failure:
            return failure

        def _read(sess: SimulationSession) -> dict[str, Any]:
            target = sess.study(study)
            results = sess._try(lambda: target.Results)
            if results is not None:
                sess.flag(
                    results,
                    "GetMinMaxDisplacement",
                    "GetMinMaxStress",
                    "GetMinMaxFactorOfSafety",
                )
                null = _variant("dispatch", None)
                displacement = {
                    key: sess._try(
                        lambda c=component: results.GetMinMaxDisplacement(
                            c, 1, null, _MESH_MM, _out_int()
                        )
                    )
                    for key, component in _DISPLACEMENTS
                }
            if results is None or all(v is None for v in displacement.values()):
                raise LookupError(
                    f"Study {target.Name!r} has no results; call run_study first."
                )
            von_mises = sess._try(
                lambda: results.GetMinMaxStress(
                    _VON_MISES, 0, 1, null, _N_PER_MM2, _out_int()
                )
            )
            fos = sess._try(
                lambda: results.GetMinMaxFactorOfSafety(
                    True,
                    _variant("entities", []),
                    FOS_CRITERION_AUTOMATIC,
                    _FOS_SHELL_TOP,
                    _out_int(),
                )
            )
            payload = results_payload(displacement, von_mises, fos)
            return {"study": target.Name, **payload}

        return self._sim("get_study_results", _read)

    async def list_studies(self) -> Any:
        """See ``SolidWorksAdapter.list_studies`` (never loads the add-in)."""
        failure = _part_problem(self, "list_studies")
        if failure:
            return failure

        def _list(sess: SimulationSession) -> dict[str, Any]:
            if sess.addin(load=False) is None:
                return {"studies": [], "active_study": None, "simulation_loaded": False}
            active = sess.active_index()
            material = sess.part_material()
            entries = []
            active_name = None
            for index, study in sess.studies():
                fixtures, loads = sess.counts(study)
                mesh = sess._try(lambda s=study: s.Mesh)
                name = str(study.Name)
                if index == active:
                    active_name = name
                entries.append(
                    study_summary(
                        name,
                        analysis_type=sess._try(lambda s=study: s.AnalysisType, 0),
                        active=index == active,
                        material=material,
                        fixture_count=fixtures,
                        load_count=loads,
                        mesh_state=sess._try(lambda m=mesh: m.MeshState),
                        node_count=sess._try(lambda m=mesh: m.NodeCount),
                        element_count=sess._try(lambda m=mesh: m.ElementCount),
                        has_results=sess._try(lambda s=study: s.Results) is not None,
                    )
                )
            return {
                "studies": entries,
                "active_study": active_name,
                "simulation_loaded": True,
            }

        return self._sim("list_studies", _list)
