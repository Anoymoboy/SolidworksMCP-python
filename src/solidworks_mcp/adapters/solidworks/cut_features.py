"""Revolved, swept and lofted cuts (add-cut-features).

Measured live on SOLIDWORKS 2025 (``spikes/cut_features/probe_cut_features.py``;
``com-api-pitfalls.md`` #63), each against a hand volume:

- revolved cut: the sketch (with its centreline) selected under mark 0,
  ``IFeatureManager.FeatureRevolve2`` with ``IsCut`` true;
- swept cut: the profile under mark 1 and the path under mark 4, or the path
  alone with ``CircularProfile`` and a diameter, ``InsertCutSwept5``;
- lofted cut: the profiles under mark 1 in order, ``InsertCutBlend``.

Each is built through ``part_features.build_feature``: a cut that removes
nothing is deleted and reported.
"""

from __future__ import annotations

import math
from typing import Any

from . import part_features as _pf

#: The error for a revolved cut with no sketch in the part.
NO_REVOLVE_SKETCH = (
    "There is no sketch to revolve: draw the closed profile of the material to "
    "remove and a centreline on the axis, close the sketch, then call "
    "create_cut_revolve."
)
#: The error for a swept cut with no profile sketch and no diameter.
NO_SWEEP_PROFILE = (
    "There is no profile sketch for the swept cut: draw a closed profile at the "
    "path's start, or give circular_diameter_mm."
)

# ---- pure helpers ------------------------------------------------------------------


def cut_angle(value: Any) -> float:
    """A revolve angle in degrees, more than 0 and at most 360.

    Raises:
        ValueError: For anything else.
    """
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not 0 < value <= 360
    ):
        raise ValueError("angle_deg must be more than 0 and at most 360 degrees.")
    return float(value)


def sketch_name(value: Any, label: str) -> str:
    """A sketch name, stripped.

    Raises:
        ValueError: For a blank or non-text name.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a sketch's name, e.g. 'Sketch2'.")
    return value.strip()


def sweep_inputs(
    path: Any, profile: Any, diameter_mm: Any
) -> tuple[str, str | None, float | None]:
    """The path, the profile sketch (or None) and the circle's diameter (or None).

    Raises:
        ValueError: For a bad name, a bad diameter, or both a profile and a
            diameter.
    """
    name = sketch_name(path, "path")
    if profile is not None and diameter_mm is not None:
        raise ValueError(
            "Give profile or circular_diameter_mm, not both: the circle replaces "
            "the profile sketch."
        )
    shape = None if profile is None else sketch_name(profile, "profile")
    size = (
        None
        if diameter_mm is None
        else _pf.positive(diameter_mm, "circular_diameter_mm")
    )
    if shape == name:
        raise ValueError("The profile and the path must be different sketches.")
    return name, shape, size


def loft_profiles(value: Any) -> list[str]:
    """Two or more distinct sketch names, in order.

    Raises:
        ValueError: For fewer than two, a bad name, or a repeat.
    """
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        raise ValueError(
            "profiles must list two or more closed profile sketches, in order."
        )
    names = [sketch_name(v, "each profile") for v in value]
    if len(set(names)) != len(names):
        raise ValueError("Each profile sketch may be listed once.")
    return names


#: What a swept cut can follow besides a 2D sketch (``GetTypeName2``): a 3D
#: sketch and the reference curves, e.g. a helix for a thread.
PATH_CURVE_TYPES = (
    "3DProfileFeature",
    "Helix",
    "CompositeCurve",
    "RefCurve",
    "CurveInFile",
)


def no_path(path: str, sketches: list[str], curves: list[str]) -> str:
    """The message for a swept cut's path that is not in the part."""
    return (
        f"No sketch or curve {path!r} for the swept cut's path "
        f"(sketches: {', '.join(sketches) or 'none'}; "
        f"curves: {', '.join(curves) or 'none'})."
    )


def missing(wanted: list[str], names: list[str], what: str) -> str | None:
    """The message for sketches that are not in the part, or None."""
    absent = [w for w in wanted if w not in names]
    if not absent:
        return None
    return (
        f"No sketch {', '.join(repr(a) for a in absent)} for the {what} "
        f"(sketches: {', '.join(names) or 'none'})."
    )


# ---- COM side ---------------------------------------------------------------------


