"""Cut a mold part in the context of its assembly."""

from __future__ import annotations

import math
from typing import Any

from .component_patterns import _null, components_request, pick

SCALE_TYPES = {
    "centroid": 0,
    "component_origin": 1,
    "mold_origin": 2,
    "coordinate_system": 3,
}


def cavity_request(
    mold: str, cores: list[str], scale: float, about: str
) -> tuple[str, list[str]]:
    """Validate the request before changing selection or entering part edit mode."""
    if not isinstance(mold, str) or not mold.strip():
        raise ValueError("mold_component must name a component.")
    mold = mold.strip()
    names = components_request(cores)
    if mold.casefold() in {name.casefold() for name in names}:
        raise ValueError("mold_component cannot be in core_components.")
    if (
        isinstance(scale, bool)
        or not isinstance(scale, (int, float))
        or not math.isfinite(scale)
        or scale <= -100
    ):
        raise ValueError("scale_percent must be finite and greater than -100.")
    if about not in SCALE_TYPES:
        raise ValueError(
            "scale_about must be centroid, component_origin, mold_origin or coordinate_system."
        )
    return mold, names


def _volume(adapter: Any, part: Any) -> float:
    from .com_utils import flag

    part.ClearSelection2(True)
    ext = part.Extension
    flag(adapter, ext, "CreateMassProperty")
    volume = float(ext.CreateMassProperty().Volume) * 1e9
    if not math.isfinite(volume) or volume <= 0:
        raise RuntimeError("Cannot measure the mold part volume.")
    return volume


def _cut(
    adapter: Any, mold: str, cores: list[str], scale: float, about: str
) -> dict[str, Any]:
    from .com_utils import flag
    from .io import _byref_int, _component_pairs, _doc_type, _sw_type_info

    if _doc_type(adapter) != 2:
        raise ValueError("create_mold_cavity needs an active assembly document.")
    asm = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    flag(
        adapter,
        asm,
        "GetTitle",
        "ClearSelection2",
        "EditPart2",
        "InsertCavity4",
        "EditAssembly",
        "ForceRebuild3",
    )
    components = {n: c for n, c in _component_pairs(adapter, asm) if c is not None}
    mold, *cores = pick(list(components), [mold, *cores])
    component = _sw_type_info.flagged(components[mold], "IComponent2")
    part = component.GetModelDoc2()
    flag(adapter, part, "GetType", "ClearSelection2", "FeatureByPositionReverse")
    if part is None or part.GetType() != 1:
        raise ValueError(f"Mold component {mold!r} must be a resolved part.")
    previous = part.FeatureByPositionReverse(0)
    old_name = previous.Name if previous is not None else None
    before = _volume(adapter, part)
    title = asm.GetTitle()
    if title.lower().endswith(".sldasm"):
        title = title[:-7]
    ext = asm.Extension
    flag(adapter, ext, "SelectByID2")

    def select(name: str, append: bool) -> None:
        if not ext.SelectByID2(
            f"{name}@{title}", "COMPONENT", 0, 0, 0, append, 0, _null(), 0
        ):
            raise RuntimeError(f"SOLIDWORKS did not select component {name!r}.")

    try:
        select(mold, False)
        status = asm.EditPart2(True, False, _byref_int())
        if status != 0:
            raise RuntimeError(
                f"Cannot edit mold component {mold!r} (EditPart2 returned {status})."
            )
        asm.ClearSelection2(True)
        for index, name in enumerate(cores):
            select(name, index > 0)
        # InsertCavity4 is void. Check the part after returning to the assembly.
        asm.InsertCavity4(scale, scale, scale, True, SCALE_TYPES[about], -1)
    finally:
        asm.EditAssembly()
        asm.ForceRebuild3(True)

    feature = part.FeatureByPositionReverse(0)
    flag(adapter, feature, "GetTypeName2")
    if (
        feature is None
        or feature.GetTypeName2() != "Cavity"
        or feature.Name == old_name
    ):
        raise RuntimeError(f"No new Cavity feature appeared in {mold!r}.")
    after = _volume(adapter, part)
    if after >= before:
        raise RuntimeError(f"Cavity {feature.Name!r} did not reduce the mold volume.")
    return {
        "feature": feature.Name,
        "mold_component": mold,
        "core_components": cores,
        "volume_before_mm3": before,
        "volume_after_mm3": after,
        "removed_mm3": before - after,
    }


class SolidWorksMoldCavityMixin:
    """Create an in-context Cavity feature in a mold part."""

    async def create_mold_cavity(
        self,
        mold_component: str,
        core_components: list[str],
        scale_percent: float = 0,
        scale_about: str = "centroid",
    ) -> Any:
        """See SolidWorksAdapter.create_mold_cavity."""
        from .com_utils import run_clean
        from .simulation import _invalid

        try:
            mold, cores = cavity_request(
                mold_component, core_components, scale_percent, scale_about
            )
        except ValueError as exc:
            return _invalid(str(exc))
        return run_clean(
            self,
            "create_mold_cavity",
            lambda: _cut(self, mold, cores, scale_percent, scale_about),
        )
