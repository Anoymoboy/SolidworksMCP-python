"""Mass properties of each component of an assembly (add-component-mass).

Measured live on SOLIDWORKS 2025 (``spikes/assembly/probe_component_mass.py``;
``com-api-pitfalls.md`` #75): the assembly's
``IModelDocExtension.CreateMassProperty2()`` with ``SelectedItems`` set to
one ``IComponent2`` (a ``VT_ARRAY | VT_DISPATCH``) and ``Recalculate()``
gives that component's mass, volume and density, with its centre of mass in
assembly coordinates. A 9 000 mm3 steel plate read 70.2 g at 7 800 kg/m3, a
24 000 mm3 block with no material 24 g at 1 000 kg/m3, and the two summed to
the whole assembly's 94.2 g. A ``CreateMassProperty2`` made after one with
``SelectedItems`` keeps that selection, even in a later call, so the
assembly's total is measured with every component selected.
``IComponent2.GetBodies3`` needs an argument
late binding does not pass, so components are measured whole.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

# ---- pure helpers ------------------------------------------------------------------


def names_request(components: Any) -> list[str] | None:
    """The component names asked for, or ``None`` for all.

    Raises:
        ValueError: Unless a list of non-empty names.
    """
    if components is None:
        return None
    if not isinstance(components, (list, tuple)) or not components:
        raise ValueError("components must be a list of component names.")
    picked = []
    for item in components:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("components must be a list of component names.")
        picked.append(item.strip())
    return picked


def pick(available: list[str], wanted: list[str] | None) -> list[str]:
    """``wanted`` matched to ``available`` (case ignored), in ``wanted``'s order.

    Raises:
        LookupError: Naming the unknown components and the assembly's.
    """
    if wanted is None:
        return list(available)
    folded = {name.casefold(): name for name in available}
    missing = [w for w in wanted if w.casefold() not in folded]
    if missing:
        raise LookupError(
            f"No component named {', '.join(repr(m) for m in missing)}; the "
            f"assembly has: {', '.join(available) or 'no components'}."
        )
    return [folded[w.casefold()] for w in wanted]


def within(name: str, owners: Iterable[str]) -> bool:
    """Whether component ``name`` is one of ``owners`` or a part inside one.

    SOLIDWORKS names a part in a sub-assembly by its path (``Arm-1/Pin-1``).
    """
    return any(name == owner or name.startswith(f"{owner}/") for owner in owners)


def row(
    name: str,
    path: Any,
    material: Any,
    mass_kg: Any,
    volume_m3: Any,
    density: Any,
    centre_m: Any,
) -> dict[str, Any]:
    """One component's mass properties in the tool's units."""
    mass = float(mass_kg or 0.0)
    return {
        "name": name,
        "path": path or None,
        "material": material or None,
        "mass_kg": round(mass, 9),
        "mass_g": round(mass * 1000.0, 4),
        "volume_mm3": round(float(volume_m3 or 0.0) * 1e9, 4),
        "density_kg_m3": None if density is None else round(float(density), 3),
        "center_of_mass_mm": None
        if not centre_m
        else [round(float(c) * 1000.0, 4) for c in list(centre_m)[:3]],
    }


def summarise(rows: list[dict[str, Any]], total_kg: Any) -> dict[str, Any]:
    """The rows with each one's share of the assembly's mass, and the totals."""
    total = float(total_kg or 0.0)
    for item in rows:
        item["share_pct"] = (
            round(100.0 * item["mass_kg"] / total, 3) if total > 0 else None
        )
    listed = sum(item["mass_kg"] for item in rows)
    return {
        "components": rows,
        "count": len(rows),
        "listed_mass_kg": round(listed, 9),
        "listed_mass_g": round(listed * 1000.0, 4),
        "assembly_mass_kg": round(total, 9),
        "assembly_mass_g": round(total * 1000.0, 4),
    }


# ---- COM side ---------------------------------------------------------------------


def material_of(adapter: Any, component: Any) -> str | None:
    """A part component's material name; ``None`` for a sub-assembly or unset."""
    from .com_utils import flag
    from .documentation import _read_material
    from .io import _sw_type_info

    doc = adapter._attempt(lambda: component.GetModelDoc2(), default=None)
    if doc is None:
        return None
    model = _sw_type_info.flagged(doc, "IModelDoc2")
    flag(adapter, model, "GetType")
    if adapter._attempt(lambda: model.GetType(), default=None) != 1:
        return None
    part = _sw_type_info.flagged(doc, "IPartDoc")
    flag(adapter, part, "GetMaterialPropertyName2")
    name, _ = adapter._attempt(lambda: _read_material(part, None), default=("", ""))
    return name or None


