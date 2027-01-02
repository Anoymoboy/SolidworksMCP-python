"""Internal-flow projects with SOLIDWORKS Flow Simulation (add-flow-simulation).

Measured live on SOLIDWORKS 2025 with Flow Simulation 2025
(``spikes/simulation/probe_flow.py``; ``com-api-pitfalls.md`` #84), a closed
pipe, bore 10 mm and 200 mm long, saved first:

* The add-in object (``GetAddInObject("FloWorks.App")``) answers to no
  names from Python. The documented API does:
  ``Dispatch("NIKCommonApi2.BaseApiObject")``,
  ``LoadProductAPI2("Flow Simulation", "2025")``,
  ``Attach2RunningObject()`` then ``ActiveDocument()``. Its methods must be
  called and its properties read.
* ``ModelDoc.CreateProjectFromTemplate(internal_water.fwp, name)`` makes the
  project. ``FDAProject.CreateTemporaryFeature(2)`` is a boundary condition:
  its parameters (``IParametrizedFeature.EnumParameters()``) by ``Type``:
  41 the condition (``SetLongValue``), then the value in SI
  (``SetValue``, 0 = ok). Faces are selected in SOLIDWORKS and taken with
  ``ITopologyBasedFeature.UpdateReferenciesFromSelection(0)``;
  ``AddTemporaryFeature`` adds it. Goals: ``CreateTemporaryFeature(12)``,
  ``IParameterGoal.SetParameter`` / ``SetValueToCalculate``.
* ``Solve2`` returned False at once until ``ModelDoc.Rebuild(True, True,
  False, True, False)`` reset the computational domain and mesh (in the UI
  Run asks two questions instead). Then it solved in 6 s: inlet average
  static pressure 0.697 Pa above the outlet (hand 0.70 Pa) and outlet
  volume flow -7.779e-7 m^3/s (hand 7.854e-7).
"""

from __future__ import annotations

import math
import ntpath
import os
import types
from typing import Any

from .simulation_geometry import (
    check_results,
    current_geometry,
    forget_solve,
    note_since_solve,
    rebuilt,
    remember_solve,
)

#: The project template that ships with Flow Simulation.
DEFAULT_TEMPLATE = "internal_water"
TEMPLATE_DIR = r"C:\ProgramData\COSMOS Applications\Flow Simulation {year}\template"
#: ``nikFeaturesTypes_e``.
BOUNDARY_FEATURE, SURFACE_GOAL = 2, 12
#: ``nikParametersTypes_e``: the boundary condition's type.
CONDITION_PARAM = 41
#: ``nikParametersTypes_e``: the fluid temperature at an opening (K).
TEMPERATURE_PARAM = 10
#: The fluid temperature range accepted (K).
_TEMPERATURE_K = (1.0, 5000.0)
#: ``nikFeatureTopolReferenceTypes_e`` that took the selected faces.
FROM_SELECTION = 0

#: condition -> (``nikBoundaryConditionTypes_e``, value parameter, unit, role).
BOUNDARIES: dict[str, tuple[int, int, str, str]] = {
    "inlet_mass_flow": (0, 17, "kg/s", "inlet"),
    "inlet_volume_flow": (1, 18, "m^3/s", "inlet"),
    "inlet_velocity": (2, 19, "m/s", "inlet"),
    "outlet_mass_flow": (5, 17, "kg/s", "outlet"),
    "outlet_volume_flow": (6, 18, "m^3/s", "outlet"),
    "outlet_velocity": (7, 19, "m/s", "outlet"),
    "total_pressure": (9, 25, "Pa", "pressure"),
    "static_pressure": (10, 24, "Pa", "pressure"),
    "environment_pressure": (11, 9, "Pa", "pressure"),
}
#: goal parameter -> (``nikGoalParameters_e``, unit, a total with no average).
GOALS: dict[str, tuple[int, str, bool]] = {
    "static_pressure": (3, "Pa", False),
    "total_pressure": (18, "Pa", False),
    "dynamic_pressure": (19, "Pa", False),
    "velocity": (21, "m/s", False),
    "temperature": (4, "K", False),
    "solid_temperature": (1, "K", False),
    "volume_flow": (17, "m^3/s", True),
    "mass_flow": (6, "kg/s", True),
    "force": (37, "N", True),
    "force_x": (10, "N", True),
    "force_y": (11, "N", True),
    "force_z": (12, "N", True),
}
#: ``nikGoalValueCalculateTypes_e``.
CALCULATIONS = {"minimum": 0, "maximum": 1, "average": 2, "bulk_average": 3}
#: Words in a goal's name -> its unit, most specific first.
_UNITS_BY_NAME = (
    ("volume flow", "m^3/s"),
    ("mass flow", "kg/s"),
    ("pressure", "Pa"),
    ("velocity", "m/s"),
    ("force", "N"),
    ("temperature", "K"),
)

