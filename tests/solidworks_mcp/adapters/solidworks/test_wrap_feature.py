"""Wrapping a sketch onto a face (``wrap_feature``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #98): the sketch
under mark 4 and the face under mark 1; type 0 embosses (adds volume), 1
debosses (removes it), 2 scribes (splits the face); a sketch that misses
the face still builds a feature that changes nothing.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import features, io, simulation
from solidworks_mcp.adapters.solidworks import part_features as pf
from solidworks_mcp.adapters.solidworks import wrap_feature as wf

# ---- pure helpers ------------------------------------------------------------------


def test_wrap_request() -> None:
    assert wf.wrap_request([0, 20, 30], "Emboss", 2) == {
        "face": [0.0, 20.0, 30.0],
        "kind": "emboss",
        "thickness_mm": 2.0,
    }
    assert wf.wrap_request(" face-3 ", "scribe", None)["thickness_mm"] == 0.0
    with pytest.raises(ValueError, match="kind must be 'emboss'"):
        wf.wrap_request("face-3", "engrave", 1)
    with pytest.raises(ValueError, match="thickness_mm must be a positive"):
        wf.wrap_request("face-3", "deboss", 0)
    with pytest.raises(ValueError, match="in face is neither a face_id"):
        wf.wrap_request([1, 2], "emboss", 1)


def test_wrong_way() -> None:
    assert wf.wrong_way("emboss", -1.0) and wf.wrong_way("deboss", 1.0)
    assert not wf.wrong_way("emboss", 210.0) and not wf.wrong_way("deboss", -190.0)
    assert not wf.wrong_way("emboss", None)


# ---- fake COM ----------------------------------------------------------------------


class _State:
    def __init__(self) -> None:
        self.volume = 75398.224
        self.faces = 3
        self.features: list[str] = ["Boss-Extrude1", "Sketch2"]
        self.sketches = ["Sketch1", "Sketch2"]
        self.effect = 1.0  # 1: as asked, 0: nothing, -1: the wrong way
        self.builds = True
        self.select_ok = True
        self.selected: list[tuple[Any, int]] = []
        self.calls: list[Any] = []


class _Manager:
    def __init__(self, st: _State) -> None:
        self.st = st

    def InsertWrapFeature2(self, kind, thickness, reverse, method, mesh):  # noqa: N802, ANN001, ANN201
        st = self.st
        st.calls.append((kind, round(thickness, 6), reverse, method, mesh))
        if not st.builds:
            return None
        st.features.append(f"Wrap{sum(f.startswith('Wrap') for f in st.features) + 1}")
        if kind == 2:
            st.faces += int(st.effect > 0)
        else:
            sign = 1.0 if kind == 0 else -1.0
            st.volume += sign * st.effect * 105000.0 * thickness
        return object()


class _Model:
    def __init__(self, st: _State) -> None:
        self.FeatureManager = _Manager(st)

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        pass

    def ForceRebuild3(self, top: bool) -> bool:  # noqa: N802
        return True


class _Mixin(wf.SolidWorksWrapMixin):
    def __init__(self, st: _State) -> None:
        self.currentModel = _Model(st)
        self._last_sketch_name = "Sketch2"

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
    monkeypatch.setattr(
        features, "_profile_feature_names", lambda adapter: list(state.sketches)
    )
    monkeypatch.setattr(
        features,
        "_select_named_feature",
        lambda adapter, name, mark, append: (
            state.selected.append((name, mark)) or state.select_ok
        ),
    )
    monkeypatch.setattr(features, "_feature_count", lambda adapter: len(state.features))
    monkeypatch.setattr(
        pf,
        "snapshot",
        lambda adapter: {"volume_mm3": round(state.volume, 4), "body_count": 1},
    )
    monkeypatch.setattr(
        pf,
        "newest_feature",
        lambda adapter: (
            (object(), state.features[-1]) if state.features else (None, None)
        ),
    )
    monkeypatch.setattr(
        pf, "delete_feature", lambda adapter, feature: state.features.pop()
    )

    def faces(adapter: Any, items: list[Any]) -> list[Any]:
        if items == ["nowhere"]:
            raise LookupError("Face 'nowhere' is not a face of the active part.")
        return ["face"]

    monkeypatch.setattr(pf, "resolve_faces", faces)
    monkeypatch.setattr(
        pf,
        "select_entities",
        lambda adapter, handles, mark, append: state.selected.append(
            (handles[0], mark)
        ),
    )
    monkeypatch.setattr(wf, "_face_count", lambda adapter: state.faces)
    return state


@pytest.mark.asyncio
async def test_emboss_deboss_and_scribe(st: _State) -> None:
    adapter = _Mixin(st)

    emboss = await adapter.add_wrap([0, 20, 30], "emboss", 2)
    deboss = await adapter.add_wrap([0, 20, 30], "deboss", 2, reverse=True)
    scribe = await adapter.add_wrap("face-3", "scribe", sketch="Sketch1")

    assert emboss.data["name"] == "Wrap1" and emboss.data["sketch"] == "Sketch2"
    assert emboss.data["change"]["volume_delta_mm3"] == pytest.approx(210.0)
    assert deboss.data["change"]["volume_delta_mm3"] == pytest.approx(-210.0)
    assert deboss.data["reverse"] is True
    assert scribe.data == {
        "name": "Wrap3",
        "sketch": "Sketch1",
        "kind": "scribe",
        "thickness_mm": 0.0,
        "reverse": False,
        "faces_before": 3,
        "faces_after": 4,
    }
    assert ("Sketch2", wf.SKETCH_MARK) in st.selected
    assert ("face", wf.FACE_MARK) in st.selected
    assert st.calls[0] == (0, 0.002, False, 0, 10)
    assert st.calls[2] == (2, 0.001, False, 0, 10)  # a scribe is sent 1 mm


@pytest.mark.asyncio
async def test_the_last_sketch_when_none_was_closed_here(st: _State) -> None:
    adapter = _Mixin(st)
    adapter._last_sketch_name = None

    result = await adapter.add_wrap("face-3")

    assert result.data["sketch"] == "Sketch2"


@pytest.mark.asyncio
async def test_refusals(st: _State, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter = _Mixin(st)

    bad = await adapter.add_wrap("face-3", "engrave")
    unknown_sketch = await adapter.add_wrap("face-3", sketch="Sketch9")
    no_face = await adapter.add_wrap("nowhere")
    st.select_ok = False
    unselected = await adapter.add_wrap("face-3")
    st.select_ok = True
    st.effect = 0.0
    nothing = await adapter.add_wrap("face-3")
    unsplit = await adapter.add_wrap("face-3", "scribe")
    st.effect = -1.0
    wrong = await adapter.add_wrap("face-3", "emboss")
    st.builds = False
    unbuilt = await adapter.add_wrap("face-3", "scribe")
    st.sketches = []
    adapter._last_sketch_name = None
    no_sketch = await adapter.add_wrap("face-3")
    monkeypatch.setattr(
        simulation,
        "_part_problem",
        lambda adapter, op: AdapterResult(
            status=AdapterResultStatus.ERROR, error=f"{op} needs a part"
        ),
    )
    drawing = await adapter.add_wrap("face-3")

    assert "kind must be 'emboss'" in (bad.error or "")
    assert "No sketch 'Sketch9' to wrap (sketches: Sketch1, Sketch2)" in (
        unknown_sketch.error or ""
    )
    assert "is not a face of the active part" in (no_face.error or "")
    assert "could not be selected" in (unselected.error or "")
    assert "built Wrap1 but it changed neither" in (nothing.error or "")
    assert "built Wrap1 but it split no face" in (unsplit.error or "")
    assert "the wrong way, so it was deleted" in (wrong.error or "")
    assert "did not build the wrap" in (unbuilt.error or "")
    assert "There is no sketch to wrap" in (no_sketch.error or "")
    assert drawing.error == "add_wrap needs a part"
    assert st.features == ["Boss-Extrude1", "Sketch2"]  # every failed wrap deleted


def test_face_count(monkeypatch: pytest.MonkeyPatch) -> None:
    from solidworks_mcp.adapters.solidworks import face_selection

    class _Selector:
        def __init__(self, adapter: Any) -> None:
            pass

        def faces(self) -> list[int]:
            return [1, 2, 3]

    monkeypatch.setattr(face_selection, "FaceEdgeSelector", _Selector)

    assert wf._face_count(object()) == 3
