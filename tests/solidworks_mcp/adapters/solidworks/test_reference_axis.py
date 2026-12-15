"""A reference axis off the origin (``reference_axis``), pure and over fake COM.

The fakes follow the 2026-12-15 probe (com-api-pitfalls #123): one selected
3D-sketch line and ``InsertAxis2(True)`` make an axis along it, and
``GetRefAxisParams`` reads it back as two points in metres.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import reference_axis as ra

# ---- pure helpers ------------------------------------------------------------------


def test_axis_request() -> None:
    assert ra.axis_request("z") is None
    assert ra.axis_request("x", [1, 2, 3]) == ([1.0, 2.0, 3.0], [51.0, 2.0, 3.0])
    assert ra.axis_request("-Y", [0, 0, 0]) == ([0.0, 0.0, 0.0], [0.0, 50.0, 0.0])
    start, end = ra.axis_request(through_mm=[0, 0, 0], direction=[0, 3, 4])
    assert end == pytest.approx([0.0, 30.0, 40.0])
    assert ra.axis_request(through_mm=[0, 0, 0], to_mm=[5, 5, 5]) == (
        [0.0, 0.0, 0.0],
        [5.0, 5.0, 5.0],
    )
    for kwargs, message in (
        ({}, "Give reference"),
        ({"reference": " "}, "Give reference"),
        ({"direction": [1, 0, 0]}, "need through_mm"),
        ({"to_mm": [1, 0, 0]}, "need through_mm"),
        ({"through_mm": [0, 0, 0]}, r"exactly one of .*\(a second point\)\.$"),
        (
            {"through_mm": [0, 0, 0], "reference": "x", "to_mm": [1, 0, 0]},
            "got reference, to_mm",
        ),
        ({"through_mm": [0, 0], "reference": "x"}, "through_mm must be"),
        ({"through_mm": [0, 0, True], "reference": "x"}, "through_mm must be"),
        ({"through_mm": [0, 0, float("inf")], "reference": "x"}, "through_mm must"),
        ({"through_mm": [0, 0, 0], "reference": "w"}, "Unknown axis reference 'w'"),
        ({"through_mm": [0, 0, 0], "direction": [0, 0, 0]}, "direction must not"),
        ({"through_mm": [1, 1, 1], "to_mm": [1, 1, 1]}, "must not be zero length"),
    ):
        with pytest.raises(ValueError, match=message):
            ra.axis_request(**kwargs)


def test_read_back() -> None:
    shown = ra.read_back([0.01, 0.02, 0.0, 0.01, 0.02, 0.05], [10, 20, 5], [10, 20, 55])

    assert shown == {
        "through_mm": [10.0, 20.0, 5.0],
        "direction": [0.0, 0.0, 1.0],
        "start_mm": [10.0, 20.0, 0.0],
        "end_mm": [10.0, 20.0, 50.0],
    }
    reversed_ = ra.read_back([0, 0, 0.05, 0, 0, 0], [0, 0, 0], [0, 0, 50])
    assert reversed_["direction"] == [0.0, 0.0, 1.0]
    with pytest.raises(RuntimeError, match="not through \\[0.0, 5.0, 0.0\\]"):
        ra.read_back([0, 0, 0, 0, 0, 0.05], [0, 5, 0], [0, 5, 50])
    with pytest.raises(RuntimeError, match="not through"):
        ra.read_back([0, 0, 0, 0, 0, 0.05], [0, 0, 0], [50, 0, 0])
    for bad in (None, [1, 2], ["a"] * 6):
        with pytest.raises(RuntimeError, match="position can't be read"):
            ra.read_back(bad, [0, 0, 0], [0, 0, 50])


# ---- fake COM ----------------------------------------------------------------------


class _Feature:
    def __init__(self, name: str, kind: str, params: Any = None) -> None:
        self.Name, self.kind, self.params = name, kind, params
        self.selectable = True

    def GetTypeName2(self) -> str:  # noqa: N802
        return self.kind

    def GetSpecificFeature2(self) -> Any:  # noqa: N802
        return self

    def GetRefAxisParams(self) -> Any:  # noqa: N802
        return self.params

    def Select2(self, append: bool, mark: int) -> bool:  # noqa: N802
        return self.selectable


class _Extension:
    def __init__(self, model: _Model) -> None:
        self.model = model

    def SelectByID2(self, name: str, kind: str, *rest: Any) -> bool:  # noqa: N802
        self.model.calls.append(("select", name, kind))
        return self.model.pickable


class _Model:
    def __init__(self) -> None:
        self.calls: list[Any] = []
        self.tree: list[_Feature] = [_Feature("3DSketch1", "3DProfileFeature")]
        self.Extension = _Extension(self)
        self.pickable = True
        self.make = "RefAxis"
        self.params: Any = [0.01, 0.02, 0.0, 0.01, 0.02, 0.05]

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.calls.append("clear")

    def InsertAxis2(self, auto: bool) -> bool:  # noqa: N802
        self.tree.append(_Feature("Axis1", self.make, self.params))
        return True

    def FeatureByPositionReverse(self, i: int) -> Any:  # noqa: N802
        return self.tree[-1 - i]

    def BlankSketch(self) -> None:  # noqa: N802
        self.calls.append("blank")


class _Adapter:
    def __init__(self) -> None:
        self.currentModel: Any = _Model()
        self.calls: list[Any] = []
        self.fail: str | None = None

    async def _step(self, name: str, data: Any = None) -> Any:
        self.calls.append(name)
        if self.fail == name:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=f"{name} no")
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    async def create_3d_sketch(self) -> Any:
        return await self._step("open", "3DSketch1")

    async def add_3d_line(self, start: list[float], end: list[float]) -> Any:
        return await self._step("line", {"segment_name": "Line1"})

    async def exit_sketch(self) -> Any:
        return await self._step("close")

    async def delete_feature(self, name: str) -> Any:
        return await self._step(f"delete {name}")

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def adapter(monkeypatch: pytest.MonkeyPatch) -> _Adapter:
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.component_patterns._null",
        lambda: "<null>",
    )
    return _Adapter()


@pytest.mark.asyncio
async def test_an_axis_through_a_point(adapter: _Adapter) -> None:
    result = await ra.create_axis_through(adapter, [10, 20, 0], [10, 20, 50])

    assert result.data == {
        "name": "Axis1",
        "reference": "line",
        "sketch": "3DSketch1",
        "through_mm": [10.0, 20.0, 0.0],
        "direction": [0.0, 0.0, 1.0],
        "start_mm": [10.0, 20.0, 0.0],
        "end_mm": [10.0, 20.0, 50.0],
    }
    assert adapter.calls == ["open", "line", "close"]
    assert (
        "select",
        "Line1@3DSketch1",
        "EXTSKETCHSEGMENT",
    ) in adapter.currentModel.calls
    assert "blank" in adapter.currentModel.calls


@pytest.mark.asyncio
async def test_a_sketch_that_cannot_be_hidden_still_gives_the_axis(
    adapter: _Adapter,
) -> None:
    adapter.currentModel.tree[0].selectable = False

    result = await ra.create_axis_through(adapter, [10, 20, 0], [10, 20, 50])

    assert result.data["name"] == "Axis1"
    assert "blank" not in adapter.currentModel.calls


@pytest.mark.asyncio
async def test_failures_remove_the_sketch(adapter: _Adapter) -> None:
    model = adapter.currentModel
    model.pickable = False
    unpicked = await ra.create_axis_through(adapter, [0, 0, 0], [0, 0, 50])
    model.pickable, model.make = True, "Sketch"
    no_axis = await ra.create_axis_through(adapter, [0, 0, 0], [0, 0, 50])
    model.make, model.params = "RefAxis", [0, 0, 0, 0.05, 0, 0]
    elsewhere = await ra.create_axis_through(adapter, [0, 0, 0], [0, 0, 50])
    adapter.fail = "line"
    no_line = await ra.create_axis_through(adapter, [0, 0, 0], [0, 0, 50])
    adapter.fail = "close"
    not_closed = await ra.create_axis_through(adapter, [0, 0, 0], [0, 0, 50])
    adapter.fail = "open"
    not_opened = await ra.create_axis_through(adapter, [0, 0, 0], [0, 0, 50])
    adapter.currentModel = None
    no_model = await ra.create_axis_through(adapter, [0, 0, 0], [0, 0, 50])

    assert "did not select Line1@3DSketch1" in (unpicked.error or "")
    assert "made no axis from the sketch line" in (no_axis.error or "")
    assert "not through [0.0, 0.0, 0.0] along [0.0, 0.0, 1.0]" in (
        elsewhere.error or ""
    )
    assert no_line.error == "line no" and not_closed.error == "close no"
    assert not_opened.error == "open no"
    assert no_model.error == "No active model"
    assert adapter.calls.count("delete 3DSketch1") == 5


# ---- the features mixin, the mock and the tool -------------------------------------


@pytest.mark.asyncio
async def test_the_mixin_routes_by_request(monkeypatch: pytest.MonkeyPatch) -> None:
    from solidworks_mcp.adapters.solidworks import features

    seen: list[Any] = []

    async def _through(adapter: Any, start: Any, end: Any) -> Any:
        seen.append((start, end))
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"name": "Axis1"})

    monkeypatch.setattr(ra, "create_axis_through", _through)
    monkeypatch.setattr(
        features, "_create_axis_impl", lambda adapter, ref: ("origin", ref)
    )
    mixin = features.SolidWorksFeaturesMixin()

    line = await mixin.create_axis("x", [1, 2, 3])
    origin = await mixin.create_axis("z")
    bad = await mixin.create_axis(through_mm=[0, 0, 0])

    assert line.data == {"name": "Axis1"}
    assert seen == [([1.0, 2.0, 3.0], [51.0, 2.0, 3.0])]
    assert origin == ("origin", "z")
    assert "exactly one of" in (bad.error or "")


@pytest.mark.asyncio
async def test_the_mock_places_the_axis() -> None:
    from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter

    adapter = MockSolidWorksAdapter({})
    await adapter.connect()
    await adapter.create_part()

    placed = await adapter.create_axis(through_mm=[10, 0, 0], to_mm=[10, 0, 30])
    bad = await adapter.create_axis("x", [0, 0, 0], [1, 0, 0])

    assert placed.data["name"] == "Axis1" and placed.data["reference"] == "line"
    assert placed.data["direction"] == [0.0, 0.0, 1.0]
    assert placed.data["start_mm"] == [10.0, 0.0, 0.0]
    assert "got reference, direction" in (bad.error or "")


@pytest.mark.asyncio
async def test_the_tool(mcp_server, mock_adapter, mock_config) -> None:  # noqa: ANN001
    from solidworks_mcp.tools.modeling import CreateAxisInput, register_modeling_tools

    await register_modeling_tools(mcp_server, mock_adapter, mock_config)
    tool = next(t.fn for t in await mcp_server.list_tools() if t.name == "create_axis")
    await mock_adapter.create_part()

    placed = await tool({"through_mm": [10, 20, 0], "reference": "z"})
    origin = await tool({"reference": "y"})

    assert placed["message"] == (
        "Created Axis1 through [10.0, 20.0, 0.0] mm along [0.0, 0.0, 1.0]"
    )
    assert placed["axis"]["end_mm"] == [10.0, 20.0, 50.0]
    assert origin["message"] == "Created y axis"
    with pytest.raises(ValueError, match="need through_mm"):
        CreateAxisInput(reference="x", to_mm=[1, 0, 0])


def test_the_errors_classify() -> None:
    from solidworks_mcp.tools.error_classifier import ErrorClassifier

    classifier = ErrorClassifier()

    for message, kind in (
        (
            "direction and to_mm need through_mm: the point the axis passes",
            "invalid_input",
        ),
        ("With through_mm give exactly one of reference", "invalid_input"),
        ("through_mm must be [x, y, z], three numbers.", "invalid_input"),
        ("direction must not be zero length.", "invalid_input"),
        ("SOLIDWORKS did not select Line1@3DSketch1 for the axis.", "operation_failed"),
        ("SOLIDWORKS made no axis from the sketch line.", "operation_failed"),
        ("SOLIDWORKS put the axis through [0, 0, 0]", "operation_failed"),
        (
            "SOLIDWORKS made the axis but its position can't be read.",
            "operation_failed",
        ),
    ):
        found = classifier.classify(message)
        assert found.error_type == kind, message
        assert "through_mm" in found.hint or "create the axis again" in found.hint
