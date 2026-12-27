"""Sheet setup, the title block and the annotations (``drawing_sheet``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #60): ``SetupSheet5``
with the format code equal to the paper code loads the standard format; a
custom paper with no format takes the size; a format file's size wins. The
standard title block shows ``$PRP:"DrawnBy"``, ``$PRPSHEET:"Description"`` and
the rest; ``OwnerType`` 2 marks the sheet format's own annotations.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_sheet as ds
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io

DEFAULT = [0.0, 13.0, 2.0, 1.0, 0.0, 0.2794, 0.2159, 1.0]

# ---- pure helpers ------------------------------------------------------------------


def test_paper_codes() -> None:
    assert ds.paper_code("A3") == 8
    assert ds.paper_code(" a4 portrait ") == 7
    assert ds.paper_code("A_portrait") == 1
    assert ds.paper_code("Custom") == 12
    for bad in ("A5", None, 3):
        with pytest.raises(ValueError, match="paper_size must be one of"):
            ds.paper_code(bad)


def test_sheet_requests() -> None:
    assert ds.sheet_request("A3", None, None, "1:2", "First", None) == {
        "paper": 8,
        "scale": (1.0, 2.0),
        "first_angle": True,
    }
    assert ds.sheet_request("custom", 500, 300.5, None, None, None) == {
        "paper": 12,
        "size_mm": [500.0, 300.5],
    }
    assert ds.sheet_request(None, None, None, None, "third", "f.SLDDRT") == {
        "first_angle": False,
        "format_file": "f.SLDDRT",
    }
    for args, message in (
        (("custom", 500, None, None, None, None), "A custom paper_size needs"),
        (("custom", 500, 0, None, None, None), "A custom paper_size needs"),
        (("custom", True, 10, None, None, None), "A custom paper_size needs"),
        (("A3", 500, 300, None, None, None), "go with paper_size 'custom' only"),
        ((None, None, None, None, "second", None), "projection must be one of"),
        ((None, None, None, "x", None, None), "scale must be a ratio"),
        ((None, None, None, None, None, "f.drt"), "format_file must be a sheet format"),
        ((None, None, None, None, None, 5), "format_file must be a sheet format"),
        (("custom", 1, 1, None, None, "f.slddrt"), "sets its own size"),
        ((None, None, None, None, None, None), "Give at least one of paper_size"),
    ):
        with pytest.raises(ValueError, match=message):
            ds.sheet_request(*args)


def test_setup_arguments() -> None:
    a3 = ds.setup_arguments(DEFAULT, "", {"paper": 8})
    assert (a3["paper"], a3["format"], a3["format_file"]) == (8, 8, "")
    assert (a3["s1"], a3["s2"], a3["first_angle"]) == (2.0, 1.0, False)
    custom = ds.setup_arguments(DEFAULT, "", {"paper": 12, "size_mm": [500.0, 300.0]})
    assert (custom["format"], custom["width_m"], custom["height_m"]) == (13, 0.5, 0.3)
    keep = ds.setup_arguments([12.0, 13.0, 1, 1, 0, 0.5, 0.3], "", {"paper": 12})
    assert (keep["width_m"], keep["height_m"]) == (0.5, 0.3)
    filed = ds.setup_arguments(
        DEFAULT, "", {"format_file": "x.slddrt", "first_angle": True}
    )
    assert (filed["format"], filed["format_file"], filed["first_angle"]) == (
        12,
        "x.slddrt",
        True,
    )
    scaled = ds.setup_arguments(
        [8.0, 12.0, 1, 1, 0, 0.42, 0.297], "own.slddrt", {"scale": (1.0, 5.0)}
    )
    assert (scaled["format"], scaled["format_file"], scaled["s2"]) == (
        12,
        "own.slddrt",
        5.0,
    )


def test_a_custom_sheet_keeps_its_format_file() -> None:
    own = [12.0, 12.0, 1, 1, 0, 0.6, 0.35]
    file = "C:/fmt/own.slddrt"

    for request in ({"scale": (1.0, 2.0)}, {"first_angle": True}):
        kept = ds.setup_arguments(own, file, request)
        assert (kept["paper"], kept["format"], kept["format_file"]) == (12, 12, file)
    resized = ds.setup_arguments(own, file, {"paper": 12, "size_mm": [500.0, 300.0]})
    assert (resized["format"], resized["format_file"]) == (13, "")


def test_describe_and_mismatches() -> None:
    sheet = ds.describe_sheet([8.0, 8.0, 1.0, 2.0, 1.0, 0.42, 0.297], "a3.slddrt")
    assert sheet == {
        "paper_size": "A3",
        "width_mm": 420.0,
        "height_mm": 297.0,
        "scale": "1:2",
        "projection": "first",
        "format_file": "a3.slddrt",
    }
    assert (
        ds.describe_sheet([99.0, 13.0, 1, 1, 0, 0.1, 0.1], "")["paper_size"]
        == "code 99"
    )
    assert ds.describe_sheet(DEFAULT, None)["format_file"] is None
    asked = {"paper": 8, "scale": (1.0, 2.0), "first_angle": True}
    assert ds.sheet_mismatches(asked, sheet) == []
    portrait = ds.describe_sheet([7.0, 7.0, 1, 1, 0, 0.21, 0.297], "")
    assert ds.sheet_mismatches({"paper": 7}, portrait) == []
    assert ds.sheet_mismatches(
        {"paper": 6, "scale": (1.0, 1.0), "first_angle": False}, sheet
    ) == ["paper_size reads A3", "the scale reads 1:2", "the projection reads first"]
    custom = ds.describe_sheet([12.0, 13.0, 1, 1, 0, 0.5, 0.3], "")
    assert ds.sheet_mismatches({"paper": 12, "size_mm": [500.0, 300.2]}, custom) == []
    assert ds.sheet_mismatches({"paper": 12, "size_mm": [600.0, 300.0]}, custom) == [
        "the size reads 500 x 300 mm"
    ]
    assert ds.sheet_mismatches({"paper": 6, "format_file": "x.slddrt"}, sheet) == []
    assert ds.sheet_mismatches({}, sheet, "C:\\formats\\A3.SLDDRT") == []
    assert ds.sheet_mismatches({}, sheet, "x.slddrt") == ["format_file reads a3.slddrt"]
    assert ds.sheet_mismatches({}, custom, "x.slddrt") == ["format_file reads none"]


def test_title_fields() -> None:
    assert ds.title_request({"title": "Plate", "drawn_by": "MS", "date": None}) == {
        "title": "Plate",
        "drawn_by": "MS",
    }
    with pytest.raises(ValueError, match="Unknown title block field.*part_number"):
        ds.title_request({"part_number": "1"})
    with pytest.raises(ValueError, match="revision must be text"):
        ds.title_request({"revision": 2})
    with pytest.raises(ValueError, match="Give at least one title block field"):
        ds.title_request({"title": None})
    assert ds.link_for("title") == '$PRPSHEET:"Description"'
    assert ds.link_for("drawn_by") == '$PRP:"DrawnBy"'
    notes = [
        ('$PRP:"DrawnBy"', "MS"),
        ('$prpsheet:"description"', "Plate"),
        ("", "NAME"),
    ]
    assert ds.shown_in("drawn_by", notes) == ["MS"]
    assert ds.shown_in("title", notes) == ["Plate"]
    assert ds.shown_in("revision", notes) == []


def test_summarize_annotations() -> None:
    items = [
        {
            "view": "Sheet1",
            "type": "note",
            "name": "D1",
            "text": "NAME",
            "dangling": False,
            "sheet_format": True,
        },
        {
            "view": "Sheet1",
            "type": "note",
            "name": "D2",
            "text": "BREAK",
            "dangling": False,
            "sheet_format": False,
        },
        {
            "view": "V1",
            "type": "dimension",
            "name": "RD1",
            "text": None,
            "dangling": True,
            "sheet_format": False,
        },
        {
            "view": "V1",
            "type": "center_mark",
            "name": "D3",
            "text": None,
            "dangling": False,
            "sheet_format": False,
        },
    ]

    summary = ds.summarize_annotations(items)

    assert summary["count"] == 3 and summary["sheet_format_items"] == 1
    assert summary["by_type"] == {"note": 1, "dimension": 1, "center_mark": 1}
    assert summary["per_view"] == {"Sheet1": 1, "V1": 2}
    assert summary["dangling"] == 1
    assert "sheet_format" not in summary["annotations"][0]


# ---- fake COM ----------------------------------------------------------------------

_SIZES = {6: (0.297, 0.21), 8: (0.42, 0.297), 9: (0.594, 0.42)}


class _Sheet:
    def __init__(self) -> None:
        self.props = list(DEFAULT)
        self.template = ""
        self.views: list[Any] = ["<view>"]

    def GetViews(self) -> Any:  # noqa: N802
        return tuple(self.views) or None

    def GetProperties2(self) -> tuple[float, ...]:  # noqa: N802
        return tuple(self.props)

    def GetName(self) -> str:  # noqa: N802
        return "Sheet1"

    def GetTemplateName(self) -> str:  # noqa: N802
        return self.template


class _Props:
    def __init__(self) -> None:
        self.values: dict[str, str] = {}
        self.frozen: set[str] = set()

    def Add3(self, name: str, kind: int, value: str, option: int) -> int:  # noqa: N802
        if name not in self.frozen:
            self.values[name] = value
        return 0

    def Get6(self, name: str, cached: bool) -> tuple[Any, ...]:  # noqa: N802
        value = self.values.get(name, "")
        return (0, value, value, False, False)


class _Ext:
    def __init__(self, props: _Props) -> None:
        self.props = props

    def CustomPropertyManager(self, config: str) -> _Props:  # noqa: N802
        return self.props


class _Doc:
    def __init__(self) -> None:
        self.Extension = _Ext(_Props())

    def GetTitle(self) -> str:  # noqa: N802
        return "plate"


class _Note:
    def __init__(self, linked: str, text: Any, following: _Note | None = None) -> None:
        self.PropertyLinkedText = linked
        self._text = text
        self._next = following

    def GetText(self) -> Any:  # noqa: N802
        return self._text() if callable(self._text) else self._text

    def GetNext(self) -> Any:  # noqa: N802
        return self._next


class _Ann:
    def __init__(
        self, kind: int, name: str, owner: int, spec: Any = None, following: Any = None
    ) -> None:
        self._kind, self._name, self.OwnerType = kind, name, owner
        self._spec, self._next = spec, following

    def GetType(self) -> int:  # noqa: N802
        return self._kind

    def GetName(self) -> str:  # noqa: N802
        return self._name

    def GetSpecificAnnotation(self) -> Any:  # noqa: N802
        return self._spec

    def IsDangling(self) -> bool:  # noqa: N802
        return self._name == "RD9"

    def GetNext3(self) -> Any:  # noqa: N802
        return self._next


class _SheetView:
    def __init__(
        self, drawing: _SheetDrawing, name: str, anns: Any, following: Any
    ) -> None:
        self.drawing, self.name, self.anns, self.following = (
            drawing,
            name,
            anns,
            following,
        )

    def GetName2(self) -> str:  # noqa: N802
        return self.name

    def GetFirstNote(self) -> Any:  # noqa: N802
        props = self.drawing.Extension.props.values
        model = self.drawing.model.Extension.props.values
        if self.drawing.sheet.props[1] > 11:
            return None
        return _Note(
            '$PRP:"DrawnBy"',
            lambda: props.get("DrawnBy", ""),
            _Note(
                '$PRPSHEET:"Description"',
                lambda: model.get("Description", ""),
                _Note("", "NAME"),
            ),
        )

    def GetFirstAnnotation3(self) -> Any:  # noqa: N802
        return self.anns

    def GetNextView(self) -> Any:  # noqa: N802
        return self.following


class _ModelView:
    def __init__(self, name: str, ref: Any) -> None:
        self.Name = name
        self.ReferencedDocument = ref

    def GetName2(self) -> str:  # noqa: N802
        return self.Name


class _SheetDrawing:
    def __init__(self) -> None:
        self.sheet = _Sheet()
        self.model = _Doc()
        self.Extension = _Ext(_Props())
        self.views = [_ModelView("Drawing View1", self.model)]
        self.refuse = False
        self.rebuilt = 0
        self.no_sheet = False
        view_anns = _Ann(4, "RD9", 0, following=_Ann(13, "DetailItem1", 0))
        self.first = _SheetView(
            self,
            "Sheet1",
            _Ann(
                6,
                "DetailItem2",
                1,
                spec=_Note("", "BREAK SHARP EDGES"),
                following=_Ann(6, "DetailItem3", 2, spec=None),
            ),
            _SheetView(self, "Drawing View1", view_anns, None),
        )

    def GetCurrentSheet(self) -> Any:  # noqa: N802
        return None if self.no_sheet else self.sheet

    def SetupSheet5(self, name, paper, fmt, s1, s2, first, file, w, h, view, remove):  # noqa: N802, ANN001, ANN201
        if self.refuse:
            return False
        if fmt == 12:
            paper, (w, h) = 8, _SIZES[8]
        elif paper in _SIZES:
            w, h = _SIZES[paper]
        self.sheet.props = [
            float(paper),
            float(fmt),
            s1,
            s2,
            1.0 if first else 0.0,
            w,
            h,
            1.0,
        ]
        self.sheet.template = file
        return True

    def GetFirstView(self) -> Any:  # noqa: N802
        return self.first

    def EditRebuild3(self) -> bool:  # noqa: N802
        self.rebuilt += 1
        return True


class _Mixin(ds.SolidWorksDrawingSheetMixin):
    def __init__(self) -> None:
        self.currentModel = _SheetDrawing()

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
def drawing(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    monkeypatch.setattr(
        io, "_view_names", lambda adapter, drawing: [v.Name for v in drawing.views]
    )
    monkeypatch.setattr(
        io,
        "_resolve_drawing_view",
        lambda adapter, drawing, name: next(
            (v for v in drawing.views if v.Name.lower() == name.lower()), None
        ),
    )
    return _Mixin()


@pytest.mark.asyncio
async def test_an_a3_sheet_at_half_scale(drawing: _Mixin) -> None:
    result = await drawing.update_sheet_format("A3", scale="1:2", projection="first")

    assert result.data == {
        "paper_size": "A3",
        "width_mm": 420.0,
        "height_mm": 297.0,
        "scale": "1:2",
        "projection": "first",
        "format_file": None,
        "previous": {
            "paper_size": "A",
            "width_mm": 279.4,
            "height_mm": 215.9,
            "scale": "2:1",
            "projection": "third",
            "format_file": None,
        },
    }


@pytest.mark.asyncio
async def test_a_scale_on_an_empty_sheet_warns_it_will_not_last(
    drawing: _Mixin,
) -> None:
    drawing.currentModel.sheet.views = []

    scaled = await drawing.update_sheet_format(scale="1:4")
    sized = await drawing.update_sheet_format("A3")

    assert "rescales a sheet when its first view is placed" in (scaled.data["warning"])
    assert "warning" not in sized.data


@pytest.mark.asyncio
async def test_custom_sizes_and_format_files(drawing: _Mixin, tmp_path: Any) -> None:
    fmt = tmp_path / "own.slddrt"
    fmt.write_text("format")

    custom = await drawing.update_sheet_format("custom", 500, 300)
    filed = await drawing.update_sheet_format(format_file=str(fmt))
    missing = await drawing.update_sheet_format(
        format_file=str(tmp_path / "none.slddrt")
    )

    assert (custom.data["paper_size"], custom.data["width_mm"]) == ("custom", 500.0)
    assert filed.data["format_file"] == str(fmt) and filed.data["paper_size"] == "A3"
    assert (missing.error or "").startswith("Sheet format file not found:")


@pytest.mark.asyncio
async def test_a_scale_keeps_a_custom_sheets_own_format(
    drawing: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    sheet = drawing.currentModel.sheet
    sheet.props = [12.0, 12.0, 1.0, 1.0, 0.0, 0.42, 0.297]
    sheet.template = "C:/fmt/own.slddrt"

    scaled = await drawing.update_sheet_format(scale="1:2")

    assert scaled.data["format_file"] == "C:/fmt/own.slddrt"
    assert scaled.data["scale"] == "1:2"

    setup = _SheetDrawing.SetupSheet5

    def drop_the_format(self: Any, *args: Any) -> bool:
        done = setup(self, *args)
        self.sheet.template = ""
        return done

    monkeypatch.setattr(_SheetDrawing, "SetupSheet5", drop_the_format)
    dropped = await drawing.update_sheet_format(scale="1:5")

    assert dropped.error == (
        "SOLIDWORKS did not set the sheet as asked: format_file reads none."
    )


@pytest.mark.asyncio
async def test_sheet_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel

    bad = await drawing.update_sheet_format("A9")
    doc.refuse = True
    refused = await drawing.update_sheet_format(scale="1:1")
    same = await drawing.update_sheet_format(scale="2:1")
    doc.refuse = False
    doc.sheet.props = [0.0, 13.0, 2.0, 1.0, 0.0]
    short = await drawing.update_sheet_format(scale="1:1")
    doc.no_sheet = True
    none = await drawing.update_sheet_format(scale="1:1")

    assert "paper_size must be one of" in (bad.error or "")
    assert refused.error == (
        "SOLIDWORKS did not set the sheet as asked: the scale reads 2:1."
    )
    assert same.error == (
        "SOLIDWORKS did not set the sheet as asked (SetupSheet5 refused)."
    )
    assert short.error == "SOLIDWORKS gave no properties for the sheet."
    assert none.error == "SOLIDWORKS gave no current sheet for the drawing."


@pytest.mark.asyncio
async def test_a_sheet_that_reads_back_wrong(
    drawing: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_SheetDrawing, "SetupSheet5", lambda self, *a: True)

    result = await drawing.update_sheet_format("A3")

    assert (
        result.error == "SOLIDWORKS did not set the sheet as asked: paper_size reads A."
    )


@pytest.mark.asyncio
async def test_title_block(drawing: _Mixin) -> None:
    doc = drawing.currentModel
    await drawing.update_sheet_format("A3")

    result = await drawing.update_title_block(
        {"title": "Plate", "drawn_by": "MS", "revision": "B"}
    )

    assert result.data["fields"] == {
        "title": {
            "property": "Description",
            "on": "model",
            "value": "Plate",
            "shown": ["Plate"],
        },
        "drawn_by": {
            "property": "DrawnBy",
            "on": "drawing",
            "value": "MS",
            "shown": ["MS"],
        },
        "revision": {
            "property": "Revision",
            "on": "drawing",
            "value": "B",
            "shown": [],
        },
    }
    assert result.data["model_changed"] == "plate"
    assert result.data["not_shown"] == ["revision"]
    assert doc.model.Extension.props.values == {"Description": "Plate"}
    assert doc.rebuilt == 1


@pytest.mark.asyncio
async def test_title_block_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel

    unknown = await drawing.update_title_block({"part_number": "1"})
    doc.Extension.props.frozen.add("DrawnBy")
    frozen = await drawing.update_title_block({"drawn_by": "MS"})
    no_format = await drawing.update_title_block({"checked_by": "JD"})
    doc.views[0].ReferencedDocument = None
    no_model = await drawing.update_title_block({"title": "Plate"})
    doc.views = []
    no_view = await drawing.update_title_block({"title": "Plate"})

    assert "Unknown title block field" in (unknown.error or "")
    assert frozen.error == "drawn_by reads back '', not 'MS' (property 'DrawnBy')."
    assert no_format.data["not_shown"] == ["checked_by"]
    assert no_model.data is None and "has no view of a model" in (no_model.error or "")
    assert "has no view of a model" in (no_view.error or "")


@pytest.mark.asyncio
async def test_annotations(drawing: _Mixin) -> None:
    result = await drawing.analyze_drawing_annotations()

    assert result.data["count"] == 3
    assert result.data["sheet_format_items"] == 1
    assert result.data["by_type"] == {"note": 1, "dimension": 1, "center_mark": 1}
    assert result.data["annotations"][0] == {
        "view": "Sheet1",
        "type": "note",
        "name": "DetailItem2",
        "text": "BREAK SHARP EDGES",
        "dangling": False,
    }
    assert result.data["dangling"] == 1


def test_no_sheet_view_has_no_notes(
    drawing: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(_SheetDrawing, "GetFirstView", lambda self: None)

    assert ds.sheet_notes(drawing) == []
    assert ds.walk_annotations(drawing) == []


@pytest.mark.asyncio
async def test_an_unknown_annotation_type(drawing: _Mixin) -> None:
    drawing.currentModel.first.anns = _Ann(42, "X", 1)

    result = await drawing.analyze_drawing_annotations()

    assert result.data["by_type"]["type 42"] == 1


def test_views_module_is_reused() -> None:
    assert ds._dv is dv
