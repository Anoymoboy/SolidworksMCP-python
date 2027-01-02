"""List, edit and delete assembly mates (add-mate-editing).

Measured live on SOLIDWORKS 2025 (``spikes/assembly/probe_mates.py``;
``com-api-pitfalls.md`` #65):

- the mates are the sub-features of the ``MateGroup`` feature;
  ``GetSpecificFeature2`` gives ``IMate2`` (``Type``, ``Alignment``,
  ``Flipped``, ``MateEntity(i).ReferenceComponent``);
- a distance or angle mate's value is ``IMate2.DisplayDimension``'s
  dimension (metres or radians); ``SetSystemValue3(value, 2, None)`` and a
  rebuild move the components;
- ``Flipped = True`` and a rebuild put the component on the other side of
  a distance or angle mate; on a coincident or concentric mate it changes
  nothing (seen in a robot-arm build: "flipped False; moved nothing"), so
  those turn over through their feature definition instead:
  ``IConcentricMateFeatureData.MateAlignment`` and ``ModifyDefinition``;
- selecting the mate and ``EditDelete`` removes it, leaving the components
  where they are;
- ``SetSystemValue3(value, 1, None)`` (this configuration) or
  ``(value, 3, names)`` keeps a different value per configuration, and the
  values survive a save and reopen (pitfall #121): that is how an assembly
  keeps one pose per configuration.
"""

from __future__ import annotations

import math
from typing import Any

from .component_patterns import _null

#: ``swMateType_e`` by code.
MATE_TYPES = {
    0: "coincident",
    1: "concentric",
    2: "perpendicular",
    3: "parallel",
    4: "tangent",
    5: "distance",
    6: "angle",
    8: "symmetric",
    9: "cam",
    10: "gear",
    11: "width",
    15: "path",
    16: "lock",
    17: "screw",
    21: "slot",
    22: "hinge",
}
#: ``swMateAlign_e`` by code.
ALIGNMENTS = {0: "aligned", 1: "anti_aligned", 2: "closest"}
#: Mates flipped by turning their alignment over, with the interface of their
#: feature definition. ``IMate2.Flipped`` does nothing on these.
ALIGNMENT_FLIP = {
    "coincident": "ICoincidentMateFeatureData",
    "concentric": "IConcentricMateFeatureData",
    "parallel": "IParallelMateFeatureData",
    "tangent": "ITangentMateFeatureData",
}

# ---- pure helpers ------------------------------------------------------------------


