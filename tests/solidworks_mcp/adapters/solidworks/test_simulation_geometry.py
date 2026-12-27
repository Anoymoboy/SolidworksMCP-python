"""The geometry a mesh was made for (``simulation_geometry``), pure and over fake COM."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import part_features
from solidworks_mcp.adapters.solidworks import simulation_geometry as geo

#: ``IBody2.GetMassProperties(1.0)`` of a 100 x 20 x 10 mm bar with a hole:
#: centre of mass (m), volume, area, mass, then six inertia terms.
_BAR = [0.05, 0.01, 0.005, 1.9e-5, 6.4e-3, 1.9e-5,
        7.9e-10, 1.6e-8, 1.6e-8, 1e-24, -3e-25, 0.0]  # fmt: skip


def _mark(
    bodies: list[list[float]], place: list[float] | None = None, part: Any = None
) -> dict[str, Any]:
    return {"part": part, "items": {"a-1": {"place": place or [], "bodies": bodies}}}


def _with(index: int, value: float) -> list[float]:
    return [value if i == index else v for i, v in enumerate(_BAR)]


def test_a_body_that_only_moved_a_feature_is_not_the_same() -> None:
    before = _mark([_BAR])
    assert geo.same_geometry(before, _mark([list(_BAR)]))
    moved = _with(0, 0.05 + 1e-7)  # the hole 1 mm along: the centre moves 0.1 um
    assert not geo.same_geometry(before, _mark([moved]))
    for index, value in ((3, 1.9001e-5), (4, 6.41e-3), (7, 1.601e-8), (9, 1e-12)):
        assert not geo.same_geometry(before, _mark([_with(index, value)]))
    assert not geo.same_geometry(before, _mark([_BAR, _BAR]))
    assert not geo.same_geometry(before, _mark([_BAR], part={"volume_mm3": 1.0}))
    assert not geo.same_geometry(before, {"part": None, "items": {}})


def test_the_noise_of_a_rebuild_is_the_same_geometry() -> None:
    noisy = [v * (1 + 2e-13) for v in _BAR]
    noisy[9:] = [-2e-24, 0.0, 1e-25]  # what a zero product of inertia reads
    assert geo.same_geometry(_mark([_BAR]), _mark([noisy]))
    place = [1.0, 0.0, 0.0, 0.02]
    assert geo.same_geometry(
        _mark([_BAR], place), _mark([_BAR], [1.0, 1e-12, 0.0, 0.02 + 1e-10])
    )
    assert not geo.same_geometry(
        _mark([_BAR], place), _mark([_BAR], [1.0, 0.0, 0.0, 0.0201])
    )
    assert not geo.same_geometry(_mark([_BAR], place), _mark([_BAR], []))
    # Bodies whose properties cannot be read compare by what there is.
    assert geo.same_geometry(_mark([[]]), _mark([[]]))
    assert not geo.same_geometry(_mark([_BAR]), _mark([[]]))


def _attempt(fn: Any, default: Any = None) -> Any:
    try:
        return fn()
    except Exception:  # noqa: BLE001 - mirror the adapter's _attempt
        return default


def _body(props: Any = _BAR) -> Any:
    return SimpleNamespace(GetMassProperties=lambda density: props)


def _adapter(doc_type: int, **members: Any) -> Any:
    model = SimpleNamespace(GetType=lambda: doc_type, **members)
    return SimpleNamespace(
        currentModel=model,
        _attempt=_attempt,
        _get_attr_or_call=lambda obj, name: getattr(obj, name)(),
    )


def test_the_mark_of_a_part(monkeypatch: pytest.MonkeyPatch) -> None:
    shape = {"volume_mm3": 19000.0, "body_count": 1, "box_size_mm": [100, 20, 10]}
    monkeypatch.setattr(part_features, "snapshot", lambda adapter: dict(shape))
    asked: list[Any] = []

    def bodies(kind: int, visible_only: bool) -> list[Any]:
        asked.append((kind, visible_only))
        return [_body(), _body(None)]

    mark = geo.geometry_mark(_adapter(1, GetBodies2=bodies))
    assert mark == {
        "part": shape,
        "items": {"": {"place": [], "bodies": [_BAR, []]}},
    }
    assert asked == [(0, False)]  # solids, hidden ones too: they are in the study
    # Without readable bodies the volume and size are still compared.
    plain = geo.geometry_mark(_adapter(1))
    assert plain == {"part": shape, "items": {"": {"place": [], "bodies": []}}}

    def unreadable(adapter: Any) -> dict[str, Any]:
        raise RuntimeError("no part")

    monkeypatch.setattr(part_features, "snapshot", unreadable)
    assert geo.geometry_mark(_adapter(1)) is None


def test_the_mark_of_an_assembly() -> None:
    place = [1.0, 0, 0, 0, 1.0, 0, 0, 0, 1.0, 0.02, 0, 0, 1.0, 0, 0, 0]
    asked: list[bool] = []
    bar = SimpleNamespace(
        Name2="sub-1/bar-1",
        Transform2=SimpleNamespace(ArrayData=place),
        GetBodies2=lambda kind: (_body(),),
    )
    suppressed = SimpleNamespace(Name2="pin-1", GetBodies2=lambda kind: None)
    nameless = SimpleNamespace()

    def components(top_only: bool) -> tuple[Any, ...]:
        asked.append(top_only)
        return (bar, suppressed, nameless)

    mark = geo.geometry_mark(_adapter(2, GetComponents=components))
    assert mark == {
        "part": None,
        "items": {
            "sub-1/bar-1": {"place": place, "bodies": [_BAR]},
            "pin-1": {"place": [], "bodies": []},
            "2": {"place": [], "bodies": []},
        },
    }
    assert asked == [False]  # parts inside subassemblies move too
    assert geo.geometry_mark(_adapter(2, GetComponents=lambda top: None)) is None
