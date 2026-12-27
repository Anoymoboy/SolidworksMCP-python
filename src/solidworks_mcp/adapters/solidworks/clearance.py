"""Assembly clearance and sampled mate motion. No COM handles span a rebuild."""

from __future__ import annotations

import math
from itertools import combinations
from typing import Any

from ..base import AdapterResult, AdapterResultStatus
from .component_mass import pick, within
from .mates import unknown_mate
from .simulation import _invalid


def _data(result: Any) -> Any:
    if not result.is_success:
        raise RuntimeError(result.error)
    return result.data


def _targets(a: str, b: str | list[str]) -> list[str]:
    others = [b] if isinstance(b, str) else b
    if not others or any(
        not n.strip() or n.strip().casefold() == a.strip().casefold() for n in others
    ):
        raise ValueError("Invalid clearance or sweep. Give distinct component names.")
    return [n.strip() for n in others]


def _gap(a: str, b: str, d: float, p: Any, q: Any) -> dict[str, Any]:
    touching = d <= 1e-7
    result = {
        "components": [a, b],
        "clearance_mm": 0.0 if touching else round(d, 6),
        "point_a_mm": p,
        "point_b_mm": q,
        "touching_or_overlapping": touching,
    }
    if touching:
        result["hint"] = "Use check_interference to distinguish overlap from contact."
    return result


async def _contacts(adapter: Any, coincident: bool) -> list[list[str]]:
    """The component pairs that overlap, and with ``coincident`` those that touch.

    ``mock_blocks`` asks the mock adapter to answer from its block geometry;
    SOLIDWORKS ignores it.
    """
    data = _data(
        await adapter.check_interference(
            {"coincident": coincident, "include_multibody": False, "mock_blocks": True}
        )
    )
    pairs = [item["components"] for item in data["interferences"]]
    if data["interference_count"] != len(pairs) or any(len(pair) < 2 for pair in pairs):
        raise RuntimeError("Clearance unavailable. Incomplete interference pairs.")
    return pairs


async def measure(adapter: Any, a: str, b: str | list[str]) -> Any:
    """ClosestDistance supplies both point arrays, which IMeasure lacks."""
    from .io import _byref_variant

    try:
        targets = _targets(a, b)
        overlaps = await _contacts(adapter, False)
    except (ValueError, RuntimeError) as exc:
        return _invalid(str(exc))

    def closest() -> dict[str, Any]:
        first, left = adapter._component_named(a.strip())
        gaps = []
        for name in targets:
            second, right = adapter._component_named(name)
            if any(
                any(within(n, [first]) for n in pair)
                and any(within(n, [second]) for n in pair)
                for pair in overlaps
            ):
                # A volume intersection has no unique pair of surface points.
                gaps.append(_gap(first, second, 0, None, None))
                continue
            p, q = _byref_variant(), _byref_variant()
            distance = float(adapter.currentModel.ClosestDistance(left, right, p, q))
            if distance < 0 or not math.isfinite(distance):
                raise RuntimeError(f"Clearance unavailable for {first} and {second}.")
            points = []
            for point in (p.value, q.value):
                if not point or len(point) != 3 or not all(map(math.isfinite, point)):
                    raise RuntimeError("Clearance unavailable. Missing closest point.")
                points.append([1000 * x for x in point])
            gaps.append(_gap(first, second, 1000 * distance, *points))
        return min(gaps, key=lambda gap: gap["clearance_mm"])

    return adapter._mate_op("measure_clearance", closest)


def _boxes(adapter: Any) -> dict[str, list[float]]:
    """Mock 40 x 30 x 20 blocks. Mate the facing Z surfaces or swing a 50 mm link."""
    from .component_transform import describe

    centers = {
        name: describe(*adapter._mock_component(name)[1], [20, 15, 10])["center_mm"]
        for name in adapter._components
    }
    for mate in adapter._mates:
        a, b = mate["components"]
        if a not in centers or b not in centers:
            continue
        x, y, z = centers[a]
        if mate["mate_type"] == "distance":
            centers[b] = [
                x,
                y,
                z + 20 + (-1 if mate["flipped"] else 1) * mate["distance"],
            ]
        elif mate["mate_type"] == "angle":
            theta = math.radians(mate["angle"])
            centers[b] = [x + 50 * math.sin(theta), y, z + 50 * (1 - math.cos(theta))]
    return centers


def _box_gap(centers: dict[str, list[float]], a: str, b: str) -> dict[str, Any]:
    p, q = [], []
    for x, y, r in zip(centers[a], centers[b], (20, 15, 10), strict=True):
        common = max(x, y) - r
        p.append(min(x + r, common))
        q.append(min(y + r, common))
    return _gap(a, b, math.dist(p, q), p, q)


async def mock_measure(adapter: Any, a: str, b: str | list[str]) -> Any:
    """Measure axis-aligned mock blocks."""
    guard = adapter._mock_doc_error({"Assembly"}, "measure_clearance")
    if guard is not None:
        return guard
    centers = _boxes(adapter)
    try:
        first, *others = pick(list(centers), [a.strip(), *_targets(a, b)])
    except (ValueError, LookupError) as exc:
        return _invalid(str(exc))
    gaps = [_box_gap(centers, first, other) for other in others]
    return AdapterResult(
        status=AdapterResultStatus.SUCCESS,
        data=min(gaps, key=lambda gap: gap["clearance_mm"]),
    )


def _box_overlap(centers: dict[str, list[float]], a: str, b: str) -> bool:
    """Two mock blocks share volume (touching faces do not count)."""
    return all(
        abs(x - y) < 2 * r - 1e-7
        for x, y, r in zip(centers[a], centers[b], (20, 15, 10), strict=True)
    )


