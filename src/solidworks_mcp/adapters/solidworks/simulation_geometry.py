"""The geometry a study was meshed for, to see whether the model changed since.

Live (SOLIDWORKS 2025, ``com-api-pitfalls.md`` #132): after a dimension change
a study's ``MeshState`` can still read "current", and ``RunAnalysis`` then
solves the old shape. So ``run_study`` compares the geometry itself.

Volume, body count and size miss a hole or a rib that only moved, so every
solid body's full ``IBody2.GetMassProperties`` (centre of mass, volume, area,
mass, six inertia terms) is compared too. An assembly has no bodies of its own:
there it is each component's placement and its bodies.

Not seen: a change that leaves all of that as it was, such as a bolt circle
turned about the axis of a round flange.
"""

from __future__ import annotations

import math
from typing import Any

from .simulation_assembly import is_assembly

#: Differences up to these are the noise of a rebuild, not a change: relative
#: for a body's mass properties, absolute (metres, or a direction cosine) for a
#: component's placement, which the mates solve again.
_BODY_TOLERANCE = 1e-9
_PLACE_TOLERANCE = 1e-7


def _numbers(raw: Any) -> list[float]:
    try:
        return [float(v) for v in raw]
    except (TypeError, ValueError):
        return []


def _near(before: list[float], now: list[float], limit: float) -> bool:
    return len(before) == len(now) and all(
        abs(a - b) <= limit for a, b in zip(before, now, strict=True)
    )


def _same_body(before: list[float], now: list[float]) -> bool:
    """Compare two ``GetMassProperties`` arrays, each part on its own scale."""
    if len(before) < 12 or len(now) < 12:
        return before == now
    length = max(*(abs(v) for v in before[:3]), math.sqrt(abs(before[4])))
    inertia = max(abs(v) for v in before[6:12])
    return (
        _near(before[:3], now[:3], _BODY_TOLERANCE * length)
        and all(
            _near([before[i]], [now[i]], _BODY_TOLERANCE * abs(before[i]))
            for i in (3, 4, 5)
        )
        and _near(before[6:12], now[6:12], _BODY_TOLERANCE * inertia)
    )


def same_geometry(before: dict[str, Any], now: dict[str, Any]) -> bool:
    """Whether two ``geometry_mark`` results are of the same geometry."""
    if before["part"] != now["part"] or before["items"].keys() != now["items"].keys():
        return False
    for name, was in before["items"].items():
        item = now["items"][name]
        if not _near(was["place"], item["place"], _PLACE_TOLERANCE):
            return False
        if len(was["bodies"]) != len(item["bodies"]) or not all(
            map(_same_body, was["bodies"], item["bodies"])
        ):
            return False
    return True


def geometry_mark(adapter: Any) -> dict[str, Any] | None:
    """What the active model looks like now; None when it cannot be read.

    ``part`` is the part's volume, body count and size (None on an assembly)
    and ``items`` the part itself or the assembly's components, by name, each
    with its ``place`` and its ``bodies``.
    """
    from .com_utils import as_list, flag
    from .io import _sw_type_info
    from .part_features import snapshot

    def bodies(raw: Any) -> list[list[float]]:
        out = []
        for body in as_list(raw):
            flag(adapter, body, "GetMassProperties")
            out.append(
                _numbers(adapter._attempt(lambda b=body: b.GetMassProperties(1.0)))
            )
        return out

    if not is_assembly(adapter):
        part = adapter._attempt(lambda: snapshot(adapter))
        if part is None:
            return None
        model = _sw_type_info.flagged(adapter.currentModel, "IPartDoc")
        solids = bodies(adapter._attempt(lambda: model.GetBodies2(0, False)))
        return {"part": part, "items": {"": {"place": [], "bodies": solids}}}
    assembly = _sw_type_info.flagged(adapter.currentModel, "IAssemblyDoc")
    components = as_list(adapter._attempt(lambda: assembly.GetComponents(False)))
    items = {}
    for raw in components:
        component = _sw_type_info.flagged(raw, "IComponent2")
        name = str(adapter._attempt(lambda c=component: c.Name2) or len(items))
        items[name] = {
            "place": _numbers(
                adapter._attempt(lambda c=component: c.Transform2.ArrayData)
            ),
            "bodies": bodies(adapter._attempt(lambda c=component: c.GetBodies2(0))),
        }
    return {"part": None, "items": items} if items else None
