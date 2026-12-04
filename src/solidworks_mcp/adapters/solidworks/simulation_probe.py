"""Results at points and per assembly component (add-simulation-setup-controls).

Measured live on SOLIDWORKS 2025 (``spikes/simulation/probe_setup_controls.py``;
``com-api-pitfalls.md`` #57):

* ``ICWResults.GetDisplacementAtPoints`` returns nothing, so a point's
  values are read at the nearest mesh node.
* ``ICWMesh.GetNodeDataFromEntity(entity, count)`` gives flat
  ``[node, x, y, z, ...]`` in metres, in the model's (assembly's)
  coordinates; a body or a component is accepted as the entity.
* ``GetDisplacementForEntities(component, 1, null, entities, mm, err)`` and
  ``GetStressForEntities2(True, VON, 1, null, entities, MPa, err)`` give flat
  ``[node, value, ...]`` for the same entities.
* A component's ``Transform2.ArrayData`` maps its part coordinates into the
  assembly: nine rotation values, then the translation in metres.

The module has two halves: pure helpers (validation, nearest node, payloads;
no COM, unit-tested directly) and the COM side.
"""

from __future__ import annotations

import math
from typing import Any

#: Most points one call reads.
MAX_POINTS = 50
#: How far a point may be from its nearest node, mm, at least: the limit is
#: the study's global element size when that is larger (live: on a 4 mm mesh
#: a point on a shaft's surface was 1.007 mm from every node).
ON_MODEL_MM = 1.0
#: ``GetDisplacementForEntities`` components, in reply order.
DISPLACEMENT_KEYS = (("ux", 0), ("uy", 1), ("uz", 2), ("resultant", 3))


# ---- pure helpers -----------------------------------------------------------------


def validate_probe_points(points: Any) -> list[Any]:
    """1 to 50 points: ``[x, y, z]`` mm, or ``{component, point_mm}``.

    Raises:
        ValueError: With a sentence saying what is wrong.
    """
    from .simulation_assembly import component_item

    if not isinstance(points, (list, tuple)) or not points:
        raise ValueError(
            "points must be a non-empty list of [x, y, z] points in mm, or "
            '{"component", "point_mm"} items on an assembly.'
        )
    if len(points) > MAX_POINTS:
        raise ValueError(
            f"points takes at most {MAX_POINTS} points (got {len(points)})."
        )
    items: list[Any] = []
    for item in points:
        if isinstance(item, dict):
            items.append(component_item(item))
        elif (
            isinstance(item, (list, tuple))
            and len(item) == 3
            and all(
                isinstance(c, (int, float))
                and not isinstance(c, bool)
                and math.isfinite(c)
                for c in item
            )
        ):
            items.append([float(c) for c in item])
        else:
            raise ValueError(f"Point {item!r} is not an [x, y, z] point in mm.")
    return items


def transform_point(data: Any, point_mm: list[float]) -> list[float]:
    """A component's part point (mm) in the assembly, by ``Transform2.ArrayData``.

    SOLIDWORKS transforms a row vector: ``p' = p R + t`` with ``R`` the first
    nine values (row by row) and ``t`` the next three, in metres.

    Raises:
        ValueError: When the transform is unreadable.
    """
    try:
        values = [float(v) for v in data]
    except (TypeError, ValueError):
        raise ValueError("The component's placement could not be read.") from None
    if len(values) < 12:
        raise ValueError("The component's placement could not be read.")
    r, t = values[0:9], values[9:12]
    x, y, z = point_mm
    return [
        x * r[0] + y * r[3] + z * r[6] + t[0] * 1000.0,
        x * r[1] + y * r[4] + z * r[7] + t[1] * 1000.0,
        x * r[2] + y * r[5] + z * r[8] + t[2] * 1000.0,
    ]


def node_rows(raw: Any) -> list[tuple[int, list[float]]]:
    """``[(node, [x, y, z] mm), ...]`` from ``GetNodeDataFromEntity`` (metres)."""
    try:
        values = [float(v) for v in raw or []]
    except (TypeError, ValueError):
        return []
    return [
        (int(values[i]), [c * 1000.0 for c in values[i + 1 : i + 4]])
        for i in range(0, len(values) - 3, 4)
    ]


