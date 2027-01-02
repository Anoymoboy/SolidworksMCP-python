"""Importing neutral CAD files (``model_import``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #68):
``LoadFile4(path, "r", import_data, errors)`` opens the file as a part or
assembly; Parasolid has no import data and takes a null dispatch; 3D
Interconnect is off during the import and put back after.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any
from unittest.mock import MagicMock

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import model_import as mi

# ---- pure helpers ------------------------------------------------------------------


def test_checked_paths() -> None:
    assert mi.checked_paths(" C:/a/b.STEP ", None) == {
        "path": "C:/a/b.STEP",
        "format": "STEP",
        "save_as": None,
    }
    assert mi.checked_paths("b.x_t", " out.SLDPRT ")["save_as"] == "out.SLDPRT"
    assert mi.checked_paths("b.igs", None)["format"] == "IGES"
    for bad in ("", None, 3):
        with pytest.raises(ValueError, match="file_path must be the path"):
            mi.checked_paths(bad, None)
    with pytest.raises(ValueError, match="'b.sldprt' is not a file import_model reads"):
        mi.checked_paths("C:/a/b.sldprt", None)
    for bad in ("out.step", 5):
        with pytest.raises(ValueError, match="save_as must be a .sldprt or .sldasm"):
            mi.checked_paths("b.step", bad)


def test_import_request_needs_the_file(tmp_path: Any) -> None:
    there = tmp_path / "bracket.step"
    there.write_text("ISO-10303-21;")
    assert mi.import_request(str(there), None)["format"] == "STEP"
    with pytest.raises(FileNotFoundError, match="No file to import at"):
        mi.import_request(str(tmp_path / "gone.step"), None)
    assert "imported as an assembly, so save_as needs .sldasm" in mi.wrong_kind(
        "x.sldprt", "assembly"
    )
    assert "save_as needs .sldprt, not '.sldasm'" in mi.wrong_kind("x.sldasm", "part")


# ---- fake COM ----------------------------------------------------------------------


class _Doc:
    def __init__(self, kind: int) -> None:
        self.kind = kind
        self.saved = []
        self.save_ok = True
        self.solids = [
            SimpleNamespace(
                Name="Body1", GetMassProperties=lambda density: [0, 0, 0, 0.000024]
            )
        ]
        self.sheets = []

    def GetBodies2(self, kind, visible):
        return self.sheets if kind else self.solids

    def GetComponents(self, top):
        return []

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetTitle(self) -> str:  # noqa: N802
        return "bracket.SLDPRT"

    def SaveAs(self, path: str) -> bool:  # noqa: N802
        self.saved.append(path)
        if self.save_ok:
            with open(path, "wb") as out:
                out.write(b"part")
        return self.save_ok


class _App:
    def __init__(self) -> None:
        self.ActiveDoc = None
        self.opened = []
        self.closed = []
        self.code = 0
        self.toggle = True
        self.toggles: list[Any] = []
        self.doc: Any = _Doc(1)
        self.data: Any = "import data"
        self.loaded: list[Any] = []

    def GetDocuments(self):
        return self.opened

    def CloseDoc(self, title):
        self.closed.append(title)
        self.opened.remove(self.doc)

    def ActivateDoc3(self, title, use_prefs, rebuild, errors):
        assert title == "source"
        return self.ActiveDoc

    def GetUserPreferenceToggle(self, which: int) -> bool:  # noqa: N802
        return self.toggle

    def SetUserPreferenceToggle(self, which: int, value: bool) -> None:  # noqa: N802
        self.toggles.append((which, value))
        self.toggle = value

    def GetImportFileData(self, path: str) -> Any:  # noqa: N802
        return self.data

    def LoadFile4(self, path: str, options: str, data: Any, errors: Any) -> Any:  # noqa: N802
        self.loaded.append((path, options, data, self.toggle))
        errors.value = self.code
        self.opened.append(self.doc)
        return self.doc


class _Mixin(mi.SolidWorksModelImportMixin):
    def __init__(self) -> None:
        self.swApp = _App()
        self.currentModel = None

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _get_attr_or_call(self, obj: Any, name: str) -> Any:
        value = getattr(obj, name)
        return value() if callable(value) else value

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


class _Box:
    value = None


@pytest.fixture
def adapter(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io, "_as_com", lambda adapter, obj, interface: obj)
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(io._sw_type_info, "flag_doc", lambda doc, kind: 0)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_byref_int", _Box)
    monkeypatch.setattr(mi, "_null", lambda: "null dispatch")
    monkeypatch.setattr(
        io, "_extreme_point_box", lambda adapter, bodies: {"size": [60, 40, 10]}
    )
    monkeypatch.setattr(io, "_component_names", lambda adapter, doc: [])
    mixin = _Mixin()
    return mixin


@pytest.fixture
def step(tmp_path: Any) -> str:
    path = tmp_path / "bracket.step"
    path.write_text("ISO-10303-21;")
    return str(path)


@pytest.mark.asyncio
async def test_a_step_file(adapter: _Mixin, step: str, tmp_path: Any) -> None:
    app = adapter.swApp
    target = str(tmp_path / "bracket.sldprt")

    result = await adapter.import_model(step, target)

    assert result.data == {
        "document_type": "part",
        "format": "STEP",
        "title": "bracket.SLDPRT",
        "solid_body_count": 1,
        "solid_bodies": 1,
        "surface_bodies": 0,
        "body_names": ["Body1"],
        "errors": [],
        "warnings": [],
        "problems": [],
        "load_code": 0,
        "volume_mm3": 24000.0,
        "bounding_box_mm": [60.0, 40.0, 10.0],
        "saved_as": target,
        "route": "LoadFile4",
    }
    assert app.loaded == [(step, "r", "import data", False)]  # Interconnect off
    assert app.toggles == [(691, False), (691, True)] and app.toggle is True
    assert adapter.currentModel is app.doc and app.doc.saved == [target]


@pytest.mark.asyncio
async def test_parasolid_takes_a_null_dispatch(adapter: _Mixin, tmp_path: Any) -> None:
    path = tmp_path / "bracket.x_t"
    path.write_text("**PART1;")
    adapter.swApp.data = None
    adapter.swApp.toggle = None  # the preference could not be read: left alone

    result = await adapter.import_model(str(path))

    assert result.data["format"] == "Parasolid" and result.data["saved_as"] is None
    assert adapter.swApp.loaded[0][2] == "null dispatch"
    assert adapter.swApp.toggles == []


@pytest.mark.asyncio
async def test_import_refusals(adapter: _Mixin, step: str, tmp_path: Any) -> None:
    app = adapter.swApp

    missing = await adapter.import_model(str(tmp_path / "gone.step"))
    wrong = await adapter.import_model(str(tmp_path / "a.dwg"))
    app.doc = None
    failed = await adapter.import_model(step)
    app.doc = _Doc(3)
    drawing = await adapter.import_model(step)
    app.doc = _Doc(2)
    as_part = await adapter.import_model(step, str(tmp_path / "x.sldprt"))
    app.doc = _Doc(1)
    app.doc.save_ok = False
    unsaved = await adapter.import_model(step, str(tmp_path / "x.sldprt"))
    app.doc.solids = []
    empty = await adapter.import_model(step)

    assert "No file to import at" in (missing.error or "")
    assert "is not a file import_model reads" in (wrong.error or "")
    assert "could not import 'bracket.step'" in (failed.error or "")
    assert "not as a part or assembly (document type 3)" in (drawing.error or "")
    assert "imported as an assembly, so save_as needs .sldasm" in (as_part.error or "")
    assert "did not save the import" in (unsaved.error or "")
    assert "imported with no solid bodies" in (empty.error or "")
    assert app.toggle is True  # restored every time


def test_read_back(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io, "_as_com", lambda adapter, obj, interface: obj)
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)

    class _Asm:
        def GetComponents(self, top):
            one = SimpleNamespace(
                GetBodies2=lambda kind: [] if kind else _Doc(1).solids
            )
            return [one, one] if top else [one]

        def GetBox(self, options: int) -> list[float]:  # noqa: N802
            return [0.0, 0.0, 0.0, 0.1, 0.05, 0.02]

    mixin = _Mixin()
    asm = mi.read_back(mixin, _Asm(), 2)

    assert asm["component_count"] == 2 and asm["volume_mm3"] == 24000
    assert asm["bounding_box_mm"] == [100.0, 50.0, 20.0]
    monkeypatch.setattr(io, "_box_from_metres", lambda raw, method: None)
    assert mi.read_back(mixin, _Asm(), 2)["bounding_box_mm"] is None


def test_null_is_a_dispatch_null(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    monkeypatch.setitem(sys.modules, "pythoncom", types.SimpleNamespace(VT_DISPATCH=9))
    client = types.SimpleNamespace(VARIANT=lambda kind, value: ("VARIANT", kind, value))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))

    assert mi._null() == ("VARIANT", 9, None)


@pytest.mark.asyncio
async def test_validate_restores_even_on_failure(adapter, step, tmp_path):
    app = adapter.swApp
    assert "No active model" in (await adapter.validate_export(step)).error
    original = _Doc(1)
    original.GetTitle = lambda: "source"
    app.ActiveDoc = original
    app.opened = [original]
    result = await adapter.validate_export(step)
    assert result.data["matches"] and app.closed == ["bracket.SLDPRT"]
    assert adapter.currentModel is original
    app.doc.kind = 3
    assert not (await adapter.validate_export(step)).is_success
    assert len(app.closed) == 2 and adapter.currentModel is original
    app.doc.kind = 1
    app.opened.append(app.doc)
    assert "new document" in (await adapter.validate_export(step)).error
    assert len(app.closed) == 2
    app.opened = [original]
    app.CloseDoc = lambda title: None
    assert "could not close" in (await adapter.validate_export(step)).error
    app.ActivateDoc3 = lambda *a: None
    assert "could not restore" in (await adapter.validate_export(step)).error
    mesh = tmp_path / "a.stl"
    from solidworks_mcp.adapters.solidworks.stl_mesh import write_box

    write_box(mesh, "mm", binary=False)
    result = await adapter.validate_export(str(mesh), {"volume_mm3": 24000})
    assert result.data["matches"] and len(app.loaded) == 5


@pytest.mark.asyncio
async def test_retain_and_diagnostics(adapter, step):
    app = adapter.swApp
    app.code = 8
    doc = app.doc
    doc.sheets = [SimpleNamespace(Name="Sheet")]
    result = await adapter.import_model(step)
    assert result.data["warnings"] == ["The file is read-only."]
    assert result.data["surface_bodies"] == 1
    assert "did not knit" in result.data["problems"][-1]
    assert "newly imported part" in (await adapter.import_model(step, bodies=[1])).error
    app.opened = []
    doc.SelectionManager = MagicMock()
    doc.FeatureManager = MagicMock()
    doc.ClearSelection2 = MagicMock()
    doc.ForceRebuild3 = MagicMock()
    body = doc.solids[0]
    body.Select2 = MagicMock(return_value=False)
    mi._retain(adapter, doc, [1, 2])
    with pytest.raises(RuntimeError, match="selection"):
        mi._retain(adapter, doc, ["Sheet"])
    body.Select2.return_value = True
    doc.FeatureManager.InsertDeleteBody2.return_value = None
    with pytest.raises(RuntimeError, match="feature"):
        mi._retain(adapter, doc, [2])
    doc.FeatureManager.InsertDeleteBody2.return_value = object()
    with pytest.raises(RuntimeError, match="unexpected"):
        mi._retain(adapter, doc, [2])
    doc.ForceRebuild3.side_effect = lambda top: doc.solids.clear()
    result = await adapter.import_model(step, bodies=["Sheet"])
    assert result.data["body_names"] == ["Sheet"] and result.data["volume_mm3"] == 0
    doc.FeatureManager.InsertDeleteBody2.assert_called_with(False)


@pytest.mark.asyncio
async def test_a_failed_save_keeps_the_part_already_there(
    adapter: _Mixin, step: str, tmp_path: Any
) -> None:
    target = tmp_path / "mine.sldprt"
    target.write_bytes(b"mine")

    def broken_save(path: str) -> bool:
        target.write_bytes(b"half")
        return False

    adapter.swApp.doc.SaveAs = broken_save

    failed = await adapter.import_model(step, str(target))
    kept = target.read_bytes()
    adapter.swApp.doc.SaveAs = lambda path: target.write_bytes(b"import") > 0
    saved = await adapter.import_model(step, str(target))

    assert "did not save the import" in (failed.error or "") and kept == b"mine"
    assert saved.data["saved_as"] == str(target) and target.read_bytes() == b"import"


def test_an_unread_component_count_is_unknown() -> None:
    """None is also what an empty assembly answers, so the count is asked for."""
    from solidworks_mcp.adapters.solidworks import io

    asm = SimpleNamespace(GetComponents=lambda top: None)
    assert io._component_count(_Mixin(), asm) is None
    asm.GetComponentCount = lambda top: 0
    assert io._component_count(_Mixin(), asm) == 0