# ---- pure helpers ------------------------------------------------------------------


def call(obj: Any, name: str, *args: Any) -> Any:
    """``obj.name(*args)`` for a method, ``obj.name`` for a property."""
    attr = getattr(obj, name)
    return attr(*args) if isinstance(attr, types.MethodType) else attr


def _key(value: Any, label: str, allowed: Any) -> str:
    key = str(value or "").strip().casefold().replace(" ", "_").replace("-", "_")
    if key not in allowed:
        raise ValueError(f"{label} must be one of: {', '.join(allowed)}.")
    return key


def project_name(name: Any) -> str:
    """The checked project name.

    Raises:
        ValueError: When it is empty or not text.
    """
    if not isinstance(name, str) or not name.strip():
        raise ValueError("name must be the new flow project's name.")
    return name.strip()


def product_year(revision: Any) -> str:
    """The Flow Simulation year for a SOLIDWORKS revision (``33.x`` is 2025).

    Raises:
        ValueError: When the revision is not ``major.minor...``.
    """
    try:
        major = int(str(revision).split(".")[0])
    except ValueError:
        raise ValueError(
            f"Cannot tell the SOLIDWORKS version from {revision!r}."
        ) from None
    return str(1992 + major)


def template_path(template: Any, year: str) -> str:
    """The ``.fwp`` file for ``template`` (a path, or a name in the template folder).

    Raises:
        ValueError: When it is not text.
    """
    if template is None:
        template = DEFAULT_TEMPLATE
    if not isinstance(template, str) or not template.strip():
        raise ValueError("template must be a .fwp path or a template name.")
    template = template.strip()
    if not ntpath.isabs(template):
        template = ntpath.join(TEMPLATE_DIR.format(year=year), template)
    if not template.casefold().endswith(".fwp"):
        template += ".fwp"
    return template


def boundary_request(
    condition: Any, value: Any, temperature_k: Any = None
) -> dict[str, Any]:
    """The checked boundary condition.

    Raises:
        ValueError: For an unknown condition, a value that is not above 0, or
            a temperature that is out of range or on an outlet.
    """
    kind = _key(condition, "condition", BOUNDARIES)
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        unit = BOUNDARIES[kind][2]
        raise ValueError(f"value must be a number above 0 ({unit}).")
    code, param, unit, role = BOUNDARIES[kind]
    temperature = None
    if temperature_k is not None:
        low, high = _TEMPERATURE_K
        if (
            isinstance(temperature_k, bool)
            or not isinstance(temperature_k, (int, float))
            or not low <= temperature_k <= high
        ):
            raise ValueError(
                f"temperature_k must be a fluid temperature from {low:g} to {high:g} K."
            )
        if role == "outlet":
            raise ValueError(
                "temperature_k applies to inlets and pressure openings, not outlets."
            )
        temperature = float(temperature_k)
    return {
        "condition": kind,
        "code": code,
        "param": param,
        "unit": unit,
        "role": role,
        "value": float(value),
        "temperature_k": temperature,
    }


def goal_request(parameter: Any, calculate: Any = None) -> dict[str, Any]:
    """The checked surface goal.

    Raises:
        ValueError: For an unknown parameter or calculation, or a calculation
            on a flow (a total, with no average).
    """
    kind = _key(parameter, "parameter", GOALS)
    code, unit, total = GOALS[kind]
    if total:
        if calculate is not None:
            raise ValueError(f"{kind} is a total over the faces: leave calculate out.")
        how = None
    else:
        how = _key(calculate or "average", "calculate", CALCULATIONS)
    return {
        "parameter": kind,
        "code": code,
        "unit": unit,
        "calculate": how,
    }


