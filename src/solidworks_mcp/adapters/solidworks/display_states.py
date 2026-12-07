"""Display states of the active configuration (add-display-states).

Measured live on SOLIDWORKS 2025
(``spikes/configurations/probe_derived_display_explode.py``;
``com-api-pitfalls.md`` #97): ``IConfiguration.GetDisplayStates()`` lists
the active configuration's display states, the active one first (a new part
has ``'<Default>_Display State 1'``). ``CreateDisplayState("Painted")``
returned True and made it the active one; ``RenameDisplayState(old, new)``
and ``ApplyDisplayState(name)`` returned True and read back as asked.
"""

from __future__ import annotations

from typing import Any

# ---- pure helpers ------------------------------------------------------------------


def state_name(value: Any, label: str = "name") -> str:
    """A display state name, stripped.

    Raises:
        ValueError: When it is not a non-empty string.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a display state name (a non-empty string).")
    return value.strip()


def match_state(name: str, names: list[str]) -> str | None:
    """The display state ``name`` refers to: exact, then ignoring case."""
    if name in names:
        return name
    folded = name.casefold()
    return next((n for n in names if n.casefold() == folded), None)


def unknown_state(name: str, names: list[str]) -> str:
    """The message for a display state that does not exist."""
    return (
        f"No display state named {name!r}; the configuration has: "
        f"{', '.join(names) or 'none'}. Use list_display_states."
    )


def listing(configuration: Any, raw: Any) -> dict[str, Any]:
    """``configuration``, ``display_states`` and the ``active`` one (listed first)."""
    if raw is None:
        names: list[str] = []
    elif isinstance(raw, str):
        names = [raw]
    else:
        names = [str(n) for n in raw]
    return {
        "configuration": configuration,
        "display_states": names,
        "active": names[0] if names else None,
    }


# ---- COM side ---------------------------------------------------------------------


class SolidWorksDisplayStatesMixin:
    """List, add, rename and apply display states; each read back."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _display_op(self, operation: str, fn: Any) -> Any:
        from .io import _doc_type
        from .simulation import _invalid

        if not self.currentModel:
            return _invalid("No active model")
        if _doc_type(self) not in (None, 1, 2):
            return _invalid(
                f"{operation}: display states belong to parts and assemblies."
            )
        return self._handle_com_operation(operation, fn)

    def _display_config(self) -> Any:
        from .com_utils import flag
        from .io import _sw_type_info

        model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
        flag(self, model, "GetActiveConfiguration")
        config = _sw_type_info.flagged(
            self._attempt(lambda: model.GetActiveConfiguration()), "IConfiguration"
        )
        flag(
            self,
            config,
            "GetDisplayStates",
            "CreateDisplayState",
            "RenameDisplayState",
            "ApplyDisplayState",
        )
        return config

    def _display_states(self, config: Any) -> dict[str, Any]:
        return listing(
            self._attempt(lambda: str(config.Name), default=None),
            self._attempt(lambda: config.GetDisplayStates(), default=None),
        )

    async def list_display_states(self) -> Any:
        """See ``SolidWorksAdapter.list_display_states``."""
        return self._display_op(
            "list_display_states", lambda: self._display_states(self._display_config())
        )

    async def add_display_state(self, name: str) -> Any:
        """See ``SolidWorksAdapter.add_display_state``."""
        from .simulation import _invalid

        try:
            new = state_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            config = self._display_config()
            names = self._display_states(config)["display_states"]
            if match_state(new, names) is not None:
                raise ValueError(
                    f"Display state {new!r} already exists; the configuration has: "
                    f"{', '.join(names)}."
                )
            self._attempt(lambda: config.CreateDisplayState(new))
            now = self._display_states(config)
            if new not in now["display_states"]:
                raise RuntimeError(f"SOLIDWORKS did not add display state {new!r}.")
            return {"name": new, **now}

        return self._display_op("add_display_state", _add)

    async def rename_display_state(self, name: str, new_name: str) -> Any:
        """See ``SolidWorksAdapter.rename_display_state``."""
        from .simulation import _invalid

        try:
            old = state_name(name)
            new = state_name(new_name, "new_name")
        except ValueError as exc:
            return _invalid(str(exc))

        def _rename() -> dict[str, Any]:
            config = self._display_config()
            names = self._display_states(config)["display_states"]
            found = match_state(old, names)
            if found is None:
                raise LookupError(unknown_state(old, names))
            taken = match_state(new, names)
            if taken is not None and taken != found:
                raise ValueError(f"Display state {taken!r} already exists.")
            self._attempt(lambda: config.RenameDisplayState(found, new))
            now = self._display_states(config)
            if new not in now["display_states"]:
                raise RuntimeError(
                    f"SOLIDWORKS did not rename display state {found!r} to {new!r}."
                )
            return {"name": new, "previous_name": found, **now}

        return self._display_op("rename_display_state", _rename)

    async def apply_display_state(self, name: str) -> Any:
        """See ``SolidWorksAdapter.apply_display_state``."""
        from .simulation import _invalid

        try:
            wanted = state_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _apply() -> dict[str, Any]:
            config = self._display_config()
            before = self._display_states(config)
            found = match_state(wanted, before["display_states"])
            if found is None:
                raise LookupError(unknown_state(wanted, before["display_states"]))
            self._attempt(lambda: config.ApplyDisplayState(found))
            now = self._display_states(config)
            if now["active"] != found:
                raise RuntimeError(
                    f"SOLIDWORKS did not apply display state {found!r} "
                    f"(active: {now['active']!r})."
                )
            return {"name": found, "previous": before["active"], **now}

        return self._display_op("apply_display_state", _apply)
