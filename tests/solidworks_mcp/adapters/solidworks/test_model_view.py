"""The on-screen view (``model_view``), pure and over fake COM.

The fakes follow the 2026-12-07 probe (com-api-pitfalls #104):
``ShowNamedView2`` leaves a fixed ``Orientation3`` rotation per view;
``ViewZoomtofit2`` sets ``Scale2``; ``DisplayMode`` takes 1 to 5.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import model_view as mv

# ---- pure helpers ------------------------------------------------------------------


def test_view_request() -> None:
    assert mv.view_request(" Top ", "Shaded With Edges") == {
        "orientation": "top",
        "display_mode": "shaded_with_edges",
    }
    assert mv.view_request(None, None) == {"orientation": None, "display_mode": None}
    with pytest.raises(ValueError, match="orientation must be one of: front"):
        mv.view_request("sideways", None)
    with pytest.raises(ValueError, match="display_mode must be one of: wireframe"):
        mv.view_request(None, "glossy")


def test_reading_a_rotation() -> None:
    assert mv.orientation_name(mv.ROTATIONS["top"]) == "top"
    assert mv.orientation_name([0.5] * 9) == "custom"
    assert mv.orientation_name(None) is None and mv.orientation_name([1]) is None
    assert mv.toward_viewer(mv.ROTATIONS["top"]) == [0.0, 1.0, 0.0]
    assert mv.toward_viewer([1, 2]) is None
    assert mv.mode_name(3) == "hidden_lines_visible" and mv.mode_name(7) is None
    request = {"orientation": "top", "display_mode": None}
    assert mv.mismatch(request, {"orientation": "custom", "display_mode": "x"}) == [
        "orientation reads 'custom', not 'top'"
    ]


# ---- fake COM ----------------------------------------------------------------------


class _View:
    def __init__(self) -> None:
        self.rotation: list[float] = list(mv.ROTATIONS["dimetric"])
        self.Scale2 = 4.07
        self._mode = 5
        self.sticks = True

    @property
    def Orientation3(self) -> Any:  # noqa: N802
        return SimpleNamespace(ArrayData=[*self.rotation, 0, 0, 0, 1])

    @property
    def DisplayMode(self) -> int:  # noqa: N802
        return self._mode

    @DisplayMode.setter
    def DisplayMode(self, value: int) -> None:  # noqa: N802
        if self.sticks and 1 <= value <= 5:
            self._mode = value


class _Model:
    def __init__(self) -> None:
        self.ActiveView: Any = _View()
        self.turns = True

    def ShowNamedView2(self, name: str, code: int) -> None:  # noqa: N802
        if self.turns:
            view = next(k for k, c in mv.VIEW_CODES.items() if c == code)
            self.ActiveView.rotation = list(mv.ROTATIONS[view])
            self.ActiveView.Scale2 = 1.0

    def ViewZoomtofit2(self) -> None:  # noqa: N802
        self.ActiveView.Scale2 = 4.494642

    def GraphicsRedraw2(self) -> None:  # noqa: N802
        return None


class _Mixin(mv.SolidWorksModelViewMixin):
    def __init__(self) -> None:
        self.currentModel = _Model()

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
def adapter(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    return _Mixin()


@pytest.mark.asyncio
async def test_set_and_get(adapter: _Mixin) -> None:
    start = await adapter.get_view()
    top = await adapter.set_view("top", True, "wireframe")
    kept = await adapter.set_view(zoom_to_fit=False)

    assert start.data == {
        "orientation": "dimetric",
        "toward_viewer": [0.4, 0.515, 0.7581],
        "scale": 4.07,
        "display_mode": "shaded_with_edges",
    }
    assert top.data["orientation"] == "top"
    assert top.data["toward_viewer"] == [0.0, 1.0, 0.0]
    assert top.data["scale"] == 4.494642 and top.data["zoomed_to_fit"] is True
    assert top.data["display_mode"] == "wireframe"
    assert top.data["before"]["orientation"] == "dimetric"
    assert kept.data["orientation"] == "top" and kept.data["zoomed_to_fit"] is False


@pytest.mark.asyncio
async def test_refusals(adapter: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = await adapter.set_view("sideways")
    adapter.currentModel.turns = False
    unturned = await adapter.set_view("front")
    adapter.currentModel.ActiveView.sticks = False
    unchanged = await adapter.set_view(display_mode="shaded")
    adapter.currentModel.ActiveView = None
    no_view = await adapter.get_view()
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    drawing = await adapter.set_view("top")
    drawing_read = await adapter.get_view()
    adapter.currentModel = None
    no_model = await adapter.get_view()

    assert "orientation must be one of" in (bad.error or "")
    assert "did not set the view: orientation reads 'dimetric', not 'front'" in (
        unturned.error or ""
    )
    assert "display_mode reads 'shaded_with_edges', not 'shaded'" in (
        unchanged.error or ""
    )
    assert "gave no active view for the model" in (no_view.error or "")
    assert "the view turns a part or an assembly" in (drawing.error or "")
    assert "the view turns a part or an assembly" in (drawing_read.error or "")
    assert no_model.error == "No active model"


def test_an_unreadable_view(adapter: _Mixin) -> None:
    view = SimpleNamespace(Orientation3=None, Scale2="x", DisplayMode=9)

    assert mv._read(adapter, view) == {
        "orientation": None,
        "toward_viewer": None,
        "scale": None,
        "display_mode": None,
    }