def mate_name(value: Any) -> str:
    """A mate's name, stripped.

    Raises:
        ValueError: For a blank or non-text name.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError("name must be a mate's name, e.g. 'Distance1' (list_mates).")
    return value.strip()


def edit_request(
    distance_mm: Any, angle_deg: Any, flip: Any
) -> tuple[float | None, float | None, bool]:
    """The new distance (mm), angle (degrees) and flip.

    Raises:
        ValueError: For nothing to change, both values, or bad numbers.
    """
    from .part_features import positive

    if distance_mm is None and angle_deg is None and not flip:
        raise ValueError("Give distance_mm, angle_deg or flip: nothing to change.")
    if distance_mm is not None and angle_deg is not None:
        raise ValueError("A mate is a distance or an angle: give one, not both.")
    distance = None
    if distance_mm is not None:
        if (
            isinstance(distance_mm, bool)
            or not isinstance(distance_mm, (int, float))
            or not math.isfinite(distance_mm)
            or distance_mm < 0
        ):
            raise ValueError("distance_mm must be zero or more.")
        distance = float(distance_mm)
    angle = None if angle_deg is None else positive(angle_deg, "angle_deg")
    if angle is not None and angle > 180:
        raise ValueError("angle_deg must be at most 180 degrees.")
    return distance, angle, bool(flip)


def mate_scope(configurations: Any, flip: bool) -> tuple[str, list[str]]:
    """``(scope, names)`` for edit_mate's ``configurations``; None is every one.

    Raises:
        ValueError: For a bad value, or a flip limited to some configurations.
    """
    from .configurations import normalize_scope

    scope, names = (
        ("all", []) if configurations is None else normalize_scope(configurations)
    )
    if flip and scope != "all":
        raise ValueError(
            "flip turns the mate over in every configuration; leave "
            "configurations out to flip it."
        )
    return scope, names


def limit_request(
    mate_type: str, distance_mm: float, angle_deg: float, limits: Any
) -> tuple[float, float] | None:
    """A limit mate's ``(min, max)`` in metres or radians, or None.

    ``limits`` is ``[min, max]`` in mm (distance) or degrees (angle); the
    mate's own value must lie between them.

    Raises:
        ValueError: For limits on another mate type or bad bounds.
    """
    if limits is None:
        return None
    if mate_type not in ("distance", "angle"):
        raise ValueError(
            "Limits (min/max) are for a distance or angle mate only, "
            f"not {_a(mate_type)} mate."
        )
    unit = "mm" if mate_type == "distance" else "degrees"
    try:
        low, high = (float(v) for v in limits)
    except (TypeError, ValueError):
        raise ValueError(f"Give both the minimum and the maximum, in {unit}.") from None
    nominal = float(distance_mm if mate_type == "distance" else angle_deg)
    if not all(math.isfinite(v) for v in (low, high)) or low < 0 or low >= high:
        raise ValueError(
            f"The minimum must be zero or more and below the maximum ({unit})."
        )
    if mate_type == "angle" and high > 180:
        raise ValueError("The maximum angle must be at most 180 degrees.")
    if not low <= nominal <= high:
        raise ValueError(
            f"The mate's {mate_type} ({nominal:g} {unit}) must lie between the "
            f"minimum ({low:g}) and the maximum ({high:g})."
        )
    if mate_type == "distance":
        return low / 1000.0, high / 1000.0
    return math.radians(low), math.radians(high)


def limits_of(kind: str, value: Any, low: Any, high: Any) -> dict[str, float] | None:
    """A limit mate's ``{"min", "max"}`` in mm or degrees, or None.

    SOLIDWORKS reports a limit as an offset from the mate's value
    (``IMate2.MinimumVariation`` / ``MaximumVariation``).
    """
    if kind not in ("distance", "angle") or value is None:
        return None
    if low is None or high is None or (not low and not high):
        return None
    scale = 1000.0 if kind == "distance" else 180.0 / math.pi
    return {
        "min": round((value + low) * scale, 6) + 0.0,
        "max": round((value + high) * scale, 6) + 0.0,
    }


def describe(raw: dict[str, Any]) -> dict[str, Any]:
    """A mate as the tools report it, from what was read."""
    kind = MATE_TYPES.get(raw.get("type"), f"type {raw.get('type')}")
    value = raw.get("value")
    return {
        "name": raw.get("name"),
        "type": kind,
        "alignment": ALIGNMENTS.get(raw.get("alignment"), raw.get("alignment")),
        "flipped": raw.get("flipped"),
        "components": raw.get("components") or [],
        "distance_mm": round(value * 1000.0, 6)
        if kind == "distance" and value is not None
        else None,
        "angle_deg": round(math.degrees(value), 6)
        if kind == "angle" and value is not None
        else None,
        "limits": limits_of(kind, value, raw.get("min_var"), raw.get("max_var")),
        "suppressed": raw.get("suppressed"),
    }


def unknown_mate(name: str, names: list[str]) -> str:
    """The message for a mate the assembly does not have."""
    return (
        f"No mate named {name!r} in the assembly; it has: "
        f"{', '.join(names) or 'none'}. Use list_mates."
    )


def _a(word: str) -> str:
    return f"{'an' if word[:1] in 'aeiou' else 'a'} {word}"


def wrong_kind(name: str, kind: str, wanted: str) -> str:
    """The message for a value the mate does not take."""
    value = "distance_mm" if wanted == "distance" else "angle_deg"
    return f"{name!r} is {_a(kind)} mate: only {_a(wanted)} mate takes {value}."


def moved(before: dict[str, Any], after: dict[str, Any]) -> list[str]:
    """Components whose placement changed."""
    return sorted(n for n, m in after.items() if n in before and before[n] != m)


# ---- COM side ---------------------------------------------------------------------


def _suppressed(flags: Any) -> bool | None:
    if isinstance(flags, (list, tuple)):
        return any(bool(f) for f in flags) if flags else None
    return None if flags is None else bool(flags)


def not_flipped(name: str, kind: str) -> str:
    """Why a flip left the mate as it was."""
    return (
        f"SOLIDWORKS did not flip mate {name!r}: {_a(kind)} mate's flip changed "
        "neither its alignment nor its side."
    )


def set_alignment(adapter: Any, feature: Any, kind: str, alignment: int) -> None:
    """Set a coincident, concentric, parallel or tangent mate's alignment.

    Args:
        adapter: The connected adapter.
        feature: The mate's feature.
        kind: Its type name, a key of ``ALIGNMENT_FLIP``.
        alignment: ``swMateAlign_e``: 0 aligned, 1 anti-aligned.

    Raises:
        RuntimeError: SOLIDWORKS gave no definition or refused the change.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    data = _sw_type_info.flagged(
        adapter._attempt(lambda: feature.GetDefinition(), default=None),
        ALIGNMENT_FLIP[kind],
    )
    if data is None:
        raise RuntimeError("SOLIDWORKS gave no definition for the mate.")
    data.MateAlignment = alignment
    flag(adapter, feature, "ModifyDefinition")
    model = adapter.currentModel
    # The component argument is an IComponent2: None marshals as VT_NULL,
    # which is a type mismatch; send a null dispatch (pitfall #11).
    try:
        done = feature.ModifyDefinition(data, model, _null())
    except Exception as exc:  # noqa: BLE001 - reported in the error
        raise RuntimeError(
            f"SOLIDWORKS refused the mate's new alignment: {exc}"
        ) from exc
    if not done:
        raise RuntimeError("SOLIDWORKS refused the mate's new alignment.")


