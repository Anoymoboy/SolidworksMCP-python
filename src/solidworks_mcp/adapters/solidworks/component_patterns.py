"""Pattern and mirror assembly components (add-component-patterns).

Measured live on SOLIDWORKS 2025
(``spikes/assembly/probe_component_pattern.py``,
``probe_mirror_component.py``; ``com-api-pitfalls.md`` #81):

* ``IFeatureManager.FeatureLinearPattern5`` in an assembly patterns the
  components selected with mark 1 along the edge selected with mark 2 (the
  other way round makes nothing). Three 40 mm blocks 60 mm apart; the
  direction follows the edge's sense, ``FlipDir1`` reverses it.
* ``FeatureCircularPattern5`` takes the same marks, the edge as the axis.
* ``IAssemblyDoc.MirrorComponents3(plane, [component], [0], ...)`` makes a
  mirrored copy (no new files) about a plane feature; a block centred at
  x = 50 mm got a copy centred at x = -50 mm. The copy is turned, so
  positions are compared by centre of mass, not by origin.
"""

from __future__ import annotations

import math
from typing import Any

#: Selection marks the assembly patterns expect.
MARK_COMPONENTS = 1
MARK_DIRECTION = 2

# ---- pure helpers ------------------------------------------------------------------


def components_request(value: Any) -> list[str]:
    """The component names.

    Raises:
        ValueError: Unless a non-empty list of names.
    """
    if not isinstance(value, (list, tuple)) or not value:
        raise ValueError("components must be a list of component names.")
    names = []
    for item in value:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("components must be a list of component names.")
        names.append(item.strip())
    return names


def edge_point(value: Any, label: str) -> list[float]:
    """A model point on an edge (mm).

    Raises:
        ValueError: Unless three numbers.
    """
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 3
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in value
        )
    ):
        raise ValueError(
            f"{label} must be a point [x, y, z] in mm on an edge of a component."
        )
    return [float(v) for v in value]


def count_request(value: Any) -> int:
    """The number of instances, the original included.

    Raises:
        ValueError: Unless a whole number from 2 to 1000.
    """
    if isinstance(value, bool) or not isinstance(value, int) or not 2 <= value <= 1000:
        raise ValueError(
            "count must be a whole number from 2 (the original and one copy)."
        )
    return value


def positive(value: Any, label: str, top: float | None = None) -> float:
    """A positive number, at most ``top``.

    Raises:
        ValueError: Otherwise.
    """
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
        or (top is not None and value > top)
    ):
        limit = f" and at most {top:g}" if top is not None else ""
        raise ValueError(f"{label} must be above 0{limit}.")
    return float(value)


def plane_name(value: Any) -> str:
    """A plane's name.

    Raises:
        ValueError: When empty.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError("plane must be a plane's name, e.g. 'Right Plane'.")
    return value.strip()


def pick(available: list[str], wanted: list[str]) -> list[str]:
    """``wanted`` matched to ``available`` (case ignored).

    Raises:
        LookupError: Naming the unknown ones and the assembly's.
    """
    folded = {n.casefold(): n for n in available}
    missing = [w for w in wanted if w.casefold() not in folded]
    if missing:
        raise LookupError(
            f"No component named {', '.join(repr(m) for m in missing)}; the "
            f"assembly has: {', '.join(available) or 'no components'}."
        )
    return [folded[w.casefold()] for w in wanted]


# ---- COM side ---------------------------------------------------------------------


def _null() -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_DISPATCH, None)


def _array(kind: str, items: list[Any]) -> Any:
    import pythoncom
    import win32com.client as win32

    code = pythoncom.VT_DISPATCH if kind == "dispatch" else pythoncom.VT_I4
    return win32.VARIANT(pythoncom.VT_ARRAY | code, list(items))


def centres(adapter: Any) -> dict[str, list[float] | None]:
    """Every top-level component's centre of mass (mm, assembly coordinates)."""
    from .com_utils import flag
    from .component_mass import measure
    from .io import _component_pairs, _sw_type_info

    asm = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    ext = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2").Extension
    flag(adapter, ext, "CreateMassProperty2")
    out: dict[str, list[float] | None] = {}
    for name, comp in _component_pairs(adapter, asm):
        if comp is None:
            continue
        props = measure(adapter, ext, [_sw_type_info.flagged(comp, "IComponent2")])
        centre = adapter._attempt(lambda p=props: list(p.CenterOfMass), default=None)
        out[name] = (
            None if not centre else [round(float(v) * 1000.0, 3) for v in centre[:3]]
        )
    return out


