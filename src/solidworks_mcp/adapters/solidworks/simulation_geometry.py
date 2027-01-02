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

Results are held to the same comparison (pitfall #148). SOLIDWORKS drops a
study's results itself when a load or the mesh changes, but keeps them when the
geometry changes, so they read as if they were the present model's. What the
model looked like is noted at each solve, apart from the mesh's note (a new
mesh is not a new solve). ``check_results`` refuses results of another geometry
and says "unknown" whenever it cannot compare; it never infers "unchanged".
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
#: ``_attempt``'s answer to a call that failed (None is an answer).
_FAILED = object()


class OutdatedResultsError(RuntimeError):
    """The results are of a geometry the model no longer has."""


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
    with its ``place`` and its ``bodies``. ``unread``, when there, names the
    components whose bodies could not be asked for.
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
    unread = []
    for raw in components:
        component = _sw_type_info.flagged(raw, "IComponent2")
        name = str(adapter._attempt(lambda c=component: c.Name2) or len(items))
        found = adapter._attempt(lambda c=component: c.GetBodies2(0), default=_FAILED)
        if found is _FAILED:
            unread.append(name)
            found = None
        items[name] = {
            "place": _numbers(
                adapter._attempt(lambda c=component: c.Transform2.ArrayData)
            ),
            "bodies": bodies(found),
        }
    if not items:
        return None
    return {"part": None, "items": items, **({"unread": unread} if unread else {})}


# ---- is a result still of this geometry? ------------------------------------------


def readable(mark: dict[str, Any] | None) -> bool:
    """Whether a mark was read well enough to say "nothing changed".

    ``same_geometry`` compares what there is: two marks whose bodies could not
    be read are alike. That will do to decide on a new mesh, not to vouch for a
    result. A component without bodies is a sub-assembly or suppressed.
    """
    if mark is None or mark.get("unread"):
        return False
    with_bodies = [item for item in mark["items"].values() if item["bodies"]]
    return bool(with_bodies) and all(
        (mark["part"] is not None or len(item["place"]) >= 12)
        and all(
            len(body) >= 12 and all(map(math.isfinite, body)) for body in item["bodies"]
        )
        for item in with_bodies
    )


def rebuilt(adapter: Any) -> bool:
    """Whether SOLIDWORKS says no change waits for a rebuild.

    ``NeedsRebuild2`` is 0 when the model is fully rebuilt. A dimension set but
    not rebuilt leaves the bodies, and so the mark, as they were.
    """
    model = adapter.currentModel
    return bool(adapter._attempt(lambda: int(model.Extension.NeedsRebuild2)) == 0)


def current_geometry(adapter: Any) -> dict[str, Any] | None:
    """``geometry_mark``, or None unless it can vouch for a result."""
    mark = adapter._attempt(lambda: geometry_mark(adapter))
    return mark if readable(mark) else None


def _solves(adapter: Any) -> dict[str, dict[str, Any]]:
    memo = getattr(adapter, "_solved_geometry", None)
    if memo is None:
        memo = adapter._solved_geometry = {}
    return memo


def solved_geometry(adapter: Any, key: str) -> dict[str, Any] | None:
    """The geometry ``key`` was last solved for, or None when not known."""
    return _solves(adapter).get(key, {}).get("geometry")


def remember_solve(adapter: Any, key: str, geometry: dict[str, Any] | None) -> None:
    """Note a finished solve of ``key`` and the geometry it was for (or None)."""
    _solves(adapter)[key] = {"geometry": geometry, "since": None}


def note_since_solve(adapter: Any, key: str, what: str) -> None:
    """Note something after the solve that its results do not include."""
    solve = _solves(adapter).get(key)
    if solve is not None:
        solve["since"] = what


def forget_solve(adapter: Any, key: str) -> None:
    """Drop the solve noted for ``key``: a new study of that name starts."""
    _solves(adapter).pop(key, None)


def geometry_state(adapter: Any, key: str) -> tuple[str, str | None]:
    """``unchanged``, ``changed`` or ``unknown`` since the solve, and why unknown."""
    solve = _solves(adapter).get(key)
    if solve is None:
        return "unknown", "it was not solved in this session"
    if solve["geometry"] is None:
        return "unknown", "what it was solved for could not be established"
    now = current_geometry(adapter)
    if now is None:
        return "unknown", "the model's bodies could not be read"
    if not same_geometry(solve["geometry"], now):
        return "changed", None
    if not rebuilt(adapter):
        return "unknown", "the model is not known to be rebuilt"
    return "unchanged", None


def outdated_message(what: str, rerun: str) -> str:
    """The error for results of another geometry."""
    return (
        f"{what} results are out of date: the model's geometry is not the one they "
        f"were solved for, so they were not returned. Call {rerun}, then read them "
        "again."
    )


def check_results(adapter: Any, key: str, what: str, rerun: str) -> dict[str, str]:
    """What to say about results before they are returned.

    Args:
        adapter: A connected ``PyWin32Adapter``.
        key: What the solve was noted under.
        what: What was solved, to start a sentence: ``Study 'S'``.
        rerun: The call that solves it again.

    Returns:
        dict[str, str]: ``geometry_since_solve`` (``unchanged`` or ``unknown``)
        and, when there is something to warn of, ``freshness_note``.

    Raises:
        OutdatedResultsError: When the geometry is not the one solved.
    """
    state, why = geometry_state(adapter, key)
    if state == "changed":
        raise OutdatedResultsError(outdated_message(what, rerun))
    notes = []
    if why:
        notes.append(
            f"Whether the geometry changed since the solve is unknown ({why}): "
            f"after any change call {rerun} first"
        )
    since = _solves(adapter).get(key, {}).get("since")
    if since:
        notes.append(f"{since}: call {rerun} to include it")
    return {
        "geometry_since_solve": state,
        **({"freshness_note": ". ".join(notes)} if notes else {}),
    }
