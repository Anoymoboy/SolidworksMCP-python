"""Exploded views of an assembly (add-exploded-views).

Measured live on SOLIDWORKS 2025 (``spikes/assembly/probe_explode.py``;
``com-api-pitfalls.md`` #71):

- ``IConfiguration.AddExplodeStep2`` needs an exploded view first.
  ``IAssemblyDoc.CreateExplodedView`` makes one, and also an automatic step
  ("Chain1") that moves parts; it is deleted right away.
- The components go under selection mark 1 and an assembly plane under mark
  2; ``ExplDirIndex`` 2 is the plane's normal: Right Plane +x, Top Plane +y,
  Front Plane +z, ``ReverseDir`` for the other way.
- ``IExplodeStep`` gives the name, components, distance and a transform
  whose translation is the step's move. Component ``Transform2`` follows
  the exploded view, which ``ShowExploded2(show, view_name)`` turns on and
  off (an empty name returns False).
- ``IAssemblyDoc.AutoExplode()`` (``probe_derived_display_explode.py``,
  #97) on two mated boxes returned True, added one step ("Chain1") and
  moved one box 33.2 mm along z; the step itself reads a zero distance, so
  the move is read from the components' ``Transform2``.
- Views per configuration (``probe_explode_configurations.py``, #103): each
  configuration has its own exploded views (``GetExplodedViewNames2(config)``)
  and may hold several; ``CreateExplodedView`` adds one to the active
  configuration and makes it current. The configuration's steps are the
  current view's; ``ShowExploded2(True, name)`` switches it, but only for a
  view of the active configuration. Nothing reads which view is current, so
  the adapter remembers the one it last made or showed.
"""

from __future__ import annotations

import math
from typing import Any

#: Axis to (assembly plane whose normal it is, reverse).
AXES = {
    "x": ("Right Plane", False),
    "-x": ("Right Plane", True),
    "y": ("Top Plane", False),
    "-y": ("Top Plane", True),
    "z": ("Front Plane", False),
    "-z": ("Front Plane", True),
}
#: ``ExplDirIndex`` for a plane's normal.
NORMAL_INDEX = 2
#: How far a component may land from where the step should put it (mm).
MOVE_TOLERANCE_MM = 0.01

# ---- pure helpers ------------------------------------------------------------------


def step_request(components: Any, axis: Any, distance_mm: Any) -> dict[str, Any]:
    """The checked step: component names, axis and distance.

    Raises:
        ValueError: For no components, a bad axis or a bad distance.
    """
    if not isinstance(components, (list, tuple)) or not components:
        raise ValueError(
            "components must list instance names, e.g. ['bracket-1'] (list_components)."
        )
    names = []
    for item in components:
        if not isinstance(item, str) or not item.strip():
            raise ValueError("Each component must be an instance name.")
        names.append(item.strip())
    word = str(axis or "").strip().casefold().replace("+", "")
    if word not in AXES:
        raise ValueError("axis must be one of: x, y, z, -x, -y, -z.")
    if (
        isinstance(distance_mm, bool)
        or not isinstance(distance_mm, (int, float))
        or not math.isfinite(distance_mm)
        or distance_mm <= 0
    ):
        raise ValueError("distance_mm must be a positive number.")
    return {"components": names, "axis": word, "distance_mm": float(distance_mm)}


def expected_move(axis: str, distance_mm: float) -> list[float]:
    """The move (mm) a step along ``axis`` should make."""
    index = "xyz".index(axis[-1])
    move = [0.0, 0.0, 0.0]
    move[index] = -distance_mm if axis.startswith("-") else distance_mm
    return move


def origin_mm(matrix: Any) -> list[float] | None:
    """A ``Transform2`` matrix's translation in mm."""
    if not matrix or len(matrix) < 12:
        return None
    return [round(float(v) * 1000.0, 4) for v in matrix[9:12]]


def moves(
    before: dict[str, Any], after: dict[str, Any], names: list[str]
) -> dict[str, list[float] | None]:
    """How far each named component's origin moved (mm)."""
    out: dict[str, list[float] | None] = {}
    for name in names:
        a, b = origin_mm(before.get(name)), origin_mm(after.get(name))
        out[name] = (
            None
            if a is None or b is None
            else [round(q - p, 4) + 0.0 for p, q in zip(a, b, strict=True)]
        )
    return out


def off_target(moved: dict[str, list[float] | None], want: list[float]) -> list[str]:
    """Components that did not move by ``want`` (within tolerance)."""
    return [
        name
        for name, move in moved.items()
        if move is None
        or any(abs(m - w) > MOVE_TOLERANCE_MM for m, w in zip(move, want, strict=True))
    ]


