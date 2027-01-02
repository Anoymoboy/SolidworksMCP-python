"""Check that an assembly's configurations reopen in their saved poses.

Measured live on SOLIDWORKS 2025 (pitfall #121): an assembly configuration
keeps its own component placements through a save and reopen, both those
held by a mate value set for that configuration only (``edit_mate`` with
``configurations``) and free components moved while it was active
(``set_component_transform``). A value set in every configuration (the old
``edit_mate``) gives every configuration the same pose. The only proof is to
reopen the file and read each configuration again, which is what
``verify_configuration_poses`` does.
"""

from __future__ import annotations

import math
from typing import Any

#: Two origins closer than this (mm) are the same place, by default.
DEFAULT_TOLERANCE_MM = 0.01
#: Two axis directions whose components differ by less than this are the same.
AXIS_TOLERANCE = 1e-4


def tolerance_request(value: Any) -> float:
    """The position tolerance in mm (default 0.01).

    Raises:
        ValueError: Unless it is a positive number.
    """
    if value is None:
        return DEFAULT_TOLERANCE_MM
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or value <= 0
    ):
        raise ValueError("tolerance_mm must be a positive number of mm.")
    return float(value)


def _same(a: dict[str, Any], b: dict[str, Any], tolerance_mm: float) -> bool:
    if any(
        abs(x - y) > tolerance_mm
        for x, y in zip(a["origin_mm"], b["origin_mm"], strict=True)
    ):
        return False
    return all(
        abs(x - y) <= AXIS_TOLERANCE
        for axis in ("x", "y", "z")
        for x, y in zip(a["axes"][axis], b["axes"][axis], strict=True)
    )


def changes(
    before: dict[str, dict[str, Any]],
    after: dict[str, dict[str, Any]],
    tolerance_mm: float,
) -> dict[str, list[dict[str, Any]]]:
    """Per configuration, the components not where they were before reopening.

    ``before`` and ``after`` map configuration to component to placement
    (``origin_mm``, ``rotation_deg``, ``axes``). A configuration or component
    missing on either side is a change too.
    """
    found: dict[str, list[dict[str, Any]]] = {}
    for config in sorted(set(before) | set(after)):
        was = before.get(config) or {}
        now = after.get(config) or {}
        rows = []
        for name in sorted(set(was) | set(now)):
            a, b = was.get(name), now.get(name)
            if a is not None and b is not None and _same(a, b, tolerance_mm):
                continue
            rows.append(
                {
                    "component": name,
                    "saved": None if a is None else _short(a),
                    "reopened": None if b is None else _short(b),
                }
            )
        if rows:
            found[config] = rows
    return found


def _short(placement: dict[str, Any]) -> dict[str, Any]:
    return {
        "origin_mm": placement["origin_mm"],
        "rotation_deg": placement["rotation_deg"],
    }


def summary(data: dict[str, Any]) -> str:
    """One line for the tool's message."""
    configs = data.get("configurations") or []
    if data.get("all_match"):
        return (
            f"All {len(configs)} configuration(s) of {data.get('file')} reopened "
            f"in their saved poses ({', '.join(configs)})"
        )
    changed = data.get("changed") or {}
    parts = [
        f"{config}: {', '.join(r['component'] for r in rows)}"
        for config, rows in changed.items()
    ]
    return f"Poses changed on reopening {data.get('file')}: " + "; ".join(parts)


# ---- COM side ---------------------------------------------------------------------


def placements(adapter: Any) -> dict[str, dict[str, Any]]:
    """Every component's placement in the active configuration."""
    from .component_transform import describe, read_placement
    from .io import _known_component_pairs, _sw_type_info

    asm = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    found: dict[str, dict[str, Any]] = {}
    for name, component in _known_component_pairs(adapter, asm):
        if component is None:
            continue
        try:
            matrix, origin = read_placement(adapter, component)
        except ValueError:
            continue
        shown = describe(matrix, origin, None)
        found[name] = {
            "origin_mm": shown["origin_mm"],
            "rotation_deg": shown["rotation_deg"],
            "axes": shown["axes"],
        }
    return found


def poses(adapter: Any, configs: list[str]) -> dict[str, dict[str, Any]]:
    """Each configuration's placements, shown in turn, then the active one again."""
    from .configurations import active_config, show

    active = active_config(adapter)
    found: dict[str, dict[str, Any]] = {}
    try:
        for config in sorted(configs, key=lambda c: c != active):
            if config != active:
                show(adapter, config)
            found[config] = placements(adapter)
    finally:
        if active and active_config(adapter) != active:
            show(adapter, active)
    return {c: found[c] for c in configs}


class SolidWorksPosesMixin:
    """Reopen an assembly and compare each configuration's pose."""

    currentModel: Any
    _attempt: Any
    _assembly_guard: Any
    save_file: Any
    close_model: Any
    open_model: Any

    def _saved_path(self) -> str:
        from .com_utils import flag

        flag(self, self.currentModel, "GetPathName")
        path = self._attempt(lambda: self.currentModel.GetPathName(), default="")
        if not path:
            raise ValueError(
                "The assembly has never been saved: save it first (save_file); "
                "its poses are checked by reopening the file."
            )
        return str(path)

    async def verify_configuration_poses(self, tolerance_mm: Any = None) -> Any:
        """See ``SolidWorksAdapter.verify_configuration_poses``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import run_clean
        from .configurations import active_config, config_names, show
        from .simulation import _invalid

        try:
            tolerance = tolerance_request(tolerance_mm)
        except ValueError as exc:
            return _invalid(str(exc))
        guard = self._assembly_guard("verify_configuration_poses")
        if guard is not None:
            return guard

        def _before() -> dict[str, Any]:
            path = self._saved_path()
            names = config_names(self)
            return {
                "path": path,
                "names": names,
                "active": active_config(self),
                "poses": poses(self, names),
            }

        first = run_clean(self, "verify_configuration_poses", _before)
        if not first.is_success:
            return first
        saved = first.data
        path = saved["path"]
        for step, call in (
            ("save", lambda: self.save_file()),
            ("close", lambda: self.close_model()),
            ("reopen", lambda: self.open_model(path)),
        ):
            result = await call()
            if not result.is_success:
                return AdapterResult(
                    status=AdapterResultStatus.ERROR,
                    error=f"Could not {step} {path} to check its poses: {result.error}",
                )

        def _after() -> dict[str, Any]:
            reopened_in = active_config(self)
            names = config_names(self)
            after = poses(self, names)
            if saved["active"] in names and active_config(self) != saved["active"]:
                show(self, saved["active"])
            changed = changes(saved["poses"], after, tolerance)
            return {
                "file": path,
                "configurations": names,
                "reopened_in": reopened_in,
                "active": active_config(self),
                "tolerance_mm": tolerance,
                "poses": {
                    config: {name: _short(p) for name, p in shown.items()}
                    for config, shown in after.items()
                },
                "changed": changed,
                "all_match": not changed,
            }

        return run_clean(self, "verify_configuration_poses", _after)