def mate_features(adapter: Any) -> list[Any]:
    """The mate features of the active assembly, in tree order."""
    from .com_utils import flag
    from .io import _sw_type_info

    model = adapter.currentModel
    flag(adapter, model, "FirstFeature")
    feature = adapter._attempt(lambda: model.FirstFeature(), default=None)
    while feature is not None:
        feature = _sw_type_info.flagged(feature, "IFeature")
        flag(adapter, feature, "GetTypeName2", "GetNextFeature", "GetFirstSubFeature")
        if adapter._attempt(lambda f=feature: f.GetTypeName2(), default="") == (
            "MateGroup"
        ):
            found = []
            sub = adapter._attempt(
                lambda f=feature: f.GetFirstSubFeature(), default=None
            )
            while sub is not None:
                sub = _sw_type_info.flagged(sub, "IFeature")
                flag(
                    adapter,
                    sub,
                    "GetNextSubFeature",
                    "GetSpecificFeature2",
                    "IsSuppressed2",
                    "Select2",
                )
                found.append(sub)
                sub = adapter._attempt(
                    lambda s=sub: s.GetNextSubFeature(), default=None
                )
            return found
        feature = adapter._attempt(lambda f=feature: f.GetNextFeature(), default=None)
    return []


def newest_mate_name(adapter: Any) -> str | None:
    """The name of the mate added last: the last one in the mate group."""
    features = mate_features(adapter)
    name = adapter._attempt(lambda: features[-1].Name, default=None)
    return str(name) if name else None


