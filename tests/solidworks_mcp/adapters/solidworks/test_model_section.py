"""An on-screen section cut (``model_section``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #102):
``CreateSectionViewData`` then ``CreateSectionView``; ``GetSectionViewData("")``
reads the active section back and gives None once it is removed.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import model_section as ms

# ---- pure helpers ------------------------------------------------------------------


def test_section_request() -> None:
    assert ms.section_request(" front ", 5) == {
        "plane": "Front Plane",
        "offset_mm": 5.0,
    }
    assert ms.section_request("Plane1", None) == {"plane": "Plane1", "offset_mm": 0.0}
    for bad in ("", " ", None, 3):
        with pytest.raises(ValueError, match="section plane is a plane's name"):
            ms.section_request(bad, 0)
    for bad in ("x", float("nan"), float("inf")):
        with pytest.raises(ValueError, match="offset_mm must be a number"):
            ms.section_request("Top", bad)


# ---- fake COM ----------------------------------------------------------------------


class _State:
    def __init__(self) -> None:
        self.shown: Any = None
        self.keeps = True
        self.removes = True
        self.creates = True
        self.data = True
        self.drift = 0.0


class _Manager:
    def __init__(self, st: _State) -> None:
        self.st = st

    def CreateSectionViewData(self) -> Any:  # noqa: N802
        if not self.st.data:
            return None
        return SimpleNamespace(
            FirstPlane=None, FirstOffset=0.0, FirstReverseDirection=False
        )

    def CreateSectionView(self, data: Any) -> bool:  # noqa: N802
        if not self.st.creates:
            return False
        if self.st.keeps:
            data.FirstOffset += self.st.drift
            self.st.shown = data
        return True

    def GetSectionViewData(self, name: str) -> Any:  # noqa: N802
        assert name == ""
        return self.st.shown

    def RemoveSectionView(self) -> bool:  # noqa: N802
        if self.st.removes:
            self.st.shown = None
        return True


class _Model:
    def __init__(self, st: _State) -> None:
        self.ModelViewManager = _Manager(st)

    def FeatureByName(self, name: str) -> Any:  # noqa: N802
        if name in ("Top Plane", "Front Plane", "Right Plane"):
            return SimpleNamespace(Name=name)
        return None


class _Mixin(ms.SolidWorksModelSectionMixin):
    def __init__(self, st: _State) -> None:
        self.currentModel = _Model(st)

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
def st(monkeypatch: pytest.MonkeyPatch) -> _State:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    return _State()


@pytest.mark.asyncio
async def test_show_replace_and_clear(st: _State) -> None:
    adapter = _Mixin(st)

    first = await adapter.set_model_section("Right", 20)
    second = await adapter.set_model_section("Front Plane", 5, reverse=True)
    cleared = await adapter.clear_model_section()
    nothing = await adapter.clear_model_section()

    assert first.data == {
        "section": {"plane": "Right Plane", "offset_mm": 20.0, "reverse": False},
        "replaced": None,
    }
    assert second.data["replaced"]["plane"] == "Right Plane"
    assert second.data["section"] == {
        "plane": "Front Plane",
        "offset_mm": 5.0,
        "reverse": True,
    }
    assert cleared.data["removed"]["plane"] == "Front Plane"
    assert nothing.data == {"removed": None}


@pytest.mark.asyncio
async def test_refusals(st: _State, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Mixin(st)

    blank = await adapter.set_model_section(" ")
    unknown = await adapter.set_model_section("Plane9")
    st.data = False
    no_data = await adapter.set_model_section("Top")
    st.data, st.creates = True, False
    refused = await adapter.set_model_section("Top")
    st.creates, st.keeps = True, False
    dropped = await adapter.set_model_section("Top")
    st.keeps, st.drift = True, 0.001
    drifted = await adapter.set_model_section("Top", 1)
    st.removes = False
    stuck = await adapter.clear_model_section()
    st.shown = SimpleNamespace(
        FirstPlane=None, FirstOffset=None, FirstReverseDirection=None
    )
    st.removes = True
    planeless = await adapter.clear_model_section()
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    drawing = await adapter.set_model_section("Top")
    drawing_clear = await adapter.clear_model_section()
    adapter.currentModel = None
    no_model = await adapter.clear_model_section()

    assert "section plane is a plane's name" in (blank.error or "")
    assert "No reference plane named 'Plane9'" in (unknown.error or "")
    assert "gave no section view settings" in (no_data.error or "")
    assert "did not show the section on Top Plane" in (refused.error or "")
    assert "did not keep the section: it reads None" in (dropped.error or "")
    assert "did not keep the section" in (drifted.error or "")
    assert stuck.error.endswith("SOLIDWORKS did not take the section off.")
    assert planeless.data["removed"] == {
        "plane": None,
        "offset_mm": None,
        "reverse": False,
    }
    assert "a section cut shows a part or an assembly" in (drawing.error or "")
    assert "a section cut shows a part or an assembly" in (drawing_clear.error or "")
    assert no_model.error == "No active model"