def moved_names(moved: dict[str, list[float] | None]) -> list[str]:
    """Components that moved more than the tolerance."""
    return [
        name
        for name, move in moved.items()
        if move is not None and any(abs(m) > MOVE_TOLERANCE_MM for m in move)
    ]


def match_name(name: str, names: list[str]) -> str | None:
    """``name`` as ``names`` spells it (case ignored), or None."""
    return next((n for n in names if n.casefold() == name.casefold()), None)


def unknown(kind: str, name: str, names: list[str], tool: str) -> str:
    """The message for an unknown component or step."""
    return (
        f"No {kind} named {name!r}; the assembly has: {', '.join(names) or 'none'}. "
        f"Use {tool}."
    )


def view_list(raw: Any) -> list[str]:
    """Names from ``GetExplodedViewNames2`` / ``GetConfigurationNames``."""
    if not raw:
        return []
    if isinstance(raw, str):
        return [raw]
    return [str(v) for v in raw]


def current_view(remembered: str | None, views: list[str]) -> str | None:
    """The current view: the one remembered, else the only one, else None."""
    if remembered in views:
        return remembered
    return views[0] if len(views) == 1 else None


def view_request(view: Any) -> str | None:
    """The checked view name (None for the current view).

    Raises:
        ValueError: For a view that is not a name.
    """
    if view is None:
        return None
    if not isinstance(view, str) or not view.strip():
        raise ValueError(
            "view must be an exploded view's name (list_explode_steps), or left out."
        )
    return view.strip()


# ---- COM side ---------------------------------------------------------------------


def _null() -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_DISPATCH, None)


