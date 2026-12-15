"""Which configuration of its file an assembly component shows.

Measured on SOLIDWORKS 2025 (com-api-pitfalls #120):

- ``IAssemblyDoc.AddComponent4(path, config, x, y, z)`` inserts the named
  configuration; ``IComponent2.ReferencedConfiguration`` reads it.
- Writing ``ReferencedConfiguration`` switches an inserted component
  (a block 48 000 mm³ in ``Long`` read 24 000 mm³ in ``Default``).
- An unknown name is no error either way: the insert or the switch quietly
  uses some other configuration. Names are therefore checked here, against
  the file's ``GetConfigurationNames``, and the result is read back.
"""

from __future__ import annotations

from typing import Any


def configuration_request(value: Any) -> str | None:
    """The configuration asked for, trimmed; ``None`` keeps SOLIDWORKS' choice.

    Raises:
        ValueError: When it is not text or is blank.
    """
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip():
        raise ValueError(
            "configuration must name one of the file's configurations "
            "(list_configurations on the part lists them)."
        )
    return value.strip()


def pick_configuration(names: list[str], wanted: str, owner: str) -> str:
    """``wanted`` matched to ``names`` (case ignored).

    Raises:
        ValueError: Naming the configurations ``owner`` has.
    """
    folded = {name.casefold(): name for name in names}
    if wanted.casefold() not in folded:
        raise ValueError(
            f"{owner} has no configuration named {wanted!r}; it has: "
            f"{', '.join(names) or 'none'}."
        )
    return folded[wanted.casefold()]


def doc_configurations(adapter: Any, doc: Any) -> list[str]:
    """The configuration names of an open document."""
    from .. import sw_type_info as _sw_type_info

    names = adapter._attempt(
        lambda: _sw_type_info.flagged(doc, "IModelDoc2").GetConfigurationNames(),
        default=None,
    )
    return [str(n) for n in names or ()]


def component_configurations(adapter: Any, name: str, component: Any) -> list[str]:
    """The configuration names of the file ``component`` shows.

    Raises:
        ValueError: When its file is not loaded (suppressed or lightweight).
    """
    doc = adapter._attempt(lambda: component.GetModelDoc2(), default=None)
    names = doc_configurations(adapter, doc) if doc is not None else []
    if not names:
        raise ValueError(
            f"{name}'s file is not loaded (suppressed or lightweight), so its "
            "configurations can't be read: unsuppress or resolve it first."
        )
    return names


def shown(adapter: Any, component: Any) -> str | None:
    """The configuration ``component`` shows."""
    value = adapter._attempt(lambda: component.ReferencedConfiguration, default=None)
    return str(value) if value else None


class SolidWorksComponentConfigurationMixin:
    """Switch the configuration an assembly component shows."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any
    _assembly_guard: Any
    _component_named: Any

    async def set_component_configuration(
        self, component: str, configuration: str
    ) -> Any:
        """See ``SolidWorksAdapter.set_component_configuration``."""
        from .com_utils import run_clean
        from .simulation import _invalid

        if not str(component or "").strip():
            return _invalid("component is required.")
        try:
            wanted = configuration_request(configuration)
        except ValueError as exc:
            return _invalid(str(exc))
        if wanted is None:
            return _invalid("configuration is required.")
        guard = self._assembly_guard("set_component_configuration")
        if guard is not None:
            return guard

        def _set() -> dict[str, Any]:
            name, comp = self._component_named(component.strip())
            names = component_configurations(self, name, comp)
            real = pick_configuration(names, wanted, name)
            previous = shown(self, comp)
            comp.ReferencedConfiguration = real
            self._attempt(lambda: self.currentModel.EditRebuild3(), default=None)
            now = shown(self, comp)
            if now != real:
                raise ValueError(
                    f"SOLIDWORKS did not switch {name} to {real!r}: it shows {now!r}."
                )
            return {
                "component": name,
                "configuration": now,
                "previous": previous,
                "configurations": names,
            }

        return run_clean(self, "set_component_configuration", _set)