def mock_interference(adapter: Any, options: dict[str, Any]) -> Any:
    """The mock blocks that overlap and, with ``coincident``, those that touch."""
    centers = _boxes(adapter)
    contact = bool(options.get("coincident"))
    hits = [
        {"components": [a, b]}
        for a, b in combinations(centers, 2)
        if (
            _box_gap(centers, a, b)["touching_or_overlapping"]
            if contact
            else _box_overlap(centers, a, b)
        )
    ]
    try:
        wanted = set(pick(list(centers), options.get("components") or []))
    except LookupError as exc:
        return _invalid(str(exc))
    hits = [hit for hit in hits if not wanted or wanted.intersection(hit["components"])]
    return AdapterResult(
        status=AdapterResultStatus.SUCCESS,
        data={
            "interferences": hits,
            "interference_count": len(hits),
            "interference_found": bool(hits),
            "coincident_treated_as_interference": contact,
            "scope": sorted(wanted) if wanted else "whole assembly",
            "tolerance_applied": None,
            "mock_geometry": "40 x 30 x 20 mm blocks",
        },
    )


async def _read(adapter: Any, name: str) -> dict[str, Any]:
    mates = _data(await adapter.list_mates())["mates"]
    for mate in mates:
        if mate["name"].casefold() == name.strip().casefold():
            return mate
    raise LookupError(unknown_mate(name, [m["name"] for m in mates]))


async def _set(
    adapter: Any, original: dict[str, Any], key: str, value: float
) -> dict[str, Any]:
    name = original["name"]
    flipped = bool(original["flipped"]) ^ (value < 0)
    # Set the magnitude first so a move past zero flips a nonzero distance.
    current = _data(
        await adapter.edit_mate(name, configurations="this", **{key: abs(value)})
    )["mate"]
    if current["flipped"] != flipped:
        _data(await adapter.edit_mate(name, flip=True))
    after = await _read(adapter, name)
    if (
        after["flipped"] != flipped
        or after[key] is None
        or abs(after[key] - abs(value)) > 1e-6
    ):
        raise RuntimeError(
            f"{name} read back {after[key]} with flip {after['flipped']} after requesting {value}."
        )
    return after


async def sweep(
    adapter: Any,
    name: str,
    start: float,
    end: float,
    steps: int,
    components: list[str] | None,
    clearance_pairs: list[tuple[str, str]] | None,
    count_contact: bool = True,
) -> Any:
    """Drive the same edit, rebuild and inspection paths on both adapters.

    With ``count_contact`` a collision is any contact; without it only an
    overlap is, so parts that slide on each other can be swept.
    """
    if (
        type(steps) is not int
        or not 2 <= steps <= 100
        or not all(map(math.isfinite, (start, end)))
    ):
        return _invalid(
            "Invalid clearance or sweep. Give finite endpoints and 2 to 100 steps."
        )
    pairs = clearance_pairs or []
    try:
        original = await _read(adapter, name)
        key = "distance_mm" if original["type"] == "distance" else "angle_deg"
        if (
            original["suppressed"]
            or original[key] is None
            or original["flipped"] is None
        ):
            return _invalid(
                "Invalid clearance or sweep. Use an active distance or angle mate with a readable value and flip."
            )
        if key == "angle_deg" and not (
            0 < min(start, end) <= max(start, end) <= 180 and original[key] > 0
        ):
            return _invalid(
                "Invalid clearance or sweep. Angles must be above 0 and at most 180 degrees."
            )
        names = _data(await adapter.list_components())
        scope = set(pick(names, components))
        if len(scope) < 2:
            return _invalid(
                "Invalid clearance or sweep. Select at least two components."
            )
        for a, b in pairs:
            pick(names, [a, *_targets(a, b)])
    except (RuntimeError, ValueError, LookupError) as exc:
        return _invalid(str(exc))

    rows = []
    first = None
    worst = None
    failure = None
    try:
        for i in range(steps):
            value = end if i == steps - 1 else start + (end - start) * i / (steps - 1)
            await _set(adapter, original, key, value)
            hits = [
                pair
                for pair in await _contacts(adapter, count_contact)
                if components is None or all(within(n, scope) for n in pair)
            ]
            gaps = [_data(await adapter.measure_clearance(a, b)) for a, b in pairs]
            for gap in gaps:
                if worst is None or gap["clearance_mm"] < worst["clearance_mm"]:
                    worst = {**gap, "value": value, "step": i + 1}
            if first is None and (
                hits
                or count_contact
                and any(
                    g["touching_or_overlapping"]
                    and all(within(n, scope) for n in g["components"])
                    for g in gaps
                )
            ):
                first = value
            rows.append(
                {
                    "value": value,
                    "interference_count": len(hits),
                    "pairs": hits,
                    "clearances": gaps,
                }
            )
    except (RuntimeError, LookupError) as exc:
        failure = f"Mate sweep failed at {value}. {exc}"
    finally:
        try:
            restored = await _set(adapter, original, key, original[key])
        except (RuntimeError, LookupError) as exc:
            failure = f"Mate restoration failed for {name} at {original[key]}. {exc}. {failure or ''}"
    if failure:
        return _invalid(failure)
    return AdapterResult(
        status=AdapterResultStatus.SUCCESS,
        data={
            "steps": rows,
            "worst": worst,
            "first_collision": first,
            "restored": True,
            "restored_value": restored[key],
            "unit": "mm" if key == "distance_mm" else "deg",
            "contact_counted": count_contact,
        },
    )