def last_feature(adapter: Any) -> str | None:
    """The name of the assembly's last feature."""
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    flag(adapter, model, "FeatureByPositionReverse")
    feature = adapter._attempt(lambda: model.FeatureByPositionReverse(0), default=None)
    return None if feature is None else adapter._attempt(lambda: str(feature.Name))


class SolidWorksComponentPatternsMixin:
    """Pattern and mirror components of the active assembly."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _assembly_op(self, operation: str, fn: Any) -> Any:
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import run_clean
        from .io import _doc_type
        from .simulation import _invalid

        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 2:
            return _invalid(f"{operation} needs an active assembly.")
        return run_clean(self, operation, fn)

    def _chosen(self, wanted: list[str]) -> list[tuple[str, Any]]:
        from .io import _component_pairs, _sw_type_info

        asm = _sw_type_info.flagged(self.currentModel, "IAssemblyDoc")
        pairs = [(n, c) for n, c in _component_pairs(self, asm) if c is not None]
        by_name = dict(pairs)
        return [
            (name, _sw_type_info.flagged(by_name[name], "IComponent2"))
            for name in pick([n for n, _ in pairs], wanted)
        ]

    def _pattern(
        self,
        operation: str,
        wanted: list[str],
        edge_mm: list[float],
        expected: int,
        call: Any,
    ) -> dict[str, Any]:
        from .com_utils import flag
        from .io import _sw_type_info

        chosen = self._chosen(wanted)
        before = centres(self)
        model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
        flag(self, model, "ClearSelection2")
        manager = model.SelectionManager
        flag(self, manager, "CreateSelectData")
        self._attempt(lambda: model.ClearSelection2(True))
        data = manager.CreateSelectData()
        data.Mark = MARK_COMPONENTS
        for name, comp in chosen:
            flag(self, comp, "Select4")
            if not self._attempt(
                lambda c=comp: c.Select4(True, data, False), default=False
            ):
                self._attempt(lambda: model.ClearSelection2(True))
                raise RuntimeError(f"SOLIDWORKS did not select component {name!r}.")
        ext = model.Extension
        flag(self, ext, "SelectByID2")
        x, y, z = (v / 1000.0 for v in edge_mm)
        if not self._attempt(
            lambda: ext.SelectByID2(
                "", "EDGE", x, y, z, True, MARK_DIRECTION, _null(), 0
            ),
            default=False,
        ):
            self._attempt(lambda: model.ClearSelection2(True))
            raise LookupError(
                f"The point {edge_mm} mm is on no edge: give a point on an edge of a "
                "component (list_edges on the part gives them)."
            )
        fm = _sw_type_info.flagged(model.FeatureManager, "IFeatureManager")
        flag(self, fm, "FeatureLinearPattern5", "FeatureCircularPattern5")
        made = self._attempt(lambda: call(fm), default=None)
        self._attempt(lambda: model.ClearSelection2(True))
        after = centres(self)
        added = [n for n in after if n not in before]
        if made is None or len(added) != expected:
            raise RuntimeError(
                f"SOLIDWORKS did not make the {operation.replace('_', ' ')}: "
                f"{len(added)} new component(s), {expected} expected."
            )
        return {
            "feature": last_feature(self),
            "seed": [n for n, _ in chosen],
            "added": {n: after[n] for n in added},
            "components": after,
        }

    async def pattern_components_linear(
        self,
        components: list[str],
        edge_point_mm: list[float],
        count: int,
        spacing_mm: float,
        reverse: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.pattern_components_linear``."""
        from .simulation import _invalid

        try:
            wanted = components_request(components)
            edge = edge_point(edge_point_mm, "edge_point_mm")
            number = count_request(count)
            spacing = positive(spacing_mm, "spacing_mm")
        except ValueError as exc:
            return _invalid(str(exc))

        def _linear() -> dict[str, Any]:
            return {
                "count": number,
                "spacing_mm": spacing,
                **self._pattern(
                    "linear_component_pattern",
                    wanted,
                    edge,
                    (number - 1) * len(wanted),
                    lambda fm: fm.FeatureLinearPattern5(
                        number, spacing / 1000.0, 1, 0.0, bool(reverse), False,
                        "", "", False, False, False, False, False, False, False,
                        False, False, False, 0.0, 0.0, False, False,
                    ),
                ),
            }  # fmt: skip

        return self._assembly_op("pattern_components_linear", _linear)

    async def pattern_components_circular(
        self,
        components: list[str],
        axis_edge_point_mm: list[float],
        count: int,
        angle_deg: float = 360.0,
    ) -> Any:
        """See ``SolidWorksAdapter.pattern_components_circular``."""
        from .simulation import _invalid

        try:
            wanted = components_request(components)
            edge = edge_point(axis_edge_point_mm, "axis_edge_point_mm")
            number = count_request(count)
            angle = positive(angle_deg, "angle_deg", 360.0)
        except ValueError as exc:
            return _invalid(str(exc))

        def _circular() -> dict[str, Any]:
            return {
                "count": number,
                "angle_deg": angle,
                **self._pattern(
                    "circular_component_pattern",
                    wanted,
                    edge,
                    (number - 1) * len(wanted),
                    lambda fm: fm.FeatureCircularPattern5(
                        number, math.radians(angle), False, "", False, True,
                        False, False, False, False, 0, 0.0, "", False,
                    ),
                ),
            }  # fmt: skip

        return self._assembly_op("pattern_components_circular", _circular)

    async def mirror_components(self, components: list[str], plane: str) -> Any:
        """See ``SolidWorksAdapter.mirror_components``."""
        from .simulation import _invalid

        try:
            wanted = components_request(components)
            name = plane_name(plane)
        except ValueError as exc:
            return _invalid(str(exc))

        def _mirror() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            chosen = self._chosen(wanted)
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "FeatureByName")
            feature = self._attempt(lambda: model.FeatureByName(name), default=None)
            if feature is None:
                raise LookupError(
                    f"No plane named {name!r}; use 'Front Plane', 'Top Plane', "
                    "'Right Plane' or a reference plane's name."
                )
            before = centres(self)
            asm = _sw_type_info.flagged(self.currentModel, "IAssemblyDoc")
            flag(self, asm, "MirrorComponents3")
            comps = [c for _, c in chosen]
            self._attempt(
                lambda: asm.MirrorComponents3(
                    feature, _array("dispatch", comps), _array("int", [0] * len(comps)),
                    False, _array("dispatch", []), False, None, 0, "", "", 0, False,
                    False, False,
                )
            )  # fmt: skip
            after = centres(self)
            added = [n for n in after if n not in before]
            if len(added) != len(comps):
                raise RuntimeError(
                    f"SOLIDWORKS did not mirror the components: {len(added)} new "
                    f"component(s), {len(comps)} expected."
                )
            return {
                "feature": last_feature(self),
                "plane": name,
                "seed": [n for n, _ in chosen],
                "added": {n: after[n] for n in added},
                "components": after,
            }

        return self._assembly_op("mirror_components", _mirror)
