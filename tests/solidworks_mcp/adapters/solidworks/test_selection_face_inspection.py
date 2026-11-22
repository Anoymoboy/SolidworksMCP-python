"""The COM adapter's list_faces / resolve_face_id (selection mixin, add-list-faces)."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import face_selection as fs
from solidworks_mcp.adapters.solidworks.selection import SolidWorksSelectionMixin

from .test_face_selection_inspection import _Body, _Ext, _plate, _Status


class _Model:
    def __init__(self, doc_type: int = 1, *, bodies: bool = True) -> None:
        self.faces = _plate()
        self.Extension = _Ext(self.faces)
        self._bodies = [_Body(self.faces)] if bodies else []
        self._doc_type = doc_type

    def GetBodies2(self, body_type: int, visible_only: bool) -> list[_Body]:  # noqa: N802
        return self._bodies if body_type == 0 else []

    def GetType(self) -> int:  # noqa: N802
        return self._doc_type


class _Harness(SolidWorksSelectionMixin):
    def __init__(self, model: Any) -> None:
        self.currentModel = model
        self.swApp = None

    def _handle_com_operation(self, name, operation, *args):  # noqa: ANN001, ANN202
        try:
            return AdapterResult(
                status=AdapterResultStatus.SUCCESS, data=operation(*args)
            )
        except Exception as e:  # noqa: BLE001 - mirror the real adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )

    def _attempt(self, operation, default=None):  # noqa: ANN001, ANN202
        try:
            return operation()
        except Exception:  # noqa: BLE001
            return default

    def _get_attr_or_call(self, obj, name):  # noqa: ANN001, ANN202
        value = getattr(obj, name)
        return value() if callable(value) else value


@pytest.fixture(autouse=True)
def _plain_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(fs, "byref_int", _Status)
    monkeypatch.setattr(fs, "byte_array", bytes)


@pytest.mark.asyncio
async def test_list_faces_on_the_active_part() -> None:
    adapter = _Harness(_Model())

    result = await adapter.list_faces(" Cylinder ")  # type: ignore[arg-type]

    assert result.is_success
    assert [f["surface"] for f in result.data["faces"]] == ["cylinder"] * 3
    assert result.data["groups"][0]["count"] == 2


@pytest.mark.asyncio
async def test_list_faces_errors_read_as_plain_sentences() -> None:
    assert (await _Harness(None).list_faces()).error == "No active model"
    assembly = await _Harness(_Model(doc_type=2)).list_faces()
    assert "requires an active part document" in (assembly.error or "")
    bad = await _Harness(_Model()).list_faces(["blob"])
    assert "Unknown surface_type" in (bad.error or "")
    empty = await _Harness(_Model(bodies=False)).list_faces()
    assert empty.error == "The active part has no solid or surface body."


@pytest.mark.asyncio
async def test_resolve_face_id_round_trip_and_failures() -> None:
    adapter = _Harness(_Model())
    face_id = (await adapter.list_faces()).data["faces"][7]["face_id"]

    resolved = await adapter.resolve_face_id(face_id)
    assert resolved.is_success and resolved.data["convexity"] == "internal"

    gone = await adapter.resolve_face_id(fs.encode_face_id(b"deleted"))
    assert not gone.is_success
    assert (gone.error or "").startswith("That face no longer exists")

    drawing = await _Harness(_Model(doc_type=3)).resolve_face_id(face_id)
    assert "requires an active part document" in (drawing.error or "")
