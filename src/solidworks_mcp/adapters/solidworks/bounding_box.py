"""A bounding box reference feature (add-bounding-box).

Measured live on SOLIDWORKS 2025 (``spikes/references/probe_bounding_box.py``;
``com-api-pitfalls.md`` #100): ``IFeatureManager.InsertGlobalBoundingBox(
type, hidden, surfaces, status)`` needs a by-reference long for ``status``
(a plain 0 is a type mismatch). Type 1 is the best fit; type 0 fits to the
plane selected first (status 1 and no feature without one; type 2 the
same). It makes "Bounding Box" (``BoundingBoxProfileFeat``) and writes
"Total Bounding Box Length", "Width", "Thickness" and "Volume" into the
active configuration's custom properties, linked to the feature, so they
read back through ``Get4``. A 40 x 10 x 5 mm bar turned 30 degrees on Front
read 40 x 10 x 5 (2000 mm^3) best fit and 39.64 x 28.66 x 5 (5680.61) to
Top Plane. A part holds one: a second insert returns None.
"""

from __future__ import annotations

from typing import Any

#: ``swGlobalBoundingBoxFitOptions_e``.
CUSTOM_PLANE, BEST_FIT = 0, 1
FEATURE_TYPE = "BoundingBoxProfileFeat"
#: The configuration properties the feature writes, and the reply's keys.
PROPERTIES = {
    "Total Bounding Box Length": "length_mm",
    "Total Bounding Box Width": "width_mm",
    "Total Bounding Box Thickness": "thickness_mm",
    "Total Bounding Box Volume": "volume_mm3",
}
_SHORT_PLANES = {"top": "Top Plane", "front": "Front Plane", "right": "Right Plane"}

# ---- pure helpers ------------------------------------------------------------------


def plane_request(plane: Any) -> str | None:
    """The plane to fit to, ``None`` for the best fit.

    "Top", "Front" and "Right" (any case) name the standard planes.

    Raises:
        ValueError: For a blank or non-text plane.
    """
    if plane is None:
        return None
    if not isinstance(plane, str) or not plane.strip():
        raise ValueError(
            "The bounding box plane is a plane's name, e.g. 'Top Plane', or "
            "left out for the best fit."
        )
    text = plane.strip()
    return _SHORT_PLANES.get(text.casefold(), text)


def number(text: Any) -> float | None:
    """A resolved property value as a number, ``None`` when it is not one."""
    try:
        return float(str(text).replace(",", "").strip())
    except (TypeError, ValueError):
        return None


def sizes(resolved: dict[str, Any]) -> dict[str, float | None]:
    """The reply's sizes from the resolved configuration properties."""
    return {key: number(resolved.get(name)) for name, key in PROPERTIES.items()}


# ---- COM side ---------------------------------------------------------------------


def _existing(adapter: Any) -> str | None:
    """The name of the part's bounding box feature, if it has one."""
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    flag(adapter, model, "FirstFeature")
    feature = adapter._attempt(lambda: model.FirstFeature(), default=None)
    while feature is not None:
        current = _sw_type_info.flagged(feature, "IFeature")
        flag(adapter, current, "GetTypeName2", "GetNextFeature")
        if adapter._attempt(lambda c=current: c.GetTypeName2()) == FEATURE_TYPE:
            return str(adapter._attempt(lambda c=current: c.Name, default="") or "")
        feature = adapter._attempt(lambda c=current: c.GetNextFeature(), default=None)
    return None


def _read_sizes(adapter: Any) -> dict[str, float | None]:
    from .com_utils import flag
    from .documentation import _read_custom_property
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    config = adapter._attempt(
        lambda: model.ConfigurationManager.ActiveConfiguration.Name, default=""
    )
    manager = model.Extension.CustomPropertyManager(config or "")
    flag(adapter, manager, "Get6", "Get4", "Get")
    resolved = {
        name: _read_custom_property(adapter, manager, name)[1] for name in PROPERTIES
    }
    return sizes(resolved)


class SolidWorksBoundingBoxMixin:
    """Add a bounding box reference feature to the active part."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def add_bounding_box(
        self,
        plane: str | None = None,
        include_hidden_bodies: bool = False,
        include_surfaces: bool = False,
    ) -> Any:
        """See ``SolidWorksAdapter.add_bounding_box``."""
        from .com_utils import flag, run_clean
        from .simulation import _invalid, _part_problem

        try:
            fit_plane = plane_request(plane)
        except ValueError as exc:
            return _invalid(str(exc))
        failure = _part_problem(self, "add_bounding_box")
        if failure:
            return failure

        def _add() -> dict[str, Any]:
            from .io import _byref_int, _sw_type_info
            from .part_features import _select_plane

            held = _existing(self)
            if held:
                raise ValueError(
                    f"The part already has a bounding box ({held}); delete it "
                    "with delete_feature to fit a new one."
                )
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "ClearSelection2", "ForceRebuild3")
            manager = _sw_type_info.flagged(model.FeatureManager, "IFeatureManager")
            flag(self, manager, "InsertGlobalBoundingBox")
            self._attempt(lambda: model.ClearSelection2(True))
            if fit_plane:
                _select_plane(self, fit_plane, 0, False)
            status = _byref_int()
            made = manager.InsertGlobalBoundingBox(
                CUSTOM_PLANE if fit_plane else BEST_FIT,
                bool(include_hidden_bodies),
                bool(include_surfaces),
                status,
            )
            feature = made[0] if isinstance(made, tuple) else made
            self._attempt(lambda: model.ClearSelection2(True))
            if feature is None:
                code = getattr(status, "value", status)
                raise RuntimeError(
                    f"SOLIDWORKS did not add the bounding box (status {code}); "
                    "the part needs a solid body"
                    + (f" and {fit_plane} must be a plane." if fit_plane else ".")
                )
            self._attempt(lambda: model.ForceRebuild3(True))
            name = str(self._attempt(lambda: feature.Name, default="") or "")
            measured = _read_sizes(self)
            if any(value is None for value in measured.values()):
                raise RuntimeError(
                    f"SOLIDWORKS added {name or 'the bounding box'} but its size "
                    f"did not read back: {measured}."
                )
            return {
                "name": name,
                "fit": fit_plane or "best_fit",
                "include_hidden_bodies": bool(include_hidden_bodies),
                "include_surfaces": bool(include_surfaces),
                **measured,
            }

        return run_clean(self, "add_bounding_box", _add)
