"""Heat transfer in Flow Simulation projects (add-flow-heat-transfer).

Measured live on Flow Simulation 2025 (``spikes/simulation/probe_flow_heat.py``;
``com-api-pitfalls.md`` #86), the 10 mm water pipe at 0.01 m/s:

* ``FDAProject.EnableHeatTransferInSolids = True`` turns on conduction in
  the part; a solve then needs a solid material ("You have heat conduction
  in solid but no solid substances was defined"). ``FDAProject.
  DefaultSolidMaterial`` is itself the parameter list (no ``GetInterface``):
  parameter 32 takes an engineering-database path with ``SetStringValue``
  (``Pre-Defined\\Metals\\Aluminum`` 0; an unknown one 2, kept as was).
* A surface heat source is feature 3: parameter 42 its kind (0 heat
  generation rate, W, parameter 21; 1 surface rate, W/m^2, parameter 22).
* An opening's fluid temperature is parameter 10 (K). With 300 K in and 1 W
  on the outer face of an aluminium pipe the outlet's bulk temperature read
  300.294 K (hand P / (m cp) = 0.309 K with the solved mass flow).
"""

from __future__ import annotations

import math
from typing import Any

#: ``nikFeaturesTypes_e``: a surface heat source.
SURFACE_SOURCE = 3
#: ``nikParametersTypes_e``.
_SOURCE_KIND, _SOLID_MATERIAL = 42, 32
#: kind -> (``nikSurfaceSourceTypes_e``, value parameter, unit).
HEAT_SOURCES: dict[str, tuple[int, int, str]] = {
    "power": (0, 21, "W"),
    "heat_flux": (1, 22, "W/m^2"),
}
_ROOTS = ("pre-defined\\", "user defined\\", "user-defined\\")

# ---- pure helpers ------------------------------------------------------------------


def material_path(name: Any) -> str:
    """An engineering-database solid path (``Metals\\Copper`` gains ``Pre-Defined\\``).

    Raises:
        ValueError: Unless it names a material.
    """
    if not isinstance(name, str) or not name.strip().strip("\\/"):
        raise ValueError(
            "solid_material must name a solid in the engineering database, e.g. "
            "'Metals\\Aluminum' or 'Alloys\\Steel Stainless 321'."
        )
    path = name.strip().replace("/", "\\").strip("\\")
    path = "\\".join(part.strip() for part in path.split("\\"))
    if not path.casefold().startswith(_ROOTS):
        path = "Pre-Defined\\" + path
    return path


def source_request(kind: Any, value: Any) -> dict[str, Any]:
    """The checked heat source (a negative value takes heat out).

    Raises:
        ValueError: For an unknown kind or a value that is zero or not a number.
    """
    key = str(kind or "").strip().casefold().replace(" ", "_").replace("-", "_")
    if key not in HEAT_SOURCES:
        raise ValueError("kind must be one of: power (W), heat_flux (W/m^2).")
    code, param, unit = HEAT_SOURCES[key]
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value == 0
    ):
        raise ValueError(f"value must be a non-zero number ({unit}).")
    return {
        "kind": key,
        "code": code,
        "param": param,
        "unit": unit,
        "value": float(value),
    }


# ---- COM side ---------------------------------------------------------------------


def own_parameters(obj: Any) -> dict[int, Any]:
    """The parameters of an object that is its own parameter list."""
    from .flow_simulation import call

    listed = call(obj, "EnumParameters")
    found: dict[int, Any] = {}
    if listed is None:
        return found
    call(listed, "Reset")
    while True:
        item = call(listed, "Next")
        if item is None:
            return found
        found[int(call(item, "Type"))] = item


def read_material(param: Any) -> str:
    """A string parameter's value (``GetStringValue`` returns ``(code, text)``)."""
    got = param.GetStringValue()
    return str(got[1] if isinstance(got, (tuple, list)) else got or "")


def _material(project: Any, path: str | None) -> str:
    """Set the default solid material when ``path`` is given; the one in force.

    Raises:
        ValueError: When Flow Simulation has no such material (or no
            material settings, as with conduction off).
    """
    from .flow_simulation import call

    holder = call(project, "DefaultSolidMaterial")
    param = None if holder is None else own_parameters(holder).get(_SOLID_MATERIAL)
    if path is not None and (param is None or param.SetStringValue(path) != 0):
        raise ValueError(
            f"Flow Simulation has no solid material {path!r} (engineering "
            r"database paths look like 'Pre-Defined\Metals\Aluminum'; set it "
            "with conduction on)."
        )
    return "" if param is None else read_material(param)


class SolidWorksFlowHeatMixin:
    """Heat transfer in flow projects."""

    currentModel: Any
    _flow: Any

    async def set_flow_heat_transfer(
        self,
        conduction: bool,
        solid_material: str | None = None,
        project: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.set_flow_heat_transfer``."""
        from .flow_simulation import call, flow_doc_problem
        from .simulation import _invalid

        if not isinstance(conduction, bool):
            return _invalid("conduction must be true or false.")
        try:
            path = None if solid_material is None else material_path(solid_material)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "set_flow_heat_transfer")
        if failure:
            return failure

        def _set(sess: Any) -> dict[str, Any]:
            target = sess.project(project)
            before = bool(call(target, "EnableHeatTransferInSolids"))
            # The solid material exists only while conduction is on.
            target.EnableHeatTransferInSolids = conduction
            read = bool(call(target, "EnableHeatTransferInSolids"))
            if read != conduction:
                raise RuntimeError(
                    "Flow Simulation did not change heat conduction in solids."
                )
            try:
                material = _material(target, path)
                if conduction and not material:
                    raise ValueError(
                        "Conduction in solids needs a solid_material (e.g. "
                        r"'Metals\Aluminum')."
                    )
            except ValueError:
                if conduction and not before:
                    target.EnableHeatTransferInSolids = False
                raise
            return {
                "project": str(call(target, "Name")),
                "conduction": read,
                "solid_material": material or None,
            }

        return self._flow("set_flow_heat_transfer", _set)

    async def add_flow_heat_source(
        self,
        faces: list[Any],
        kind: str,
        value: float,
        project: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_flow_heat_source``."""
        from .flow_simulation import call, flow_doc_problem, set_value
        from .simulation import _invalid, validate_faces

        try:
            items = validate_faces(faces)
            request = source_request(kind, value)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "add_flow_heat_source")
        if failure:
            return failure

        def _add(sess: Any) -> dict[str, Any]:
            target = sess.project(project)
            feature = target.CreateTemporaryFeature(SURFACE_SOURCE)
            param = sess.parameters(feature).get(_SOURCE_KIND)
            if param is None or param.SetLongValue(request["code"]) != 0:
                raise RuntimeError(
                    f"Flow Simulation refused a {request['kind']} source."
                )
            read = set_value(
                sess.parameters(feature).get(request["param"]),
                request["value"],
                request["unit"],
            )
            references = sess.take_faces(feature, items)
            if not target.AddTemporaryFeature(feature):
                raise RuntimeError("Flow Simulation did not add the heat source.")
            return {
                "project": str(call(target, "Name")),
                "name": str(call(feature, "Name")),
                "kind": request["kind"],
                "value": read,
                "unit": request["unit"],
                "faces": references,
            }

        return self._flow("add_flow_heat_source", _add)