def nearest_node(
    rows: list[tuple[int, list[float]]], point_mm: list[float]
) -> tuple[int, list[float], float] | None:
    """``(node, node_mm, distance_mm)`` of the node nearest the point, or None."""
    best = None
    for node, at in rows:
        d = math.dist(at, point_mm)
        if best is None or d < best[2]:
            best = (node, at, d)
    return best


def by_node(raw: Any) -> dict[int, float]:
    """``{node: value}`` from a flat ``[node, value, ...]`` result."""
    try:
        values = [float(v) for v in raw or []]
    except (TypeError, ValueError):
        return {}
    return {int(values[i]): values[i + 1] for i in range(0, len(values) - 1, 2)}


def _round(value: float | None, digits: int) -> float | None:
    return None if value is None else round(value, digits) + 0.0


def probe_entry(
    point: Any,
    node: int,
    node_mm: list[float],
    distance_mm: float,
    values: dict[str, float | None],
) -> dict[str, Any]:
    """One ``probe_study_results`` entry (unreadable values None)."""
    return {
        "point": point,
        "node": node,
        "node_mm": [round(c, 4) + 0.0 for c in node_mm],
        "distance_mm": round(distance_mm, 4) + 0.0,
        "displacement_mm": {
            key: _round(values.get(key), 7) for key, _code in DISPLACEMENT_KEYS
        },
        "von_mises_mpa": _round(values.get("von_mises"), 4),
    }


def on_model_limit(global_size_mm: float | None) -> float:
    """How far a point may be from its nearest node: 1 mm or one element."""
    return max(ON_MODEL_MM, global_size_mm or 0.0)


def off_model_message(
    point: Any, distance_mm: float | None, limit_mm: float = ON_MODEL_MM
) -> str:
    """The error for a point farther than ``limit_mm`` from every node."""
    where = (
        "the model has no mesh nodes"
        if distance_mm is None
        else f"its nearest mesh node is {round(distance_mm, 3)} mm away"
    )
    return (
        f"Point {point!r} is not on the model ({where}; a point must be within "
        f"{round(limit_mm, 3)} mm of a mesh node). Give a point on the model, in mm."
    )


def component_stress_entry(
    name: str, von_mises: dict[int, float], displacement: dict[int, float]
) -> dict[str, Any]:
    """One ``component_stress`` entry: the component's largest values."""
    entry: dict[str, Any] = {
        "component": name,
        "von_mises_max_mpa": None,
        "displacement_max_mm": None,
    }
    if von_mises:
        node = max(von_mises, key=lambda n: von_mises[n])
        entry["von_mises_max_mpa"] = {"value": round(von_mises[node], 4), "node": node}
    if displacement:
        entry["displacement_max_mm"] = round(max(displacement.values()), 7) + 0.0
    return entry


# ---- COM side ---------------------------------------------------------------------


def _results_for(sess: Any, results: Any, entity: Any) -> dict[str, dict[int, float]]:
    """Displacements and von Mises by node for one entity."""
    from .simulation import _MESH_MM, _N_PER_MM2, _VON_MISES, _out_int, _variant

    null = _variant("dispatch", None)
    entities = _variant("entities", [entity])
    out = {
        key: by_node(
            sess._try(
                lambda c=code: results.GetDisplacementForEntities(
                    c, 1, null, entities, _MESH_MM, _out_int()
                )
            )
        )
        for key, code in DISPLACEMENT_KEYS
    }
    out["von_mises"] = by_node(
        sess._try(
            lambda: results.GetStressForEntities2(
                True, _VON_MISES, 1, null, entities, _N_PER_MM2, _out_int()
            )
        )
    )
    return out


def model_entities(adapter: Any) -> list[tuple[str, Any, Any]]:
    """``(label, entity, transform data)`` for each body or component.

    A part gives its solid bodies (no transform); an assembly its top-level
    components with their ``Transform2.ArrayData``.
    """
    from .io import _component_pairs, _sw_type_info
    from .simulation_assembly import is_assembly

    model = adapter.currentModel
    if is_assembly(adapter):
        assembly = _sw_type_info.flagged(model, "IAssemblyDoc")
        out = []
        for name, component in _component_pairs(adapter, assembly):
            if component is None:
                continue
            data = adapter._attempt(lambda c=component: list(c.Transform2.ArrayData))
            out.append((name, component, data))
        return out
    part = _sw_type_info.flagged(model, "IPartDoc")
    bodies = (
        adapter._attempt(lambda: list(part.GetBodies2(0, True)), default=None) or []
    )
    return [(f"body {i + 1}", body, None) for i, body in enumerate(bodies)]