def measure(adapter: Any, ext: Any, items: list[Any]) -> Any:
    """The assembly's mass property over ``items``.

    Raises:
        RuntimeError: When SOLIDWORKS gives none.
    """
    from .com_utils import flag
    from .io import _sw_type_info
    from .sheet_metal import _dispatch_array

    props = adapter._attempt(lambda: ext.CreateMassProperty2(), default=None)
    if props is None:
        raise RuntimeError("SOLIDWORKS gave no mass properties for the assembly.")
    props = _sw_type_info.flagged(props, "IMassProperty2")
    flag(adapter, props, "Recalculate")
    props.SelectedItems = _dispatch_array(items)
    adapter._attempt(lambda: props.Recalculate())
    return props


class SolidWorksComponentMassMixin:
    """Mass properties of each component of the active assembly."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def get_component_mass_properties(
        self, components: list[str] | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.get_component_mass_properties``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import flag, run_clean
        from .io import _component_pairs, _doc_type, _sw_type_info
        from .simulation import _invalid

        try:
            wanted = names_request(components)
        except ValueError as exc:
            return _invalid(str(exc))
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 2:
            return _invalid(
                "get_component_mass_properties needs an active assembly; for a "
                "part use get_mass_properties or get_body_mass_properties."
            )

        def _measure() -> dict[str, Any]:
            asm = _sw_type_info.flagged(self.currentModel, "IAssemblyDoc")
            pairs = [(n, c) for n, c in _component_pairs(self, asm) if c is not None]
            if not pairs:
                raise LookupError("The assembly has no components to measure.")
            by_name = dict(pairs)
            chosen = pick([n for n, _ in pairs], wanted)
            ext = _sw_type_info.flagged(self.currentModel, "IModelDoc2").Extension
            flag(self, ext, "CreateMassProperty2")
            # Every component selected: a CreateMassProperty2 keeps the last
            # SelectedItems set on the document, even from an earlier call.
            comps = [_sw_type_info.flagged(c, "IComponent2") for _, c in pairs]
            whole = measure(self, ext, comps)
            total = self._attempt(lambda: whole.Mass, default=0.0)
            rows = []
            try:
                for name in chosen:
                    comp = _sw_type_info.flagged(by_name[name], "IComponent2")
                    flag(self, comp, "GetModelDoc2", "GetPathName")
                    props = measure(self, ext, [comp])
                    rows.append(
                        row(
                            name,
                            self._attempt(lambda c=comp: c.GetPathName(), default=None),
                            material_of(self, comp),
                            self._attempt(lambda p=props: p.Mass, default=0.0),
                            self._attempt(lambda p=props: p.Volume, default=0.0),
                            self._attempt(lambda p=props: p.Density, default=None),
                            self._attempt(lambda p=props: p.CenterOfMass, default=None),
                        )
                    )
            finally:
                # Leave the kept selection on the whole assembly, or the next
                # tool that reads the mass would read the last component's.
                self._attempt(lambda: measure(self, ext, comps))
            return summarise(rows, total)

        return run_clean(self, "get_component_mass_properties", _measure)
