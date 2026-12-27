"""Configurations and dimension values per configuration (add-configurations-equations).

Measured live on SOLIDWORKS 2025 (``spikes/configurations/probe_configurations.py``;
``com-api-pitfalls.md`` #59):

* ``IConfigurationManager.AddConfiguration2(name, "", "", options, "",
  description, True)`` copies the active configuration (every dimension
  value) and activates the copy; option 128 adds it without switching.
* ``IModelDoc2.ShowConfiguration2(name)`` returns False for an unknown name;
  ``DeleteConfiguration2(name)`` returns False and deletes nothing for the
  active configuration, the last one and an unknown name.
* ``IDimension.SetSystemValue3(value_m, which, names)`` (1 this, 2 all,
  3 named) applies as asked and returns 0, also for an unknown name, so
  names are checked first.
* ``GetSystemValue3`` reads 0.0 for a configuration that needs a rebuild,
  so a value in another configuration is read by showing it, reading
  ``SystemValue`` and showing the original again.

The module has two halves: pure helpers (validation, messages; no COM,
unit-tested directly) and the COM side (the mixin).
"""

from __future__ import annotations

import math
from typing import Any

#: ``swInConfigurationOpts_e`` for each scope.
SCOPE_CODES = {"this": 1, "all": 2, "named": 3}
#: ``swConfigOption_DontActivate``.
DONT_ACTIVATE = 128
#: Two lengths closer than this (mm) are the same value.
VALUE_TOLERANCE_MM = 1e-6
#: ``swDimensionParamType_e`` -> unit, and how many of it one ``SystemValue`` is
#: (radians for an angle, the number itself for a count). Others are lengths.
DIMENSION_UNITS = {1: ("deg", math.degrees(1.0)), 2: ("count", 1.0)}
LENGTH_UNITS = ("mm", 1000.0)
#: What a dimension in each unit measures (``list_model_dimensions`` ``type``).
DIMENSION_TYPES = {"mm": "length", "deg": "angle", "count": "count"}

# ---- pure helpers ------------------------------------------------------------------


def config_name(value: Any, label: str = "name") -> str:
    """A configuration name, stripped.

    Raises:
        ValueError: When it is not a non-empty string.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a configuration name (a non-empty string).")
    return value.strip()


def match_config(name: str, names: list[str]) -> str | None:
    """The configuration ``name`` refers to: exact, then ignoring case."""
    if name in names:
        return name
    folded = name.casefold()
    return next((n for n in names if n.casefold() == folded), None)


def unknown_config(name: str, names: list[str]) -> str:
    """The message for a configuration that does not exist."""
    return (
        f"No configuration named {name!r}; the model has: "
        f"{', '.join(names) or 'none'}. Use list_configurations."
    )


def normalize_scope(value: Any) -> tuple[str, list[str]]:
    """``(scope, names)`` for a ``configurations`` argument.

    ``None`` or ``"this"`` is the active configuration, ``"all"`` every
    configuration, another string one name, and a list those names.

    Raises:
        ValueError: For anything else, or an empty or blank name.
    """
    if value is None:
        return "this", []
    if isinstance(value, str):
        word = value.strip().casefold()
        if word in ("this", "all"):
            return word, []
        return "named", [config_name(value, "configurations")]
    if isinstance(value, (list, tuple)) and value:
        names: list[str] = []
        for item in value:
            name = config_name(item, "configurations")
            if name not in names:
                names.append(name)
        return "named", names
    raise ValueError(
        "configurations must be 'this', 'all' or a list of configuration names."
    )


def resolve_names(wanted: list[str], names: list[str]) -> list[str]:
    """SOLIDWORKS' spelling of each wanted configuration.

    Raises:
        LookupError: Naming the first that does not exist.
    """
    resolved = []
    for name in wanted:
        found = match_config(name, names)
        if found is None:
            raise LookupError(unknown_config(name, names))
        resolved.append(found)
    return resolved


def set_status_message(status: Any, name: str) -> str:
    """The message for a non-zero ``swSetValueReturnStatus_e``."""
    return (
        f"SOLIDWORKS refused the value for {name} (status {status}): a driven "
        "(reference) dimension, or one an equation drives, cannot be set."
    )


def same_value(a: float | None, b: float) -> bool:
    """Whether a read-back value matches the value set, in the same unit."""
    return a is not None and abs(a - b) <= VALUE_TOLERANCE_MM


# ---- COM side ---------------------------------------------------------------------


def _model(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    flag(
        adapter,
        model,
        "GetConfigurationNames",
        "ShowConfiguration2",
        "DeleteConfiguration2",
        "EditRebuild3",
        "Parameter",
    )
    return model


def _model_problem(adapter: Any, operation: str) -> Any:
    """ERROR result unless a part or an assembly is active."""
    from ..base import AdapterResult, AdapterResultStatus
    from .io import _doc_type

    if not adapter.currentModel:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active model")
    doc_type = _doc_type(adapter)
    if doc_type is not None and doc_type not in (1, 2):
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=(
                f"{operation} requires an active part or assembly document "
                f"(active document type is {doc_type})."
            ),
        )
    return None


def config_names(adapter: Any) -> list[str]:
    """The model's configuration names, in tree order."""
    model = _model(adapter)
    raw = adapter._attempt(lambda: model.GetConfigurationNames(), default=None)
    if raw is None:
        return []
    if isinstance(raw, str):
        return [raw]
    return [str(n) for n in raw]