def _results_or_error(sess: Any, target: Any) -> Any:
    """The study's results, refusing a modal study or one without results."""
    from .simulation_modes import MODAL_TYPES, study_kind

    kind = study_kind(sess, target)
    if kind in MODAL_TYPES:
        raise ValueError(
            f"Study {target.Name!r} is a {kind} study; probe_study_results reads "
            "a static study's displacement and stress."
        )
    results = sess._try(lambda: target.Results)
    if results is None:
        raise LookupError(
            f"Study {target.Name!r} has no results; call run_study first."
        )
    return sess.flag(results, "GetDisplacementForEntities", "GetStressForEntities2")


def probe_points(
    sess: Any, adapter: Any, target: Any, items: list[Any]
) -> list[dict[str, Any]]:
    """Each point's nearest node and the values there.

    Raises:
        LookupError: For a point off the model or an unknown component.
        ValueError: For a modal study, or items that do not fit the document.
    """
    from .simulation_assembly import check_items_for_document, is_assembly

    results = _results_or_error(sess, target)
    assembly = is_assembly(adapter)
    check_items_for_document(items, assembly)
    entities = model_entities(adapter)
    if assembly:
        from .simulation_assembly import find_components

        find_components(adapter, [item["component"] for item in items])
    mesh = sess.flag(target.Mesh, "GetNodeDataFromEntity")
    from .simulation import _out_int
    from .simulation_setup import global_element_size

    limit = on_model_limit(global_element_size(sess, target))

    nodes = {
        label: node_rows(
            sess._try(lambda e=entity: mesh.GetNodeDataFromEntity(e, _out_int()))
        )
        for label, entity, _data in entities
    }
    picked = []
    for item in items:
        if assembly:
            data = next(d for label, _e, d in entities if label == item["component"])
            where = transform_point(data, item["point_mm"])
            candidates = [item["component"]]
        else:
            where = item
            candidates = list(nodes)
        best = None
        for label in candidates:
            found = nearest_node(nodes[label], where)
            if found is not None and (best is None or found[2] < best[1][2]):
                best = (label, found)
        if best is None or best[1][2] > limit:
            raise LookupError(
                off_model_message(item, best[1][2] if best else None, limit)
            )
        picked.append((item, best[0], best[1]))
    values: dict[str, dict[str, dict[int, float]]] = {}
    for _item, label, _found in picked:
        if label not in values:
            entity = next(e for name, e, _d in entities if name == label)
            values[label] = _results_for(sess, results, entity)
    return [
        probe_entry(
            item,
            node,
            at,
            distance,
            {key: values[label][key].get(node) for key in values[label]},
        )
        for item, label, (node, at, distance) in picked
    ]


def read_component_stress(
    sess: Any, adapter: Any, results: Any
) -> list[dict[str, Any]]:
    """``component_stress`` for every top-level component of an assembly."""
    sess.flag(results, "GetDisplacementForEntities", "GetStressForEntities2")
    out = []
    for name, component, _data in model_entities(adapter):
        got = _results_for(sess, results, component)
        out.append(component_stress_entry(name, got["von_mises"], got["resultant"]))
    return out


class SolidWorksSimulationProbeMixin:
    """Results at points of a solved static study (``probe_study_results``)."""

    currentModel: Any

    async def probe_study_results(
        self, points: list[Any], study: str | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.probe_study_results``."""
        from .simulation import _invalid
        from .simulation_assembly import study_doc_problem

        try:
            items = validate_probe_points(points)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = study_doc_problem(self, "probe_study_results")
        if failure:
            return failure

        def _probe(sess: Any) -> dict[str, Any]:
            target = sess.study(study)
            return {
                "study": str(target.Name),
                "points": probe_points(sess, self, target, items),
            }

        return self._sim("probe_study_results", _probe)  # type: ignore[attr-defined]
