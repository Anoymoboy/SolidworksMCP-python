"""Ambient conditions and the global mesh of a flow project (add-flow-external).

Measured live on Flow Simulation 2025
(``spikes/simulation/probe_flow_external_drag.py``; ``com-api-pitfalls.md``
#87), a 20 mm sphere with a project from the ``external_air`` template (made
in the wizard: external analysis, air):

* ``FDAProject.GlobalInitialConditions`` (through
  ``GetInterface("IParametrizedFeature")``) holds 9 pressure (Pa), 10
  temperature (K) and 11-13 velocity x/y/z (m/s): the free stream of an
  external project, the starting state of an internal one. ``SetValue(0.075)``
  on 11 returned 0 and read back.
* ``FDAProject.GlobalMeshSettings`` has one parameter, 7, the initial mesh
  level (``LongValue`` 3; ``SetLongValue(5)`` read back 5).
* 0.075 m/s air past the sphere (Re 99): an X-force goal read 1.037e-6 N at
  level 3 and 1.047e-6 N at level 5; Schiller-Naumann gives 1.167e-6 N
  (Cd 1.097), about 10 % more.
"""

from __future__ import annotations

import math
from typing import Any

#: ``nikParametersTypes_e`` in the global initial conditions.
_PRESSURE, _TEMPERATURE, _VELOCITY = 9, 10, (11, 12, 13)
#: ``nikInitialMeshLevel``.
_MESH_LEVEL = 7
MESH_LEVELS = (1, 7)

# ---- pure helpers ------------------------------------------------------------------


def _finite(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(value)
    )


def ambient_request(
    velocity_mps: Any = None, pressure_pa: Any = None, temperature_k: Any = None
) -> dict[str, Any]:
    """The checked ambient conditions (at least one).

    Raises:
        ValueError: When none is given or one is out of range.
    """
    if velocity_mps is None and pressure_pa is None and temperature_k is None:
        raise ValueError("Give velocity_mps, pressure_pa and/or temperature_k to set.")
    velocity = None
    if velocity_mps is not None:
        if (
            not isinstance(velocity_mps, (list, tuple))
            or len(velocity_mps) != 3
            or not all(_finite(v) for v in velocity_mps)
        ):
            raise ValueError("velocity_mps must be [vx, vy, vz] in m/s.")
        velocity = [float(v) for v in velocity_mps]
    if pressure_pa is not None and (not _finite(pressure_pa) or pressure_pa <= 0):
        raise ValueError("pressure_pa must be an absolute pressure above 0 Pa.")
    if temperature_k is not None and (
        not _finite(temperature_k) or not 1 <= temperature_k <= 5000
    ):
        raise ValueError("temperature_k must be from 1 to 5000 K.")
    return {
        "velocity_mps": velocity,
        "pressure_pa": None if pressure_pa is None else float(pressure_pa),
        "temperature_k": None if temperature_k is None else float(temperature_k),
    }


def mesh_level(level: Any) -> int:
    """The checked global mesh level.

    Raises:
        ValueError: Unless a whole number from 1 to 7.
    """
    low, high = MESH_LEVELS
    if (
        isinstance(level, bool)
        or not isinstance(level, int)
        or not low <= level <= high
    ):
        raise ValueError(f"level must be a whole number from {low} to {high}.")
    return level


# ---- COM side ---------------------------------------------------------------------


class SolidWorksFlowConditionsMixin:
    """Ambient conditions and the global mesh of flow projects."""

    currentModel: Any
    _flow: Any

    async def set_flow_ambient(
        self,
        velocity_mps: list[float] | None = None,
        pressure_pa: float | None = None,
        temperature_k: float | None = None,
        project: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.set_flow_ambient``."""
        from .flow_simulation import call, flow_doc_problem, set_value
        from .simulation import _invalid

        try:
            request = ambient_request(velocity_mps, pressure_pa, temperature_k)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "set_flow_ambient")
        if failure:
            return failure

        def _set(sess: Any) -> dict[str, Any]:
            target = sess.project(project)
            params = sess.parameters(call(target, "GlobalInitialConditions"))
            if request["velocity_mps"] is not None:
                for code, value in zip(_VELOCITY, request["velocity_mps"], strict=True):
                    set_value(params.get(code), value, "m/s")
            if request["pressure_pa"] is not None:
                set_value(params.get(_PRESSURE), request["pressure_pa"], "Pa")
            if request["temperature_k"] is not None:
                set_value(params.get(_TEMPERATURE), request["temperature_k"], "K")

            def read(code: int) -> float | None:
                param = params.get(code)
                return None if param is None else float(call(param, "Value"))

            return {
                "project": str(call(target, "Name")),
                "velocity_mps": [read(code) for code in _VELOCITY],
                "pressure_pa": read(_PRESSURE),
                "temperature_k": read(_TEMPERATURE),
            }

        return self._flow("set_flow_ambient", _set)

    async def set_flow_mesh(self, level: int, project: str | None = None) -> Any:
        """See ``SolidWorksAdapter.set_flow_mesh``."""
        from .flow_simulation import call, flow_doc_problem
        from .simulation import _invalid

        try:
            wanted = mesh_level(level)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = flow_doc_problem(self, "set_flow_mesh")
        if failure:
            return failure

        def _set(sess: Any) -> dict[str, Any]:
            target = sess.project(project)
            param = sess.parameters(call(target, "GlobalMeshSettings")).get(_MESH_LEVEL)
            if param is None or param.SetLongValue(wanted) != 0:
                raise RuntimeError(f"Flow Simulation refused mesh level {wanted}.")
            read = int(call(param, "LongValue"))
            if read != wanted:
                raise RuntimeError(
                    f"Flow Simulation set mesh level {read}, not {wanted}."
                )
            return {"project": str(call(target, "Name")), "level": read}

        return self._flow("set_flow_mesh", _set)