def unit_of(goal_name: str) -> str | None:
    """A goal's unit from its name (``SG Average Static Pressure 1`` is Pa)."""
    text = goal_name.casefold()
    for words, unit in _UNITS_BY_NAME:
        if words in text:
            return unit
    return None


def missing_for_run(conditions: list[str], goals: int) -> list[str]:
    """What a flow project still needs before it can run.

    Flow driven through openings needs one held at a pressure; a project
    with no openings (external flow, set by ``set_flow_ambient``) needs none.
    """
    missing = []
    if conditions and not any(BOUNDARIES[c][3] == "pressure" for c in conditions):
        missing.append(
            "a pressure opening (add_flow_boundary with environment_pressure, "
            "static_pressure or total_pressure): an internal flow needs one"
        )
    if not goals:
        missing.append("a goal (add_flow_goal): the results are read from goals")
    return missing


# ---- COM side ---------------------------------------------------------------------


def set_value(param: Any, value: float, unit: str) -> float:
    """Set a parameter's SI value and return it read back.

    Raises:
        RuntimeError: When Flow Simulation refuses it or keeps another value.
    """
    if param is None or param.SetValue(value) != 0:
        raise RuntimeError(f"Flow Simulation refused {value} {unit}.")
    read = float(call(param, "Value"))
    if abs(read - value) > 1e-9 * max(1.0, abs(value)):
        raise RuntimeError(f"Flow Simulation set {read}, not {value} {unit}.")
    return read


def _nik() -> Any:
    """The documented Flow Simulation API object (replaced in unit tests)."""
    import win32com.client as win32

    return win32.Dispatch("NIKCommonApi2.BaseApiObject")


def _same_path(a: str, b: str) -> bool:
    return ntpath.normcase(ntpath.normpath(a)) == ntpath.normcase(ntpath.normpath(b))


