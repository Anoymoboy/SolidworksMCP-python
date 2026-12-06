"""Notes on the 3D model (``model_notes``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #79): a note made
with a face selected gets a leader to it; annotations are listed with
``Extension.GetAnnotations`` and deleted with ``Select2`` then
``DeleteSelection2``.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io, model_notes, part_features

# ---- pure helpers ------------------------------------------------------------------


def test_note_request() -> None:
    made = model_notes.note_request(" A ", [1, 2, 3], (4, 5, 6))
    assert made == {
        "text": "A",
        "position_mm": [1.0, 2.0, 3.0],
        "face_point_mm": [4.0, 5.0, 6.0],
    }
    assert model_notes.note_request("A", [0, 0, 0])["face_point_mm"] is None
    with pytest.raises(ValueError, match="text must be"):
        model_notes.note_request(" ", [0, 0, 0])
    for bad in ([1, 2], [1, 2, True], [1, 2, float("inf")], "x"):
        with pytest.raises(ValueError, match="position_mm must be a model point"):
            model_notes.note_request("A", bad)


def test_names_and_describe() -> None:
    assert model_notes.annotation_name(" DetailItem1 ") == "DetailItem1"
    with pytest.raises(ValueError, match="name must be"):
        model_notes.annotation_name("")
    row = model_notes.describe("D1", 6, "A", (0.08, 0.05, 0.01), (2, 9), 1)
    assert row == {
        "name": "D1",
        "type": "note",
        "text": "A",
        "position_mm": [80.0, 50.0, 10.0],
        "attached_to": ["face", "type 9"],
        "leaders": 1,
    }
    bare = model_notes.describe(None, 99, None, None, None, None)
    assert bare["name"] is None and bare["type"] == "type 99" and bare["leaders"] == 0
    assert "the model has: none" in model_notes.unknown("X", [])


# ---- fake COM ----------------------------------------------------------------------


class _Note:
    def __init__(self, ann: _Ann, text: str) -> None:
        self.ann, self.text = ann, text

    def GetText(self) -> str:  # noqa: N802
        return self.text

    def GetAnnotation(self) -> _Ann:  # noqa: N802
        return self.ann


class _Ann:
    def __init__(self, doc: _Doc, name: str, text: str, attached: bool) -> None:
        self.doc, self.name, self.pos = doc, name, (0.0, 0.0, 0.0)
        self.attached = attached
        self.note = _Note(self, text)
        self.kind = 6

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetName(self) -> str:  # noqa: N802
        return self.name

    def GetPosition(self) -> Any:  # noqa: N802
        return self.pos

    def SetPosition(self, x: float, y: float, z: float) -> bool:  # noqa: N802
        self.pos = (x, y, z)
        return True

    def GetAttachedEntityTypes(self) -> Any:  # noqa: N802
        return (2,) if self.attached else None

    def GetLeaderCount(self) -> int:  # noqa: N802
        return 1 if self.attached else 0

    def GetSpecificAnnotation(self) -> _Note:  # noqa: N802
        return self.note

    def Select2(self, append: bool, mark: int) -> bool:  # noqa: N802
        self.doc.selected = self
        return not self.doc.stuck


class _Ext:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def GetAnnotations(self) -> Any:  # noqa: N802
        return tuple(self.doc.anns)

    def DeleteSelection2(self, opt: int) -> bool:  # noqa: N802
        if self.doc.selected in self.doc.anns:
            self.doc.anns.remove(self.doc.selected)
        return True


class _Face:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def Select4(self, append: bool, data: Any) -> bool:  # noqa: N802
        self.doc.face_selected = not self.doc.face_refuses
        return self.doc.face_selected


class _Doc:
    def __init__(self) -> None:
        self.anns: list[_Ann] = []
        self.Extension = _Ext(self)
        self.face_selected = self.face_refuses = self.stuck = False
        self.refuse = self.garble = self.loose = False
        self.selected: Any = None

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        self.face_selected = False

    def InsertNote(self, text: str) -> Any:  # noqa: N802
        if self.refuse:
            return None
        ann = _Ann(
            self,
            f"DetailItem{len(self.anns) + 1}",
            "x" if self.garble else text,
            self.face_selected and not self.loose,
        )
        self.anns.append(ann)
        return ann.note


class _Mixin(model_notes.SolidWorksModelNotesMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Doc()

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
def part(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setitem(sys.modules, "pythoncom", types.SimpleNamespace(VT_DISPATCH=9))
    client = types.SimpleNamespace(VARIANT=lambda kind, value: None)
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    monkeypatch.setattr(
        part_features,
        "resolve_faces",
        lambda adapter, items: [_Face(adapter.currentModel)],
    )
    return _Mixin()


@pytest.mark.asyncio
async def test_add_list_delete(part: _Mixin) -> None:
    pointed = await part.add_model_note("MACHINE", [80, 50, 10], [30, 20, 10])
    free = await part.add_model_note("PN 1042", [-20, 0, 0])
    listed = await part.list_model_annotations()
    gone = await part.delete_model_annotation("detailitem2")

    assert pointed.data["attached_to"] == ["face"] and pointed.data["leaders"] == 1
    assert pointed.data["position_mm"] == [80.0, 50.0, 10.0]
    assert free.data["attached_to"] == [] and free.data["model"]["count"] == 2
    assert [a["text"] for a in listed.data["annotations"]] == ["MACHINE", "PN 1042"]
    assert gone.data["deleted"]["name"] == "DetailItem2" and gone.data["count"] == 1


@pytest.mark.asyncio
async def test_other_annotation_types_are_listed(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_model_note("A", [0, 0, 0])
    doc.anns[0].kind = 7

    listed = await part.list_model_annotations()

    assert listed.data["annotations"][0]["type"] == "surface_finish"
    assert listed.data["annotations"][0]["text"] is None


@pytest.mark.asyncio
async def test_refusals(part: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = part.currentModel

    bad = await part.add_model_note("", [0, 0, 0])
    doc.face_refuses = True
    no_face = await part.add_model_note("A", [0, 0, 0], [1, 2, 3])
    doc.face_refuses, doc.refuse = False, True
    refused = await part.add_model_note("A", [0, 0, 0])
    doc.refuse, doc.garble = False, True
    garbled = await part.add_model_note("A", [0, 0, 0])
    doc.garble, doc.loose = False, True
    loose = await part.add_model_note("A", [0, 0, 0], [1, 2, 3])
    noname = await part.delete_model_annotation(" ")
    unknown = await part.delete_model_annotation("Nope")
    doc.stuck = True
    stuck = await part.delete_model_annotation("DetailItem1")
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    drawing = await part.list_model_annotations()
    part.currentModel = None
    nothing = await part.list_model_annotations()

    assert "text must be" in (bad.error or "")
    assert "did not select the face" in (no_face.error or "")
    assert "did not add the note" in (refused.error or "")
    assert "does not read back" in (garbled.error or "")
    assert "did not attach it to the face" in (loose.error or "")
    assert "name must be" in (noname.error or "")
    assert "No annotation named 'Nope'" in (unknown.error or "")
    assert "did not delete annotation 'DetailItem1'" in (stuck.error or "")
    assert "on a drawing use add_note" in (drawing.error or "")
    assert nothing.error == "No active model"
