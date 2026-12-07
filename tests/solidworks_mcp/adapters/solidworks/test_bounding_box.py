"""A bounding box reference feature (``bounding_box``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #100): type 1 is the
best fit, type 0 fits to the plane selected first; the size is read from the
active configuration's "Total Bounding Box ..." properties; a part holds one
box.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import bounding_box as bb
from solidworks_mcp.adapters.solidworks import (
    documentation,
    io,
    part_features,
    simulation,
)

# ---- pure helpers ------------------------------------------------------------------


def test_plane_request() -> None:
    assert bb.plane_request(None) is None
    assert bb.plane_request(" top ") == "Top Plane"
    assert bb.plane_request("RIGHT") == "Right Plane"
    assert bb.plane_request("Plane1") == "Plane1"
    for bad in ("", "  ", 3):
        with pytest.raises(ValueError, match="bounding box plane is a plane's name"):
            bb.plane_request(bad)


def test_number_and_sizes() -> None:
    assert bb.number("1,234.5") == 1234.5
    assert bb.number("") is None and bb.number(None) is None
    assert bb.sizes(
        {
            "Total Bounding Box Length": "40",
            "Total Bounding Box Width": "10",
            "Total Bounding Box Thickness": "5",
        }
    ) == {
        "length_mm": 40.0,
        "width_mm": 10.0,
        "thickness_mm": 5.0,
        "volume_mm3": None,
    }


# ---- fake COM ----------------------------------------------------------------------


class _Feature:
    def __init__(self, name: str, kind: str, after: _Feature | None = None) -> None:
        self.Name = name
        self.kind = kind
        self.after = after

    def GetTypeName2(self) -> str:  # noqa: N802
        return self.kind

    def GetNextFeature(self) -> Any:  # noqa: N802
        return self.after


class _State:
    def __init__(self) -> None:
        self.tree: list[_Feature] = [_Feature("Boss-Extrude1", "Extrusion")]
        self.selected: list[tuple[str, int]] = []
        self.calls: list[tuple[int, bool, bool]] = []
        self.builds = True
        self.props: dict[str, str] = {}
        self.sizes = {"Length": "40", "Width": "10", "Thickness": "5", "Volume": "2000"}


class _Manager:
    def __init__(self, st: _State) -> None:
        self.st = st

    def InsertGlobalBoundingBox(self, kind, hidden, surfaces, status):  # noqa: N802, ANN001, ANN201
        st = self.st
        st.calls.append((kind, hidden, surfaces))
        if not st.builds or (kind == bb.CUSTOM_PLANE and not st.selected):
            status.value = 1
            return None
        feature = _Feature("Bounding Box", bb.FEATURE_TYPE)
        st.tree[-1].after = feature
        st.tree.append(feature)
        st.props = {f"Total Bounding Box {k}": v for k, v in st.sizes.items()}
        return feature


class _Status:
    value = 0


class _Config:
    Name = "Default"


class _ConfigManager:
    ActiveConfiguration = _Config()


class _Ext:
    def CustomPropertyManager(self, config: str) -> str:  # noqa: N802
        return config


class _Model:
    def __init__(self, st: _State) -> None:
        self.st = st
        self.FeatureManager = _Manager(st)
        self.ConfigurationManager = _ConfigManager()
        self.Extension = _Ext()

    def FirstFeature(self) -> Any:  # noqa: N802
        return self.st.tree[0]

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.st.selected.clear()

    def ForceRebuild3(self, top: bool) -> bool:  # noqa: N802
        return True


class _Mixin(bb.SolidWorksBoundingBoxMixin):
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
    state = _State()
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(simulation, "_part_problem", lambda adapter, op: None)
    monkeypatch.setattr(io, "_byref_int", _Status)

    def select(adapter: Any, name: str, mark: int, append: bool) -> None:
        if name not in ("Top Plane", "Front Plane", "Right Plane"):
            raise LookupError(f"No reference plane named {name!r}.")
        state.selected.append((name, mark))

    monkeypatch.setattr(part_features, "_select_plane", select)
    monkeypatch.setattr(
        documentation,
        "_read_custom_property",
        lambda adapter, config, name: ("link", state.props.get(name, "")),
    )
    return state


@pytest.mark.asyncio
async def test_best_fit_and_plane(st: _State) -> None:
    best = await _Mixin(st).add_bounding_box()
    st.tree = st.tree[:1]
    st.tree[0].after = None
    st.sizes = {
        "Length": "39.64",
        "Width": "28.66",
        "Thickness": "5",
        "Volume": "5680.61",
    }
    square = await _Mixin(st).add_bounding_box("top", True, True)

    assert best.data == {
        "name": "Bounding Box",
        "fit": "best_fit",
        "include_hidden_bodies": False,
        "include_surfaces": False,
        "length_mm": 40.0,
        "width_mm": 10.0,
        "thickness_mm": 5.0,
        "volume_mm3": 2000.0,
    }
    assert square.data["fit"] == "Top Plane"
    assert square.data["volume_mm3"] == 5680.61
    assert st.calls == [(bb.BEST_FIT, False, False), (bb.CUSTOM_PLANE, True, True)]


@pytest.mark.asyncio
async def test_refusals(st: _State, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Mixin(st)

    blank = await adapter.add_bounding_box("  ")
    unknown = await adapter.add_bounding_box("Plane9")
    st.builds = False
    unbuilt = await adapter.add_bounding_box("Top Plane")
    st.builds = True
    st.sizes["Volume"] = ""
    unread = await adapter.add_bounding_box()
    second = await adapter.add_bounding_box()
    monkeypatch.setattr(
        simulation,
        "_part_problem",
        lambda adapter, op: AdapterResult(
            status=AdapterResultStatus.ERROR, error=f"{op} needs a part"
        ),
    )
    drawing = await adapter.add_bounding_box()

    assert "bounding box plane is a plane's name" in (blank.error or "")
    assert "No reference plane named 'Plane9'" in (unknown.error or "")
    assert (
        "did not add the bounding box (status 1); the part needs a solid body "
        "and Top Plane must be a plane."
    ) in (unbuilt.error or "")
    assert "added Bounding Box but its size did not read back" in (unread.error or "")
    assert "already has a bounding box (Bounding Box)" in (second.error or "")
    assert drawing.error == "add_bounding_box needs a part"


@pytest.mark.asyncio
async def test_best_fit_that_does_not_build(st: _State) -> None:
    st.builds = False

    result = await _Mixin(st).add_bounding_box()

    assert result.error.endswith("the part needs a solid body.")