def _manager(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    manager = _sw_type_info.flagged(
        _model(adapter).ConfigurationManager, "IConfigurationManager"
    )
    flag(adapter, manager, "AddConfiguration2")
    return manager


def active_config(adapter: Any) -> str | None:
    """The active configuration's name."""
    manager = _manager(adapter)
    name = adapter._attempt(lambda: manager.ActiveConfiguration.Name, default=None)
    return str(name) if name else None


def show(adapter: Any, name: str) -> None:
    """Activate a configuration.

    Raises:
        RuntimeError: When SOLIDWORKS does not switch to it.
    """
    model = _model(adapter)
    if not adapter._attempt(lambda: model.ShowConfiguration2(name), default=False):
        raise RuntimeError(f"SOLIDWORKS did not activate configuration {name!r}.")


def state(adapter: Any) -> dict[str, Any]:
    """``configurations`` and ``active`` as SOLIDWORKS reads them now."""
    return {"configurations": config_names(adapter), "active": active_config(adapter)}


def dimension(adapter: Any, name: str) -> Any:
    """The dimension ``name`` (re-read: a switch invalidates the old handle).

    Raises:
        LookupError: When the part has no dimension of that name.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    model = _model(adapter)
    raw = adapter._attempt(lambda: model.Parameter(name), default=None)
    if not raw:
        raise LookupError(
            f"Dimension {name!r} not found; use list_model_dimensions for full "
            "names such as 'D1@Boss-Extrude1'."
        )
    dim = _sw_type_info.flagged(raw, "IDimension")
    flag(adapter, dim, "SetSystemValue3")
    return dim


def dimension_units(adapter: Any, dim: Any) -> tuple[str, float]:
    """The unit a dimension is given and read in, and its ``SystemValue`` factor.

    Millimetres for a length, degrees for an angle, a plain count for a number
    of instances. A type SOLIDWORKS does not give is taken as a length.
    """
    from .com_utils import flag

    flag(adapter, dim, "GetType")
    kind = adapter._attempt(lambda: dim.GetType, default=None)
    if callable(kind):
        kind = adapter._attempt(kind, default=None)
    if not isinstance(kind, (int, float)):
        return LENGTH_UNITS
    return DIMENSION_UNITS.get(int(kind), LENGTH_UNITS)


def check_value(name: str, value: float, unit: str) -> None:
    """Refuse a fraction for a dimension that counts instances.

    Raises:
        ValueError: When ``value`` is not a whole number.
    """
    if unit == "count" and value != int(value):
        raise ValueError(f"{name} is a count: give a whole number, not {value}.")


def driving_equation(adapter: Any, name: str) -> str | None:
    """What to do about the equation that sets dimension ``name``, or None."""
    from .equations import find_by_name, manager, read_rows

    rows = adapter._attempt(lambda: read_rows(adapter, manager(adapter)), default=None)
    found = find_by_name(name, rows or [])
    if found is None:
        return None
    return (
        f"equation {found['index']} drives it: {found['equation']}; change that "
        "with edit_equation"
    )


def not_set_message(
    adapter: Any, name: str, value: float, unit: str, shown: str
) -> str:
    """The message for a value that does not read back as set."""
    why = driving_equation(adapter, name) or (
        "an equation may drive it; see list_equations. A reference dimension, or "
        "one a design table sets, cannot be set here either"
    )
    return f"{name} was set to {value} {unit} but reads back {shown} ({why})."


def read_value(adapter: Any, name: str) -> float | None:
    """The dimension's value in the active configuration (mm, degrees or a count)."""
    dim = dimension(adapter, name)
    value = adapter._attempt(lambda: dim.SystemValue, default=None)
    if value is None:
        return None
    return round(float(value) * dimension_units(adapter, dim)[1], 9)


def read_in(
    adapter: Any, name: str, configs: list[str], active: str | None
) -> dict[str, Any]:
    """The value in each configuration, shown one by one, then ``active`` again."""
    values: dict[str, Any] = {}
    order = sorted(configs, key=lambda c: c != active)  # the active one first
    try:
        for config in order:
            if config != active:
                show(adapter, config)
            values[config] = read_value(adapter, name)
    finally:
        if active and active_config(adapter) != active:
            show(adapter, active)
    return {c: values[c] for c in configs}


def lineage(adapter: Any, config: Any) -> tuple[str | None, str]:
    """A configuration's parent (None unless derived) and comment, read back."""
    from .com_utils import flag
    from .io import _sw_type_info

    config = _sw_type_info.flagged(config, "IConfiguration")
    flag(adapter, config, "IsDerived", "GetParent")
    parent = None
    if adapter._attempt(lambda: bool(config.IsDerived()), default=False):
        raw = adapter._attempt(lambda: config.GetParent(), default=None)
        name = adapter._attempt(lambda: raw.Name, default=None) if raw else None
        parent = str(name) if name else None
    note = adapter._attempt(lambda: config.Comment, default="")
    return parent, str(note or "")


def _names_variant(names: list[str]) -> Any:
    from .simulation import _variant

    return _variant("strings", list(names))


class SolidWorksConfigurationsMixin:
    """Add, activate and delete configurations; dimensions per configuration."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _configuration_op(
        self, operation: str, fn: Any, assembly_ok: bool = False
    ) -> Any:
        from .com_utils import run_clean
        from .simulation import _part_problem

        failure = (
            _model_problem(self, operation)
            if assembly_ok
            else _part_problem(self, operation)
        )
        if failure:
            return failure
        return run_clean(self, operation, fn)

    async def add_configuration(
        self,
        name: str,
        copy_from: str | None = None,
        description: str | None = None,
        activate: bool = True,
        derived: bool = False,
        comment: str | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_configuration``."""
        from .simulation import _invalid

        try:
            new = config_name(name)
            source = None if copy_from is None else config_name(copy_from, "copy_from")
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            names = config_names(self)
            if match_config(new, names) is not None:
                raise ValueError(
                    f"Configuration {new!r} already exists; the model has: "
                    f"{', '.join(names)}."
                )
            original = active_config(self)
            copied = original
            if source is not None:
                copied = match_config(source, names)
                if copied is None:
                    raise LookupError(unknown_config(source, names))
            if copied != original:
                show(self, copied)
            manager = _manager(self)
            options = 0 if activate else DONT_ACTIVATE
            added = self._attempt(
                lambda: manager.AddConfiguration2(
                    new,
                    comment or "",
                    "",
                    options,
                    copied if derived else "",
                    description or "",
                    True,
                ),
                default=None,
            )
            if not activate and active_config(self) != original:
                show(self, original)
            now = state(self)
            if added is None or new not in now["configurations"]:
                raise RuntimeError(
                    f"SOLIDWORKS did not add configuration {new!r}; the model has: "
                    f"{', '.join(now['configurations'])}."
                )
            parent, note = lineage(self, added)
            if derived and parent != copied:
                raise RuntimeError(
                    f"SOLIDWORKS added {new!r} but not as a child of {copied!r} "
                    f"(parent {parent!r}); delete it with delete_configuration."
                )
            return {
                "name": new,
                "copied_from": copied,
                "description": description or "",
                "parent": parent,
                "comment": note,
                **now,
            }

        return self._configuration_op("add_configuration", _add, assembly_ok=True)

    async def activate_configuration(self, name: str) -> Any:
        """See ``SolidWorksAdapter.activate_configuration``."""
        from .simulation import _invalid

        try:
            wanted = config_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _activate() -> dict[str, Any]:
            names = config_names(self)
            target = match_config(wanted, names)
            if target is None:
                raise LookupError(unknown_config(wanted, names))
            previous = active_config(self)
            if target != previous:
                show(self, target)
            now = state(self)
            if now["active"] != target:
                raise RuntimeError(
                    f"SOLIDWORKS did not activate configuration {target!r}; "
                    f"{now['active']!r} is active."
                )
            return {"name": target, "previous": previous, **now}

        return self._configuration_op(
            "activate_configuration", _activate, assembly_ok=True
        )

    async def delete_configuration(self, name: str) -> Any:
        """See ``SolidWorksAdapter.delete_configuration``."""
        from .simulation import _invalid

        try:
            wanted = config_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _delete() -> dict[str, Any]:
            names = config_names(self)
            target = match_config(wanted, names)
            if target is None:
                raise LookupError(unknown_config(wanted, names))
            if len(names) == 1:
                raise ValueError(
                    f"Configuration {target!r} is the model's only configuration "
                    "and cannot be deleted."
                )
            if target == active_config(self):
                raise ValueError(
                    f"Configuration {target!r} is active and cannot be deleted; "
                    "activate another first (activate_configuration)."
                )
            model = _model(self)
            self._attempt(lambda: model.DeleteConfiguration2(target), default=False)
            now = state(self)
            if target in now["configurations"]:
                raise RuntimeError(
                    f"SOLIDWORKS did not delete configuration {target!r}."
                )
            return {"name": target, **now}

        return self._configuration_op("delete_configuration", _delete, assembly_ok=True)

    async def get_dimension_in_configuration(
        self, name: str, configuration: str
    ) -> Any:
        """See ``SolidWorksAdapter.get_dimension_in_configuration``."""
        from .simulation import _invalid

        try:
            wanted = config_name(configuration, "configuration")
        except ValueError as exc:
            return _invalid(str(exc))

        def _get() -> dict[str, Any]:
            names = config_names(self)
            target = match_config(wanted, names)
            if target is None:
                raise LookupError(unknown_config(wanted, names))
            active = active_config(self)
            dim = dimension(self, name)  # an unknown one fails before any switch
            unit, _ = dimension_units(self, dim)
            value = read_in(self, name, [target], active)[target]
            if value is None:
                raise RuntimeError(f"Could not read {name} in {target!r}.")
            return {
                "name": name,
                "configuration": target,
                "value": value,
                "units": unit,
                "active": active,
            }

        return self._configuration_op("get_dimension_in_configuration", _get)

    async def set_dimension_in_configurations(
        self, name: str, value: float, configurations: Any = None
    ) -> Any:
        """See ``SolidWorksAdapter.set_dimension_in_configurations``."""
        from .simulation import _invalid

        try:
            scope, wanted = normalize_scope(configurations)
        except ValueError as exc:
            return _invalid(str(exc))

        def _set() -> dict[str, Any]:
            names = config_names(self)
            active = active_config(self)
            targets = {
                "this": [active] if active else [],
                "all": names,
                "named": resolve_names(wanted, names),
            }[scope]
            dim = dimension(self, name)
            unit, factor = dimension_units(self, dim)
            check_value(name, value, unit)
            old = self._attempt(lambda: dim.SystemValue, default=None)
            status = self._attempt(
                lambda: dim.SetSystemValue3(
                    value / factor,
                    SCOPE_CODES[scope],
                    _names_variant(targets if scope == "named" else []),
                ),
                default=None,
            )
            if status is None or int(status) != 0:
                driven = driving_equation(self, name)
                raise RuntimeError(
                    set_status_message(status, name)
                    + (f" Here {driven}." if driven else "")
                )
            model = _model(self)
            self._attempt(lambda: model.EditRebuild3())
            values = read_in(self, name, targets, active)
            wrong = {c: v for c, v in values.items() if not same_value(v, value)}
            if wrong:
                shown = ", ".join(f"{c}: {v}" for c, v in wrong.items())
                raise RuntimeError(not_set_message(self, name, value, unit, shown))
            return {
                "name": name,
                "value": value,
                "units": unit,
                "scope": scope,
                "old_value": None if old is None else round(float(old) * factor, 9),
                "values": values,
                "active": active,
            }

        return self._configuration_op("set_dimension_in_configurations", _set)