class FlowSession:
    """The Flow Simulation objects for the active part, inside one COM operation.

    Args:
        adapter: A connected ``PyWin32Adapter``.
    """

    def __init__(self, adapter: Any) -> None:
        self._adapter = adapter
        self._doc: Any = None
        #: The API and application objects: the document dies with them.
        self._held: tuple[Any, ...] = ()

    def _try(self, fn: Any, default: Any = None) -> Any:
        return self._adapter._attempt(fn, default=default)

    def part_path(self) -> str:
        """The active part's file.

        Raises:
            ValueError: When it has never been saved.
        """
        from .com_utils import flag

        model = self._adapter.currentModel
        flag(self._adapter, model, "GetPathName")
        path = self._try(lambda: model.GetPathName()) or ""
        if not path:
            raise ValueError(
                "Save the part first (save_file with a path): Flow Simulation "
                "keeps its project beside the part file."
            )
        return str(path)

    def year(self) -> str:
        """The Flow Simulation year of the running SOLIDWORKS."""
        from .com_utils import flag

        app = self._adapter.swApp
        flag(self._adapter, app, "RevisionNumber")
        return product_year(self._try(lambda: app.RevisionNumber()))

    def doc(self) -> Any:
        """The Flow Simulation ``ModelDoc`` of the active part.

        Raises:
            RuntimeError: When Flow Simulation is not there or another
                document is active in SOLIDWORKS.
        """
        if self._doc is not None:
            return self._doc
        path = self.part_path()
        api = self._try(_nik)
        loaded = (
            None
            if api is None
            else self._try(lambda: api.LoadProductAPI2("Flow Simulation", self.year()))
        )
        if not loaded:
            raise RuntimeError(
                "SOLIDWORKS Flow Simulation is not available: install it and turn "
                "the add-in on (Tools > Add-Ins)."
            )
        app = call(api, "Attach2RunningObject")
        doc = call(app, "ActiveDocument")
        self._held = (api, app)
        active = str(self._try(lambda: call(doc, "GetPathName"), "") or "")
        if not active or not _same_path(active, path):
            raise RuntimeError(
                f"The active SOLIDWORKS document is not {ntpath.basename(path)}: "
                "activate it (activate_document) and retry."
            )
        self._doc = doc
        return doc

    def names(self) -> list[str]:
        """The flow projects on the part."""
        return [str(n) for n in (call(self.doc(), "GetProjectNames") or ())]

    def solve_key(self, project: str) -> str:
        """What a solve of ``project`` is noted under."""
        return f"flow|{self.part_path()}|{project}"

    def check_results(self, project: Any) -> dict[str, str]:
        """See ``simulation_geometry.check_results``."""
        name = str(call(project, "Name"))
        return check_results(
            self._adapter,
            self.solve_key(name),
            f"Flow project {name!r}",
            "run_flow_project",
        )

    def project(self, name: str | None) -> Any:
        """The named flow project (made active), or the active one.

        Raises:
            LookupError: When the part has no such project.
        """
        names = self.names()
        if not names:
            raise LookupError(
                "The part has no flow project: create one with create_flow_project."
            )
        doc = self.doc()
        if name is None:
            return call(doc, "GetActiveProject")
        if name not in names:
            raise LookupError(
                f"No flow project named {name!r}; the part has: {', '.join(names)}."
            )
        config = call(doc, "ActiveConfiguration")
        return config.ActivateProject(name, False)

    def parameters(self, feature: Any) -> dict[int, Any]:
        """A feature's parameters by ``nikParametersTypes_e``."""
        params = feature.GetInterface("IParametrizedFeature")
        listed = call(params, "EnumParameters") if params is not None else None
        found: dict[int, Any] = {}
        if listed is None:
            return found
        call(listed, "Reset")
        while True:
            item = call(listed, "Next")
            if item is None:
                return found
            found[int(call(item, "Type"))] = item

    def features(self, project: Any) -> list[dict[str, Any]]:
        """The project's boundary conditions (with ``condition``) and goals."""
        codes = {code: kind for kind, (code, *_rest) in BOUNDARIES.items()}
        listed = call(project, "EnumFeatures")
        call(listed, "Reset")
        rows = []
        while True:
            feature = call(listed, "Next")
            if feature is None:
                return rows
            kind = int(call(feature, "Type"))
            row: dict[str, Any] = {"name": str(call(feature, "Name")), "type": kind}
            if kind == BOUNDARY_FEATURE:
                param = self.parameters(feature).get(CONDITION_PARAM)
                code = self._try(lambda p=param: int(call(p, "LongValue")))
                row["condition"] = codes.get(code)
            rows.append(row)

    def take_faces(self, feature: Any, items: list[Any]) -> list[str]:
        """Point ``feature`` at the faces; their names as Flow Simulation reads them.

        Raises:
            RuntimeError: When the faces do not attach.
        """
        from .part_features import resolve_faces, select_entities
        from .simulation_assembly import (
            check_items_for_document,
            is_assembly,
            resolve_component_items,
        )

        assembly = is_assembly(self._adapter)
        check_items_for_document(items, assembly)
        handles = (
            resolve_component_items(self._adapter, items)[0]
            if assembly
            else resolve_faces(self._adapter, items)
        )
        select_entities(self._adapter, handles, 0, False)
        topology = feature.GetInterface("ITopologyBasedFeature")
        taken = self._try(
            lambda: topology.UpdateReferenciesFromSelection(FROM_SELECTION)
        )
        model = self._adapter.currentModel
        self._try(lambda: model.ClearSelection2(True))
        if not taken:
            raise RuntimeError("Flow Simulation did not take the selected faces.")
        return [str(n) for n in (call(topology, "GetReferencesNames") or ())]

    def goals(self, project: Any) -> list[dict[str, Any]]:
        """The user goals of the last solve (service goals left out).

        Raises:
            LookupError: When the project has no results.
        """
        handler = call(project, "CreateResultHandler")
        self._try(lambda: call(handler, "LoadLastResults"))
        results = self._try(lambda: call(handler, "GetGoalsCalculationResults2"))
        if results is None:
            raise LookupError(
                "The flow project has no results: run it with run_flow_project."
            )
        listed = call(results, "GetGoalsEnum")
        call(listed, "Reset")
        rows = []
        while True:
            goal = call(listed, "Next")
            if goal is None:
                return rows
            if self._try(lambda g=goal: call(g, "IsServiceGoal"), False):
                continue
            name = str(call(goal, "GetGoalName"))
            rows.append(
                {
                    "name": name,
                    "value": float(call(goal, "GetLastCalculatedValue")),
                    "unit": unit_of(name),
                }
            )