def _mate(adapter: Any, feature: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    mate = _sw_type_info.flagged(
        adapter._attempt(lambda: feature.GetSpecificFeature2(), default=None), "IMate2"
    )
    flag(adapter, mate, "GetMateEntityCount", "MateEntity")
    return mate


def dimension(adapter: Any, mate: Any) -> Any:
    """The mate's dimension (a distance or an angle), or None."""
    from .com_utils import flag
    from .io import _sw_type_info

    display = adapter._attempt(lambda: mate.DisplayDimension, default=None)
    if display is None:
        return None
    display = _sw_type_info.flagged(display, "IDisplayDimension")
    flag(adapter, display, "GetDimension2")
    found = adapter._attempt(lambda: display.GetDimension2(0), default=None)
    if found is None:
        return None
    found = _sw_type_info.flagged(found, "IDimension")
    flag(adapter, found, "SetSystemValue3")
    return found


def read(adapter: Any, feature: Any) -> dict[str, Any]:
    """One mate, described."""
    attempt = adapter._attempt
    mate = _mate(adapter, feature)
    count = attempt(lambda: int(mate.GetMateEntityCount()), default=0) or 0
    components = []
    for i in range(count):
        entity = attempt(lambda i=i: mate.MateEntity(i), default=None)
        component = attempt(lambda e=entity: e.ReferenceComponent, default=None)
        name = attempt(lambda c=component: c.Name2, default=None)
        if name:
            components.append(str(name))
    dim = dimension(adapter, mate)
    return describe(
        {
            "name": attempt(lambda: str(feature.Name), default=None),
            "type": attempt(lambda: int(mate.Type), default=None),
            "alignment": attempt(lambda: int(mate.Alignment), default=None),
            "flipped": attempt(lambda: bool(mate.Flipped), default=None),
            "components": components,
            "value": None
            if dim is None
            else attempt(lambda: float(dim.SystemValue), default=None),
            "min_var": attempt(lambda: float(mate.MinimumVariation), default=None),
            "max_var": attempt(lambda: float(mate.MaximumVariation), default=None),
            "suppressed": _suppressed(
                attempt(lambda: feature.IsSuppressed2(1, None), default=None)
            ),
        }
    )


def _listing(adapter: Any) -> dict[str, Any]:
    mates = [read(adapter, f) for f in mate_features(adapter)]
    return {"mates": mates, "count": len(mates)}


def scoped_mate(
    adapter: Any, operation: str, subassembly: str | None, action: Any
) -> dict[str, Any]:
    """Run the normal mate code with the child as the active document.

    Keep user windows open. Never close a failed edit that might be unsaved.
    """
    from .configurations import active_config
    from .io import _byref_int, _find_components, _sw_type_info

    if subassembly is None:
        return action()
    top = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2", "IAssemblyDoc")
    component = _find_components(adapter, top, [subassembly])[subassembly]
    path = component.GetPathName()
    if not path or not path.lower().endswith(".sldasm"):
        raise ValueError(f"Expected a saved subassembly for {subassembly!r}.")
    app = adapter.swApp
    # By path: a part and an assembly can share a title (COM pitfall #140).
    title = top.GetTitle()
    top_name = top.GetPathName() or title
    config = component.ReferencedConfiguration
    child = _sw_type_info.flagged(component.GetModelDoc2(), "IModelDoc2")
    visible = bool(child and child.Visible)
    writing = operation != "list_mates"
    try:
        if not visible:
            child = _sw_type_info.flagged(
                app.OpenDoc6(path, 2, 1, "", _byref_int(), _byref_int()), "IModelDoc2"
            )
        if not child:
            raise RuntimeError(f"Could not open {path}.")
        active = _sw_type_info.flagged(
            app.ActivateDoc3(path, False, 0, _byref_int()),
            "IModelDoc2",
            "IAssemblyDoc",
        )
        if not active or active.GetPathName().casefold() != path.casefold():
            raise RuntimeError(f"Could not activate {path}.")
        adapter.currentModel = active
        if config and config != active_config(adapter):
            raise RuntimeError(f"Activate configuration {config!r} in {path} first.")
        adding = operation == "add_mate"
        before = {m["name"] for m in _listing(adapter)["mates"]} if adding else set()
        result = action()
        if writing:
            errors = _byref_int()
            saved = active.Save3(1, errors, _byref_int())
            dirty = adapter._attempt(lambda: active.GetSaveFlag()) is True
            if not saved or errors.value or dirty:
                raise RuntimeError(
                    f"Could not save {path} (Save3 error {errors.value}). The edit may be unsaved."
                )
        if adding:
            new = [m for m in _listing(adapter)["mates"] if m["name"] not in before]
            if len(new) != 1:
                raise RuntimeError(f"Saved {path} but could not identify the new mate.")
            result.update(name=new[0]["name"], readback=new[0])
        if not visible:
            app.CloseDoc(path)
        return {**result, "subassembly": subassembly, "mated_in": path}
    except Exception as exc:
        raise RuntimeError(
            f"Subassembly operation failed for {subassembly}: {exc}"
        ) from exc
    finally:
        adapter.currentModel = top
        restored = _sw_type_info.flagged(
            app.ActivateDoc3(top_name, False, 0, _byref_int()), "IModelDoc2"
        )
        if not restored or (restored.GetPathName() or restored.GetTitle()) != top_name:
            raise RuntimeError(f"Subassembly operation failed to restore {title}.")
        if writing and not top.EditRebuild3():
            raise RuntimeError(
                f"Subassembly operation failed to rebuild {title}. Check the child before retrying."
            )


class SolidWorksMatesMixin:
    """List, edit and delete the mates of the active assembly."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _mate_op(self, operation: str, fn: Any) -> Any:
        from ..base import AdapterResult, AdapterResultStatus
        from .io import _doc_type

        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 2:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} requires an active assembly document.",
            )
        return self._handle_com_operation(operation, fn)

    def _find_mate(self, name: str) -> tuple[Any, list[Any]]:
        features = mate_features(self)
        names = [str(self._attempt(lambda f=f: f.Name, default="")) for f in features]
        for feature, found in zip(features, names, strict=True):
            if found.casefold() == name.casefold():
                return feature, features
        raise LookupError(unknown_mate(name, names))

    def _positions(self) -> dict[str, Any]:
        from .io import _component_transforms, _sw_type_info

        return _component_transforms(
            self, _sw_type_info.flagged(self.currentModel, "IAssemblyDoc")
        )

    def _rebuild(self) -> bool:
        from .com_utils import flag

        flag(self, self.currentModel, "EditRebuild3")
        return bool(
            self._attempt(lambda: self.currentModel.EditRebuild3(), default=False)
        )

    async def measure_clearance(
        self, component_a: str, component_b: str | list[str]
    ) -> Any:
        """Find the nearest component and the two closest points in mm."""
        from .clearance import measure

        return await measure(self, component_a, component_b)

    async def sweep_mate(
        self,
        name: str,
        start: float,
        end: float,
        steps: int,
        components: list[str] | None = None,
        clearance_pairs: list[tuple[str, str]] | None = None,
        count_contact: bool = True,
    ) -> Any:
        """Sample a mate in mm or degrees, then restore its value."""
        from .clearance import sweep

        return await sweep(
            self, name, start, end, steps, components, clearance_pairs, count_contact
        )

    async def list_mates(self, subassembly: str | None = None) -> Any:
        """See ``SolidWorksAdapter.list_mates``."""

        def _list() -> dict[str, Any]:
            return scoped_mate(self, "list_mates", subassembly, lambda: _listing(self))

        return self._mate_op("list_mates", _list)

    def _mate_values(self, name: str, configs: list[str]) -> dict[str, Any]:
        """The mate's distance (mm) or angle (degrees) in each configuration.

        Each configuration is shown in turn (the mate is found again after
        every switch), then the active one again.
        """
        from .configurations import active_config, show

        active = active_config(self)
        values: dict[str, Any] = {}
        try:
            for config in sorted(configs, key=lambda c: c != active):
                if config != active:
                    show(self, config)
                feature, _ = self._find_mate(name)
                mate = read(self, feature)
                values[config] = (
                    mate["distance_mm"]
                    if mate["distance_mm"] is not None
                    else mate["angle_deg"]
                )
        finally:
            if active and active_config(self) != active:
                show(self, active)
        return {c: values[c] for c in configs}

    async def edit_mate(
        self,
        name: str,
        distance_mm: float | None = None,
        angle_deg: float | None = None,
        flip: bool = False,
        configurations: Any = None,
    ) -> Any:
        """See ``SolidWorksAdapter.edit_mate``."""
        from .simulation import _invalid

        try:
            wanted = mate_name(name)
            distance, angle, flipping = edit_request(distance_mm, angle_deg, flip)
            scope, asked = mate_scope(configurations, flipping)
        except ValueError as exc:
            return _invalid(str(exc))

        def _edit() -> dict[str, Any]:
            from .configurations import (
                SCOPE_CODES,
                _names_variant,
                active_config,
                config_names,
                not_set_message,
                resolve_names,
            )

            feature, _ = self._find_mate(wanted)
            current = read(self, feature)
            kind = current["type"]
            if distance is not None and kind != "distance":
                raise ValueError(wrong_kind(current["name"], kind, "distance"))
            if angle is not None and kind != "angle":
                raise ValueError(wrong_kind(current["name"], kind, "angle"))
            active = active_config(self)
            targets = {
                "this": [active] if active else [],
                "all": [],
                "named": resolve_names(asked, config_names(self))
                if scope == "named"
                else [],
            }[scope]
            # A value kept per configuration is put back per configuration.
            old_values = (
                self._mate_values(current["name"], targets) if scope == "named" else {}
            )
            feature, _ = self._find_mate(wanted)
            mate = _mate(self, feature)
            before = self._positions()
            new_value = (
                distance / 1000.0
                if distance is not None
                else (math.radians(angle) if angle is not None else None)
            )
            dim = dimension(self, mate) if new_value is not None else None
            old_value = (
                None
                if dim is None
                else self._attempt(lambda: float(dim.SystemValue), default=None)
            )
            code = SCOPE_CODES[scope]
            names = _names_variant(targets) if scope == "named" else None
            status: Any = 0
            if new_value is not None:
                if dim is None:
                    raise RuntimeError(
                        f"SOLIDWORKS gave no dimension for mate {current['name']!r}."
                    )
                status = self._attempt(
                    lambda: dim.SetSystemValue3(new_value, code, names)
                )
            refused = status is None or int(status) != 0
            by_alignment = flipping and kind in ALIGNMENT_FLIP
            old_alignment = 1 if current["alignment"] == "anti_aligned" else 0
            if by_alignment:
                set_alignment(self, feature, kind, 1 - old_alignment)
            elif flipping:
                self._attempt(lambda: setattr(mate, "Flipped", not current["flipped"]))
            problem = None
            after: dict[str, Any] = {}
            if not self._rebuild():
                problem = (
                    f"The assembly could not be rebuilt with mate {current['name']!r} "
                    "changed (the other mates may not allow it), so it was put back."
                )
            else:
                after = read(self, feature)
                if new_value is not None and scope == "all":
                    asked_for: Any
                    field, unit, asked_for = (
                        ("distance_mm", "mm", distance)
                        if distance is not None
                        else ("angle_deg", "deg", angle)
                    )
                    got = after[field]
                    if refused or got is None or abs(got - asked_for) > 1e-6:
                        # Still the old value: putting it back would only copy
                        # it over the other configurations' values.
                        refused = refused or got == current[field]
                        problem = (
                            not_set_message(
                                self,
                                f"D1@{current['name']}",
                                asked_for,
                                unit,
                                f"{got} {unit} in the active configuration",
                            )
                            + f" SOLIDWORKS answered status {status}; the mate was "
                            "left as it was."
                        )
            if problem:
                if dim is not None and old_values:
                    kept = {c: v for c, v in old_values.items() if v is not None}
                    for config, old in kept.items():
                        back = old / 1000.0 if kind == "distance" else math.radians(old)
                        self._attempt(
                            lambda b=back, c=config: dim.SetSystemValue3(
                                b, 3, _names_variant([c])
                            )
                        )
                elif dim is not None and old_value is not None and not refused:
                    self._attempt(lambda: dim.SetSystemValue3(old_value, code, None))
                if by_alignment:
                    self._attempt(
                        lambda: set_alignment(self, feature, kind, old_alignment)
                    )
                elif flipping:
                    self._attempt(lambda: setattr(mate, "Flipped", current["flipped"]))
                self._rebuild()
                raise RuntimeError(problem)
            if flipping and (after["alignment"], after["flipped"]) == (
                current["alignment"],
                current["flipped"],
            ):
                raise RuntimeError(not_flipped(current["name"], kind))
            reply = {
                "mate": after,
                "before": current,
                "moved_components": moved(before, self._positions()),
                "scope": scope,
                "active": active,
            }
            if new_value is not None and scope != "all":
                asked_value = distance if distance is not None else angle
                values = self._mate_values(current["name"], targets)
                wrong = {
                    c: v
                    for c, v in values.items()
                    if v is None or abs(v - asked_value) > 1e-6
                }
                if wrong:
                    shown = ", ".join(f"{c}: {v}" for c, v in wrong.items())
                    raise RuntimeError(
                        f"{current['name']} was set to {asked_value} but reads "
                        f"back {shown}."
                    )
                reply["values"] = values
            return reply

        return self._mate_op("edit_mate", _edit)

    async def delete_mate(self, name: str, subassembly: str | None = None) -> Any:
        """See ``SolidWorksAdapter.delete_mate``."""
        from .simulation import _invalid

        try:
            wanted = mate_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _delete() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            feature, _ = self._find_mate(wanted)
            found = str(self._attempt(lambda: feature.Name, default=wanted))
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "ClearSelection2", "EditDelete")
            self._attempt(lambda: model.ClearSelection2(True))
            if not self._attempt(lambda: feature.Select2(False, 0), default=False):
                raise RuntimeError(f"SOLIDWORKS did not select mate {found!r}.")
            self._attempt(lambda: model.EditDelete())
            self._attempt(lambda: model.ClearSelection2(True))
            left = [read(self, f) for f in mate_features(self)]
            if any(m["name"] == found for m in left):
                raise RuntimeError(f"SOLIDWORKS did not delete mate {found!r}.")
            return {"deleted": found, "mates": left, "count": len(left)}

        return self._mate_op(
            "delete_mate",
            lambda: scoped_mate(self, "delete_mate", subassembly, _delete),
        )
