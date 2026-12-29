"""DXF and DWG import into a part sketch (``dxf_import``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #95):
``GetImportFileData`` gives import data whose sheet-keyed ``ImportMethod``
and ``LengthUnit`` are put through ``Invoke``; ``LoadFile4`` opens a part
with a sketch "Model".
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import dxf_import as dx
from solidworks_mcp.adapters.solidworks import io

# ---- pure helpers ------------------------------------------------------------------


def test_dxf_request() -> None:
    assert dx.dxf_request(" C:/a/plate.DXF ", "IN", " C:/a/p.sldprt ") == {
        "path": "C:/a/plate.DXF",
        "format": "DXF",
        "unit": "in",
        "save_as": "C:/a/p.sldprt",
    }
    assert dx.dxf_request("b.dwg", "mm", None)["format"] == "DWG"
    for args, message in (
        (("", "mm", None), "file_path must be"),
        (("a.step", "mm", None), "is not a DXF or DWG file"),
        (("a.dxf", "yd", None), "unit must be one of"),
        (("a.dxf", "mm", "a.sldasm"), "save_as must be a .sldprt"),
        (("a.dxf", "mm", 3), "save_as must be a .sldprt"),
    ):
        with pytest.raises(ValueError, match=message):
            dx.dxf_request(*args)


def _pt(x: float, y: float) -> dict[str, Any]:
    return {"sketch_mm": [x, y]}


def test_box_and_counts() -> None:
    segments = [
        {"kind": "line", "start": _pt(0, 0), "end": _pt(60, 0)},
        {"kind": "line", "start": _pt(60, 0), "end": _pt(60, 40)},
        {
            "kind": "arc",
            "start": _pt(35, 20),
            "end": _pt(35, 20),
            "center": _pt(30, 20),
            "radius_mm": 5,
        },
        {
            "kind": "arc",
            "start": _pt(80, 0),
            "end": _pt(70, 10),
            "center": _pt(70, 0),
            "radius_mm": 10,
        },
    ]
    assert dx.box_of(segments) == [80.0, 40.0]
    assert dx.box_of([{"kind": "spline"}]) is None
    assert dx.counts(segments) == {"line": 2, "arc": 2}
    assert dx.counts([{}]) == {"other": 1}


# ---- fake COM ----------------------------------------------------------------------


class _Feature:
    def __init__(self, name: str, kind: str, nxt: Any = None) -> None:
        self.Name, self.kind, self.nxt = name, kind, nxt

    def GetTypeName2(self) -> str:  # noqa: N802
        return self.kind

    def GetNextFeature(self) -> Any:  # noqa: N802
        return self.nxt


class _Doc:
    def __init__(self, kind: int = 1, sketch: bool = True, saves: bool = True) -> None:
        self.kind, self.saves = kind, saves
        tail = _Feature("Model", "ProfileFeature") if sketch else None
        self.first = _Feature("Origin", "OriginProfileFeature", tail)
        self.saved: list[str] = []
        self.picked: list[str] = []
        self.title = "Part1"

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetTitle(self) -> str:  # noqa: N802
        return self.title

    def SetTitle2(self, title: str) -> bool:  # noqa: N802
        self.title = title
        return True

    def FirstFeature(self) -> Any:  # noqa: N802
        return self.first

    def ClearSelection2(self, everything: bool) -> bool:  # noqa: N802
        return True

    @property
    def Extension(self) -> Any:  # noqa: N802
        return SimpleNamespace(
            SelectByID2=lambda name, kind, *rest: self.picked.append(name) or True
        )

    def SaveAs(self, path: str) -> bool:  # noqa: N802
        self.saved.append(path)
        if self.saves:
            with open(path, "wb") as out:
                out.write(b"part")
        return self.saves


class _App:
    def __init__(self, doc: Any = "default", data: Any = "default") -> None:
        self.doc = _Doc() if doc == "default" else doc
        self.data = SimpleNamespace(DocumentTemplate="") if data == "default" else data
        self.loaded: list[tuple[Any, ...]] = []
        self.closed: list[str] = []

    def CloseDoc(self, title: str) -> None:  # noqa: N802
        self.closed.append(title)

    def GetImportFileData(self, path: str) -> Any:  # noqa: N802
        return self.data

    def LoadFile4(self, path: str, options: str, data: Any, errors: Any) -> Any:  # noqa: N802
        self.loaded.append((path, options, data))
        return self.doc


class _Adapter(dx.SolidWorksDxfImportMixin):
    def __init__(self, app: _App | None = None) -> None:
        self.swApp = app or _App()
        self.currentModel: Any = None
        self.geometry: Any = AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data={
                "segments": [
                    {"kind": "line", "start": _pt(0, 0), "end": _pt(60, 40)},
                ]
            },
        )

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

    def _resolve_template_path(self, indices: list[int], ext: str) -> str:
        return "C:/templates/Part.PRTDOT"

    async def get_sketch_geometry(self, name: str) -> Any:
        return self.geometry


@pytest.fixture
def dxf(tmp_path: Any, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    state: dict[str, Any] = {"props": {}, "sticky": False}

    def put(adapter: Any, data: Any, dispid: int, value: Any) -> None:
        if not state["sticky"]:
            state["props"][dispid] = value

    monkeypatch.setattr(dx, "_put", put)
    monkeypatch.setattr(
        dx, "_get", lambda adapter, data, dispid: state["props"].get(dispid)
    )
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        io._sw_type_info, "flag_doc", lambda doc, kind: 0, raising=False
    )
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.features._null_callout", lambda: None
    )
    path = tmp_path / "plate.dxf"
    path.write_text("0\nSECTION\n")
    state["path"] = str(path)
    return state


@pytest.mark.asyncio
async def test_an_import(dxf: dict[str, Any], tmp_path: Any) -> None:
    adapter = _Adapter()
    target = str(tmp_path / "plate.sldprt")
    made = await adapter.import_dxf(dxf["path"], "mm", target)

    assert made.data == {
        "title": "Part1",
        "format": "DXF",
        "unit": "mm",
        "sketch": "Model",
        "replaced_part": None,
        "saved_as": target,
        "segments": {"line": 1},
        "segment_count": 1,
        "size_mm": [60.0, 40.0],
        "selected": True,
    }
    assert adapter._last_sketch_name == "Model"
    assert adapter.swApp.doc.picked == ["Model"]
    assert dxf["props"] == {dx._IMPORT_METHOD: 2, dx._LENGTH_UNIT: 0}
    assert adapter.swApp.data.DocumentTemplate == "C:/templates/Part.PRTDOT"
    assert adapter.swApp.loaded[0][1] == ""
    assert adapter.currentModel is adapter.swApp.doc


@pytest.mark.asyncio
async def test_import_refusals(dxf: dict[str, Any], tmp_path: Any) -> None:
    bad = await _Adapter().import_dxf("a.step")
    missing = await _Adapter().import_dxf(str(tmp_path / "none.dxf"))
    no_data = await _Adapter(_App(data=None)).import_dxf(dxf["path"])
    no_doc = await _Adapter(_App(doc=None)).import_dxf(dxf["path"])
    drawing = await _Adapter(_App(doc=_Doc(kind=3))).import_dxf(dxf["path"])
    empty = await _Adapter(_App(doc=_Doc(sketch=False))).import_dxf(dxf["path"])
    unsaved = await _Adapter(_App(doc=_Doc(saves=False))).import_dxf(
        dxf["path"], "mm", str(tmp_path / "p.sldprt")
    )
    unread = _Adapter()
    unread.geometry = AdapterResult(status=AdapterResultStatus.ERROR, error="no sketch")
    no_geometry = await unread.import_dxf(dxf["path"])
    dxf["sticky"] = True
    stuck = await _Adapter().import_dxf(dxf["path"], "in")

    assert "is not a DXF or DWG file" in (bad.error or "")
    assert "No file to import" in (missing.error or "")
    assert "gave no import settings" in (no_data.error or "")
    assert "could not import 'plate.dxf'" in (no_doc.error or "")
    assert "did not import the file into a part" in (drawing.error or "")
    assert "imported with no sketch" in (empty.error or "")
    assert "did not save the import" in (unsaved.error or "")
    assert no_geometry.error == "no sketch"
    assert "did not take the import settings (part sketch, in)" in (stuck.error or "")


def test_put_and_get_use_invoke(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[tuple[Any, ...]] = []
    fake = SimpleNamespace(
        DISPATCH_PROPERTYPUT=4, DISPATCH_PROPERTYGET=2, __name__="pythoncom"
    )
    monkeypatch.setitem(__import__("sys").modules, "pythoncom", fake)
    ole = SimpleNamespace(Invoke=lambda *args: calls.append(args) or 7)
    data = SimpleNamespace(_oleobj_=ole)
    adapter = _Adapter()

    dx._put(adapter, data, 1, 2)
    got = dx._get(adapter, data, 2)

    assert calls == [(1, 0, 4, 0, "", 2), (2, 0, 2, 1, "")]
    assert got == 7


class _NewPart:
    """An unsaved part as create_part leaves it: the origin and nothing else."""

    def __init__(self, path: str = "", kind: int = 1, bodies: Any = None) -> None:
        self.path, self.kind, self.bodies = path, kind, bodies

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetPathName(self) -> str:  # noqa: N802
        return self.path

    def GetBodies2(self, kind: int, visible_only: bool) -> Any:  # noqa: N802
        if self.bodies == "unreadable":
            raise RuntimeError("no bodies")
        return self.bodies

    def GetTitle(self) -> str:  # noqa: N802
        return "Bracket"

    def FirstFeature(self) -> Any:  # noqa: N802
        return _Feature("Origin", "OriginProfileFeature")


@pytest.mark.asyncio
async def test_an_empty_new_part_is_replaced_and_keeps_its_name(
    dxf: dict[str, Any],
) -> None:
    """SolidWorks imports into a new document; the empty one made first went spare."""
    adapter = _Adapter()
    adapter.currentModel = _NewPart()

    made = await adapter.import_dxf(dxf["path"])

    assert made.data["replaced_part"] == "Bracket"
    assert made.data["title"] == "Bracket"
    assert adapter.swApp.closed == ["Bracket"]
    assert adapter.currentModel is adapter.swApp.doc


@pytest.mark.asyncio
async def test_the_import_is_active_after_the_empty_part_is_closed(
    dxf: dict[str, Any],
) -> None:
    """Closing the empty part activates whatever was open before it (live)."""
    adapter = _Adapter()
    adapter.currentModel = _NewPart()
    app, activated = adapter.swApp, []
    app.CloseDoc = lambda title: activated.append("the part open before")  # type: ignore[method-assign]
    app.ActivateDoc3 = lambda title, *rest: activated.append(title)  # type: ignore[attr-defined]

    assert (await adapter.import_dxf(dxf["path"])).is_success
    assert activated == ["the part open before", "Bracket"]


def test_only_an_empty_unsaved_part_counts() -> None:
    adapter = _Adapter()
    with_sketch = _Doc()
    with_sketch.GetPathName = lambda: ""  # type: ignore[attr-defined]
    with_sketch.GetBodies2 = lambda *a: None  # type: ignore[attr-defined]
    kept = [
        None,
        _NewPart(path="C:/parts/bracket.sldprt"),
        _NewPart(kind=2),
        _NewPart(bodies=("body",)),
        _NewPart(bodies="unreadable"),
        with_sketch,
    ]
    assert [dx.empty_new_part(adapter, doc) for doc in kept] == [None] * len(kept)
    assert dx.empty_new_part(adapter, _NewPart()) == "Bracket"


@pytest.mark.asyncio
async def test_a_failed_save_keeps_the_part_already_there(
    dxf: dict[str, Any], tmp_path: Any
) -> None:
    target = tmp_path / "mine.sldprt"
    target.write_bytes(b"mine")
    doc = _Doc()

    def broken_save(path: str) -> bool:
        target.write_bytes(b"half")
        return False

    doc.SaveAs = broken_save

    failed = await _Adapter(_App(doc=doc)).import_dxf(dxf["path"], "mm", str(target))

    assert "did not save the import" in (failed.error or "")
    assert target.read_bytes() == b"mine"