class SolidWorksCutFeaturesMixin:
    """Revolved, swept and lofted cuts."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any
    _part_feature: Any

    def _cut_build(self, select: Any, call: Any, hint: str) -> dict[str, Any]:
        """Select, call, and judge the cut by the volume it removed."""
        from .com_utils import flag
        from .io import _sw_type_info

        manager = _sw_type_info.flagged(
            self.currentModel.FeatureManager, "IFeatureManager"
        )
        flag(self, manager, "FeatureRevolve2", "InsertCutSwept5", "InsertCutBlend")
        model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")

        def build(_before: dict[str, Any]) -> None:
            self._attempt(lambda: model.ClearSelection2(True))
            select()
            call(manager)
            self._attempt(lambda: model.ClearSelection2(True))

        return _pf.build_feature(self, build, hint)

    def _cut_select(self, name: str, mark: int, append: bool) -> None:
        from .features import _select_named_feature

        if not _select_named_feature(self, name, mark, append):
            raise RuntimeError(f"The sketch {name!r} could not be selected.")

    def _cut_sketches(self) -> list[str]:
        from .features import _profile_feature_names

        return list(_profile_feature_names(self))

    def _cut_curves(self) -> list[str]:
        """3D sketches and reference curves: what else a swept cut can follow."""
        from .features import _feature_names_of

        return list(_feature_names_of(self, PATH_CURVE_TYPES))

    async def create_cut_revolve(
        self,
        angle_deg: float = 360.0,
        sketch: str | None = None,
        both_directions: bool = False,
        reverse: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.create_cut_revolve``."""
        from .simulation import _invalid

        try:
            angle = cut_angle(angle_deg)
            wanted_name = None if sketch is None else sketch_name(sketch, "sketch")
        except ValueError as exc:
            return _invalid(str(exc))

        def _revolve() -> dict[str, Any]:
            names = self._cut_sketches()
            wanted = wanted_name or getattr(self, "_last_sketch_name", None)
            if wanted_name is None and wanted not in names:
                wanted = names[-1] if names else None
            if wanted is None:
                raise LookupError(NO_REVOLVE_SKETCH)
            absent = missing([wanted], names, "revolved cut")
            if absent:
                raise LookupError(absent)
            radians = math.radians(angle)
            built = self._cut_build(
                lambda: self._cut_select(wanted, 0, False),
                lambda fm: fm.FeatureRevolve2(
                    not both_directions,
                    True,
                    False,
                    True,
                    bool(reverse),
                    False,
                    0,
                    0,
                    radians,
                    radians if both_directions else 0.0,
                    False,
                    False,
                    0.0,
                    0.0,
                    0,
                    0.0,
                    0.0,
                    True,
                    False,
                    True,
                ),  # fmt: skip
                "The sketch needs a closed profile that overlaps the part and a "
                "centreline for the axis.",
            )
            return {
                "name": built["name"],
                "sketch": wanted,
                "angle_deg": angle,
                "both_directions": bool(both_directions),
                "reverse": bool(reverse),
                "change": built["change"],
            }

        return self._part_feature("create_cut_revolve", _revolve)

    async def create_cut_sweep(
        self,
        path: str,
        profile: str | None = None,
        circular_diameter_mm: float | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.create_cut_sweep``."""
        from .simulation import _invalid

        try:
            path_name, shape, size = sweep_inputs(path, profile, circular_diameter_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _sweep() -> dict[str, Any]:
            names = self._cut_sketches()
            chosen = shape
            if chosen is None and size is None:
                others = [n for n in names if n != path_name]
                chosen = others[-1] if others else None
                if chosen is None:
                    raise LookupError(NO_SWEEP_PROFILE)
            if path_name not in names:
                curves = self._cut_curves()
                if path_name not in curves:
                    raise LookupError(no_path(path_name, names, curves))
            absent = missing([chosen] if chosen else [], names, "swept cut")
            if absent:
                raise LookupError(absent)

            def select() -> None:
                if chosen:
                    self._cut_select(chosen, 1, False)
                self._cut_select(path_name, 4, chosen is not None)

            circular = size is not None
            built = self._cut_build(
                select,
                lambda fm: fm.InsertCutSwept5(
                    False,
                    False,
                    0,
                    False,
                    False,
                    0,
                    0,
                    False,
                    0.0,
                    0.0,
                    0,
                    0,
                    True,
                    True,
                    0.0,
                    True,
                    False,
                    False,
                    False,
                    circular,
                    (size or 0.0) / 1000.0,
                    0,
                ),  # fmt: skip
                "The profile must be closed and sit at the path's start, and the "
                "path must run through the part.",
            )
            return {
                "name": built["name"],
                "path": path_name,
                "profile": chosen,
                "circular_diameter_mm": size,
                "change": built["change"],
            }

        return self._part_feature("create_cut_sweep", _sweep)

    async def create_cut_loft(self, profiles: list[str]) -> Any:
        """See ``SolidWorksAdapter.create_cut_loft``."""
        from .simulation import _invalid

        try:
            wanted = loft_profiles(profiles)
        except ValueError as exc:
            return _invalid(str(exc))

        def _loft() -> dict[str, Any]:
            absent = missing(wanted, self._cut_sketches(), "lofted cut")
            if absent:
                raise LookupError(absent)

            def select() -> None:
                for index, name in enumerate(wanted):
                    self._cut_select(name, 1, index > 0)

            built = self._cut_build(
                select,
                lambda fm: fm.InsertCutBlend(
                    False, True, False, 1.0, 0, 0, False, 0.0, 0.0, 0, True, True
                ),
                "Each profile must be a closed sketch on its own plane, listed in "
                "order, and the loft must pass through the part.",
            )
            return {
                "name": built["name"],
                "profiles": wanted,
                "change": built["change"],
            }

        return self._part_feature("create_cut_loft", _loft)