class SolidWorksExplodedViewsMixin:
    """Explode steps and the exploded view of the active assembly."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _explode_op(self, operation: str, fn: Any) -> Any:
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

    def _explode_docs(self) -> tuple[Any, Any, Any]:
        from .com_utils import flag
        from .io import _sw_type_info

        model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
        flag(
            self,
            model,
            "GetActiveConfiguration",
            "ClearSelection2",
            "IsExploded",
            "GetTitle",
            "EditRebuild3",
            "GetConfigurationNames",
        )
        asm = _sw_type_info.flagged(self.currentModel, "IAssemblyDoc")
        flag(
            self,
            asm,
            "CreateExplodedView",
            "ShowExploded2",
            "GetExplodedViewNames2",
            "AutoExplode",
        )
        config = _sw_type_info.flagged(
            self._attempt(lambda: model.GetActiveConfiguration()), "IConfiguration"
        )
        flag(
            self,
            config,
            "AddExplodeStep2",
            "GetNumberOfExplodeSteps",
            "GetExplodeStep",
            "DeleteExplodeStep",
        )
        return model, asm, config

    def _explode_step(self, raw: Any) -> dict[str, Any]:
        from .com_utils import flag
        from .io import _sw_type_info

        step = _sw_type_info.flagged(raw, "IExplodeStep")
        flag(self, step, "GetNumOfComponents", "GetComponentName", "GetComponentXform")
        parts = self._attempt(lambda: int(step.GetNumOfComponents()), default=0) or 0
        xform = self._attempt(lambda: list(step.GetComponentXform()), default=None)
        distance = self._attempt(lambda: float(step.ExplodeDistance), default=None)
        return {
            "name": self._attempt(lambda: str(step.Name), default=None),
            "components": [
                str(self._attempt(lambda j=j: step.GetComponentName(j), default=""))
                for j in range(parts)
            ],
            "distance_mm": None if distance is None else round(distance * 1000.0, 4),
            "move_mm": origin_mm(xform),
        }

    def _explode_steps(self, config: Any) -> list[dict[str, Any]]:
        count = (
            self._attempt(lambda: int(config.GetNumberOfExplodeSteps()), default=0) or 0
        )
        return [
            self._explode_step(self._attempt(lambda i=i: config.GetExplodeStep(i)))
            for i in range(count)
        ]

    def _explode_views(self, asm: Any, config: str) -> list[str]:
        return view_list(
            self._attempt(lambda: asm.GetExplodedViewNames2(config), default=None)
        )

    def _explode_by_config(self, model: Any, asm: Any) -> dict[str, list[str]]:
        names = view_list(
            self._attempt(lambda: model.GetConfigurationNames(), default=None)
        )
        return {name: self._explode_views(asm, name) for name in names}

    def _explode_config(self, config: Any) -> str:
        return str(self._attempt(lambda: config.Name, default="") or "")

    def _explode_key(self, model: Any, config: str) -> tuple[str, str]:
        return (str(self._attempt(lambda: model.GetTitle(), default="")), config)

    def _explode_memory(self) -> dict[tuple[str, str], str]:
        memory = getattr(self, "_explode_shown", None)
        if memory is None:
            memory = {}
            self._explode_shown = memory
        return memory

    def _explode_current(self, model: Any, config: str, views: list[str]) -> str | None:
        remembered = self._explode_memory().get(self._explode_key(model, config))
        return current_view(remembered, views)

    def _explode_show(
        self, model: Any, asm: Any, config: str, view: str, show: bool = True
    ) -> None:
        self._attempt(lambda: asm.ShowExploded2(show, view))
        if show:
            self._explode_memory()[self._explode_key(model, config)] = view

    def _explode_create(self, model: Any, asm: Any, config: Any) -> str:
        """Add an exploded view to the active configuration, empty and current."""
        name = self._explode_config(config)
        before = self._explode_views(asm, name)
        self._attempt(lambda: asm.CreateExplodedView())
        new = [v for v in self._explode_views(asm, name) if v not in before]
        if len(new) != 1:
            raise RuntimeError(
                f"SOLIDWORKS did not add an exploded view to {name or 'the active'} "
                "configuration."
            )
        for step in self._explode_steps(config):  # the automatic chain step
            self._attempt(lambda s=step: config.DeleteExplodeStep(s["name"]))
        self._explode_show(model, asm, name, new[0])
        return new[0]

    def _explode_state(self) -> dict[str, Any]:
        model, asm, config = self._explode_docs()
        name = self._explode_config(config)
        by_config = self._explode_by_config(model, asm)
        views = by_config[name] if name in by_config else self._explode_views(asm, name)
        return {
            "steps": self._explode_steps(config),
            "exploded": bool(self._attempt(lambda: model.IsExploded(), default=False)),
            "configuration": name or None,
            "view": self._explode_current(model, name, views),
            "views": views,
            "views_by_configuration": by_config,
        }

    def _explode_positions(self) -> dict[str, Any]:
        from .io import _component_transforms, _sw_type_info

        return _component_transforms(
            self, _sw_type_info.flagged(self.currentModel, "IAssemblyDoc")
        )

    async def list_explode_steps(self) -> Any:
        """See ``SolidWorksAdapter.list_explode_steps``."""
        return self._explode_op("list_explode_steps", self._explode_state)

    async def add_explode_step(
        self, components: list[str], axis: str, distance_mm: float
    ) -> Any:
        """See ``SolidWorksAdapter.add_explode_step``."""
        from .simulation import _invalid

        try:
            request = step_request(components, axis, distance_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            from .com_utils import flag

            model, asm, config = self._explode_docs()
            before = self._explode_positions()
            names = list(before)
            wanted = []
            for name in request["components"]:
                found = match_name(name, names)
                if found is None:
                    raise LookupError(
                        unknown("component", name, names, "list_components")
                    )
                wanted.append(found)
            name = self._explode_config(config)
            views = self._explode_views(asm, name)
            if not views:
                views = [self._explode_create(model, asm, config)]
                before = self._explode_positions()
            if not self._attempt(lambda: model.IsExploded(), default=False):
                view = self._explode_current(model, name, views) or views[0]
                self._explode_show(model, asm, name, view)
                before = self._explode_positions()
            plane, reverse = AXES[request["axis"]]
            title = str(self._attempt(lambda: model.GetTitle(), default="")).rsplit(
                ".", 1
            )[0]
            ext = model.Extension
            flag(self, ext, "SelectByID2")
            self._attempt(lambda: model.ClearSelection2(True))
            for name in wanted:
                if not self._attempt(
                    lambda n=name: ext.SelectByID2(
                        f"{n}@{title}", "COMPONENT", 0, 0, 0, True, 1, _null(), 0
                    ),
                    default=False,
                ):
                    raise RuntimeError(f"SOLIDWORKS did not select component {name!r}.")
            if not self._attempt(
                lambda: ext.SelectByID2(plane, "PLANE", 0, 0, 0, True, 2, _null(), 0),
                default=False,
            ):
                raise RuntimeError(
                    f"The assembly has no {plane!r} to explode along {request['axis']}."
                )
            from .io import _byref_int

            error = _byref_int()
            step = self._attempt(
                lambda: config.AddExplodeStep2(
                    request["distance_mm"] / 1000.0, NORMAL_INDEX, reverse, 0.0, 0,
                    False, False, False, error,
                ),
                default=None,
            )  # fmt: skip
            self._attempt(lambda: model.ClearSelection2(True))
            self._attempt(lambda: model.EditRebuild3())
            if step is None:
                raise RuntimeError(
                    "SOLIDWORKS did not add the explode step "
                    f"(error {getattr(error, 'value', None)!r})."
                )
            moved = moves(before, self._explode_positions(), wanted)
            want = expected_move(request["axis"], request["distance_mm"])
            wrong = off_target(moved, want)
            if wrong:
                name = self._attempt(lambda: str(step.Name), default=None)
                if name:
                    self._attempt(lambda: config.DeleteExplodeStep(name))
                raise RuntimeError(
                    f"The explode step did not move {', '.join(wrong)} by {want} mm "
                    f"(moved {[moved[w] for w in wrong]}), so it was deleted."
                )
            return {**self._explode_state(), "added": request, "moved_mm": moved}

        return self._explode_op("add_explode_step", _add)

    async def delete_explode_step(self, name: str) -> Any:
        """See ``SolidWorksAdapter.delete_explode_step``."""
        from .simulation import _invalid

        if not isinstance(name, str) or not name.strip():
            return _invalid("name must be an explode step's name (list_explode_steps).")
        wanted = name.strip()

        def _delete() -> dict[str, Any]:
            _model, _asm, config = self._explode_docs()
            steps = [s["name"] for s in self._explode_steps(config)]
            found = match_name(wanted, steps)
            if found is None:
                raise LookupError(
                    unknown("explode step", wanted, steps, "list_explode_steps")
                )
            self._attempt(lambda: config.DeleteExplodeStep(found))
            state = self._explode_state()
            if any(s["name"] == found for s in state["steps"]):
                raise RuntimeError(f"SOLIDWORKS did not delete explode step {found!r}.")
            return {**state, "deleted": found}

        return self._explode_op("delete_explode_step", _delete)

    async def add_exploded_view(self) -> Any:
        """See ``SolidWorksAdapter.add_exploded_view``."""

        def _add() -> dict[str, Any]:
            model, asm, config = self._explode_docs()
            new = self._explode_create(model, asm, config)
            state = self._explode_state()
            if state["view"] != new or state["steps"]:
                raise RuntimeError(
                    f"SOLIDWORKS added {new!r} but it is not the current, empty view."
                )
            return {**state, "added": new}

        return self._explode_op("add_exploded_view", _add)

    async def set_exploded(self, exploded: bool, view: str | None = None) -> Any:
        """See ``SolidWorksAdapter.set_exploded``."""
        from .simulation import _invalid

        if not isinstance(exploded, bool):
            return _invalid("exploded must be true (explode) or false (collapse).")
        try:
            wanted = view_request(view)
        except ValueError as exc:
            return _invalid(str(exc))

        def _set() -> dict[str, Any]:
            from .configurations import show

            model, asm, config = self._explode_docs()
            name = self._explode_config(config)
            by_config = self._explode_by_config(model, asm)
            found = None
            if wanted is not None:
                every = [v for vs in by_config.values() for v in vs]
                found = match_name(wanted, every)
                if found is None:
                    raise LookupError(
                        unknown("exploded view", wanted, every, "list_explode_steps")
                    )
                owner = next(c for c, vs in by_config.items() if found in vs)
                if owner != name:
                    show(self, owner)
                    model, asm, config = self._explode_docs()
                    name = owner
            views = by_config.get(name) or self._explode_views(asm, name)
            if not views:
                raise ValueError(
                    "The assembly has no exploded view yet: add a step with "
                    "add_explode_step."
                )
            current = self._explode_current(model, name, views)
            if exploded:
                self._explode_show(model, asm, name, found or current or views[0])
            else:
                for candidate in dict.fromkeys([found, current, *views]):
                    if candidate is None:
                        continue
                    self._explode_show(model, asm, name, candidate, show=False)
                    if not self._attempt(lambda: model.IsExploded(), default=True):
                        break
            state = self._explode_state()
            if state["exploded"] != exploded:
                raise RuntimeError(
                    f"SOLIDWORKS did not {'explode' if exploded else 'collapse'} the view."
                )
            return state

        return self._explode_op("set_exploded", _set)

    async def auto_explode(self) -> Any:
        """See ``SolidWorksAdapter.auto_explode``."""

        def _auto() -> dict[str, Any]:
            model, asm, config = self._explode_docs()
            if self._explode_steps(config):
                raise ValueError(
                    "The assembly already has explode steps; delete them with "
                    "delete_explode_step before auto_explode."
                )
            before = self._explode_positions()
            done = self._attempt(lambda: asm.AutoExplode(), default=False)
            if not self._attempt(lambda: model.IsExploded(), default=False):
                name = self._explode_config(config)
                views = self._explode_views(asm, name)
                view = self._explode_current(model, name, views) or (
                    views[0] if views else ""
                )
                self._attempt(lambda: asm.ShowExploded2(True, view))
            moved = moves(before, self._explode_positions(), list(before))
            state = self._explode_state()
            if not done or not state["steps"] or not moved_names(moved):
                raise RuntimeError(
                    "SOLIDWORKS did not explode the assembly (no step, or no "
                    "component moved)."
                )
            return {**state, "moved_mm": moved, "moved": moved_names(moved)}

        return self._explode_op("auto_explode", _auto)