def flow_doc_problem(adapter: Any, operation: str) -> Any:
    """ERROR result unless a part or an assembly is active."""
    from .io import _doc_type
    from .simulation import _invalid

    if not adapter.currentModel:
        return _invalid("No active model")
    doc_type = _doc_type(adapter)
    if doc_type is not None and doc_type not in (1, 2):
        return _invalid(
            f"{operation} works on a part or an assembly (active document type "
            f"is {doc_type})."
        )
    return None


#: Operations whose effect on a project earlier results do not include.
SETUP_CHANGES = frozenset(
    {
        "add_flow_boundary",
        "add_flow_goal",
        "set_flow_ambient",
        "set_flow_mesh",
        "set_flow_heat_transfer",
        "add_flow_heat_source",
    }
)


class SolidWorksFlowSimulationMixin:
    """Internal-flow projects on the active part."""

    currentModel: Any

    def _flow(self, operation: str, fn: Any) -> Any:
        from .com_utils import run_clean

        def _run() -> Any:
            sess = FlowSession(self)
            data = fn(sess)
            if operation in SETUP_CHANGES:
                note_since_solve(
                    self,
                    sess.solve_key(data["project"]),
                    f"{operation} changed the setup after the solve",
                )
            return data

        return run_clean(self, operation, _run)

    async def create_flow_project(self, name: str, template: str | None = None) -> Any:
        """See ``SolidWorksAdapter.create_flow_project``."""
        from .simulation import _invalid

        try:
            name = project_name(name)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "create_flow_project")
        if failure:
            return failure

        def _create(sess: FlowSession) -> dict[str, Any]:
            path = template_path(template, sess.year())
            if not os.path.isfile(path):
                raise ValueError(f"No Flow Simulation template at {path}.")
            if name in sess.names():
                raise ValueError(f"The part already has a flow project named {name!r}.")
            made = sess.doc().CreateProjectFromTemplate(path, name)
            if made is None or name not in sess.names():
                raise RuntimeError(f"Flow Simulation did not create project {name!r}.")
            forget_solve(self, sess.solve_key(name))
            return {"project": name, "template": path, "projects": sess.names()}

        return self._flow("create_flow_project", _create)

    async def add_flow_boundary(
        self,
        faces: list[Any],
        condition: str,
        value: float,
        project: str | None = None,
        temperature_k: float | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_flow_boundary``."""
        from .simulation import _invalid, validate_faces

        try:
            items = validate_faces(faces)
            request = boundary_request(condition, value, temperature_k)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "add_flow_boundary")
        if failure:
            return failure

        def _add(sess: FlowSession) -> dict[str, Any]:
            target = sess.project(project)
            feature = target.CreateTemporaryFeature(BOUNDARY_FEATURE)
            kind = sess.parameters(feature).get(CONDITION_PARAM)
            if kind is None or kind.SetLongValue(request["code"]) != 0:
                raise RuntimeError(f"Flow Simulation refused a {request['condition']}.")
            read = set_value(
                sess.parameters(feature).get(request["param"]),
                request["value"],
                request["unit"],
            )
            fluid_k = None
            if request["temperature_k"] is not None:
                fluid_k = set_value(
                    sess.parameters(feature).get(TEMPERATURE_PARAM),
                    request["temperature_k"],
                    "K",
                )
            references = sess.take_faces(feature, items)
            if not target.AddTemporaryFeature(feature):
                raise RuntimeError(
                    "Flow Simulation did not add the boundary condition."
                )
            reply = {
                "project": str(call(target, "Name")),
                "name": str(call(feature, "Name")),
                "condition": request["condition"],
                "value": read,
                "unit": request["unit"],
                "faces": references,
            }
            if fluid_k is not None:
                reply["temperature_k"] = fluid_k
            return reply

        return self._flow("add_flow_boundary", _add)

    async def add_flow_goal(
        self,
        faces: list[Any],
        parameter: str,
        calculate: str | None = None,
        project: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_flow_goal``."""
        from .simulation import _invalid, validate_faces

        try:
            items = validate_faces(faces)
            request = goal_request(parameter, calculate)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "add_flow_goal")
        if failure:
            return failure

        def _add(sess: FlowSession) -> dict[str, Any]:
            target = sess.project(project)
            feature = target.CreateTemporaryFeature(SURFACE_GOAL)
            goal = feature.GetInterface("IParameterGoal")
            if goal is None or goal.SetParameter(request["code"]) != 0:
                raise RuntimeError(
                    f"Flow Simulation refused a {request['parameter']} goal."
                )
            how = request["calculate"]
            if how is not None and goal.SetValueToCalculate(CALCULATIONS[how]) != 0:
                raise RuntimeError(f"Flow Simulation refused the {how} of the goal.")
            references = sess.take_faces(feature, items)
            if not target.AddTemporaryFeature(feature):
                raise RuntimeError("Flow Simulation did not add the goal.")
            return {
                "project": str(call(target, "Name")),
                "name": str(call(feature, "Name")),
                "parameter": request["parameter"],
                "calculate": how,
                "unit": request["unit"],
                "faces": references,
            }

        return self._flow("add_flow_goal", _add)

    async def run_flow_project(self, project: str | None = None) -> Any:
        """See ``SolidWorksAdapter.run_flow_project``."""
        failure = flow_doc_problem(self, "run_flow_project")
        if failure:
            return failure

        def _run(sess: FlowSession) -> dict[str, Any]:
            target = sess.project(project)
            rows = sess.features(target)
            conditions = [r["condition"] for r in rows if r.get("condition")]
            goals = sum(1 for r in rows if r["type"] == SURFACE_GOAL)
            missing = missing_for_run(conditions, goals)
            if missing:
                raise ValueError(
                    "The flow project needs " + "; and ".join(missing) + "."
                )
            doc = sess.doc()
            call(doc, "Save")
            doc.Rebuild(True, True, False, True, False)
            geometry = current_geometry(self) if rebuilt(self) else None
            key = sess.solve_key(str(call(target, "Name")))
            note_since_solve(self, key, "A later run_flow_project did not finish")
            if not target.Solve2(True, True, True, False):
                why = str(
                    sess._try(lambda: call(target, "GetLastRebuildError"), "") or ""
                )
                raise RuntimeError(
                    "Flow Simulation did not solve the project"
                    + (f": {why}" if why else ".")
                )
            remember_solve(self, key, geometry)
            return {
                "project": str(call(target, "Name")),
                "conditions": conditions,
                "goals": sess.goals(target),
            }

        return self._flow("run_flow_project", _run)

    async def get_flow_results(self, project: str | None = None) -> Any:
        """See ``SolidWorksAdapter.get_flow_results``."""
        failure = flow_doc_problem(self, "get_flow_results")
        if failure:
            return failure

        def _read(sess: FlowSession) -> dict[str, Any]:
            target = sess.project(project)
            goals = sess.goals(target)
            check = sess.check_results(target)
            return {"project": str(call(target, "Name")), "goals": goals, **check}

        return self._flow("get_flow_results", _read)

    async def get_flow_field(
        self,
        quantities: list[str] | None = None,
        points_mm: list[list[float]] | None = None,
        project: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.get_flow_field``."""
        from .flow_field import field_request, run_child
        from .simulation import _invalid

        try:
            request = field_request(quantities, points_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "get_flow_field")
        if failure:
            return failure

        def _read(sess: FlowSession) -> dict[str, Any]:
            target = sess.project(project)
            check = sess.check_results(target)
            answer = run_child(sess.part_path(), sess.year(), request)
            return {"project": str(call(target, "Name")), **answer, **check}

        return self._flow("get_flow_field", _read)
