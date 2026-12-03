"""Simulation studies on assemblies (add-assembly-simulation).

Measured live on SOLIDWORKS 2025 (``spikes/simulation/probe_assembly_simulation.py``;
``com-api-pitfalls.md`` #56):

* An assembly face is named by its component instance name and a point in
  that component's part coordinates, as ``add_mate`` takes it; the faces
  ``FaceEdgeSelector.component_faces`` returns work as Simulation entities.
* ``ICWSolidManager.SetLibraryMaterialToAllBodiesByCompName`` sets one
  component's material in a study.

Pure helpers first (no COM, unit-tested directly), then the COM side.
"""

from __future__ import annotations

from typing import Any

_PART, _ASSEMBLY = 1, 2  # swDocumentTypes_e
#: What the simulation tools accept, by ``swDocumentTypes_e`` value.
_STUDY_DOCS = {_PART: "part", _ASSEMBLY: "assembly"}
#: The library ``set_study_material`` uses when none is given.
DEFAULT_LIBRARY = "SOLIDWORKS Materials"


def component_item(item: Any) -> dict[str, Any]:
    """A validated ``{"component", "point_mm"}`` face item.

    Raises:
        ValueError: When the component is blank or the point is not three
            numbers.
    """
    name = item.get("component")
    point = item.get("point_mm")
    if not isinstance(name, str) or not name.strip():
        raise ValueError(
            f"Face {item!r} needs a component: the instance name, as "
            "list_components reports it (e.g. 'Plate-1')."
        )
    if (
        not isinstance(point, (list, tuple))
        or len(point) != 3
        or not all(
            isinstance(c, (int, float)) and not isinstance(c, bool) for c in point
        )
    ):
        raise ValueError(
            f"Face {item!r} needs point_mm: [x, y, z] in mm, in the component's "
            "own part coordinates."
        )
    return {"component": name.strip(), "point_mm": [float(c) for c in point]}


def needs_component_message(item: Any) -> str:
    """The error for a part-style face item on an assembly."""
    return (
        f"Face {item!r} has no component. On an assembly, name each face as "
        '{"component": <instance name>, "point_mm": [x, y, z]}, the point in '
        "that part's own coordinates (as add_mate takes it); list_faces with "
        "component lists them."
    )


def component_on_part_message(item: Any) -> str:
    """The error for a component face item on a part."""
    return (
        f"Face {item!r} names a component, but the active document is a part: "
        "give a face_id from list_faces or an [x, y, z] point in mm."
    )


def check_items_for_document(items: list[Any], assembly: bool) -> None:
    """Refuse face items of the wrong form for the active document.

    Raises:
        ValueError: Naming the first item of the wrong form.
    """
    for item in items:
        if assembly and not isinstance(item, dict):
            raise ValueError(needs_component_message(item))
        if not assembly and isinstance(item, dict):
            raise ValueError(component_on_part_message(item))


# ---- COM side ---------------------------------------------------------------------


def study_doc_problem(adapter: Any, operation: str) -> Any:
    """ERROR result unless a part or an assembly is active."""
    from ..base import AdapterResult, AdapterResultStatus
    from .io import _doc_type

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    doc_type = _doc_type(adapter)
    if doc_type is not None and doc_type not in _STUDY_DOCS:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=(
                f"{operation} requires an active part or assembly document "
                f"(active document type is {doc_type})."
            ),
        )
    return None


def is_assembly(adapter: Any) -> bool:
    """True when the active document is an assembly."""
    from .io import _doc_type

    return _doc_type(adapter) == _ASSEMBLY


def find_components(adapter: Any, names: list[str]) -> dict[str, Any]:
    """``IComponent2`` by instance name in the active assembly.

    Raises:
        LookupError: Naming the missing components and listing what the
            assembly holds.
    """
    from .io import _find_components, _sw_type_info

    assembly = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    try:
        return _find_components(adapter, assembly, sorted(set(names)))
    except Exception as exc:  # noqa: BLE001 - _find_components raises Exception
        raise LookupError(str(exc)) from None


def resolve_component_items(
    adapter: Any, items: list[dict[str, Any]]
) -> tuple[list[Any], list[dict[str, Any]]]:
    """``(faces, summaries)`` for ``{"component", "point_mm"}`` items.

    Raises:
        LookupError: For an unknown component, or a point on no face of it.
    """
    from .face_selection import FaceEdgeSelector, FaceInspector

    found = find_components(adapter, [item["component"] for item in items])
    selector = FaceEdgeSelector(adapter)
    inspector = FaceInspector(adapter)
    handles, summaries = [], []
    for item in items:
        name, point = item["component"], item["point_mm"]
        try:
            face = selector.face_at_point(
                selector.component_faces(found[name]), point
            ).handle
        except LookupError:
            raise LookupError(
                f"Face {item!r}: no face of {name} at {point} mm (its own part "
                "coordinates); list_faces with component lists its faces."
            ) from None
        handles.append(face)
        summary = inspector.summary(face)
        summaries.append(
            {
                "component": name,
                "surface": summary.get("surface"),
                "area_mm2": summary.get("area_mm2"),
            }
        )
    return handles, summaries


def set_component_materials(
    sess: Any, study: Any, component: str | None, library: str, material: str
) -> list[str]:
    """Apply ``material`` to one component of an assembly study, or to all.

    Returns:
        list[str]: The components changed.

    Raises:
        LookupError: When ``component`` is not in the study.
        RuntimeError: When SOLIDWORKS refuses the material.
    """
    from .simulation import _out_int

    manager = sess.flag(
        study.SolidManager, "GetComponentAt", "SetLibraryMaterialToAllBodiesByCompName"
    )
    names = []
    for index in range(int(sess._try(lambda: manager.ComponentCount, 0) or 0)):
        part = sess._try(lambda i=index: manager.GetComponentAt(i, _out_int()))
        name = sess._try(lambda p=part: p.ComponentName)
        if name:
            names.append(str(name))
    if component is not None and component not in names:
        raise LookupError(
            f"Component {component!r} is not in the study (it holds: "
            f"{', '.join(names) or 'none'})."
        )
    targets = [component] if component is not None else names
    for name in targets:
        code = manager.SetLibraryMaterialToAllBodiesByCompName(name, library, material)
        if code not in (0, None):
            raise RuntimeError(
                f"SOLIDWORKS did not apply {material!r} to {name} (error {code})."
            )
    return targets
