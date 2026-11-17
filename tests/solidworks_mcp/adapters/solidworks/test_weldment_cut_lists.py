"""Unit tests for weldment cut list folders and the drawing cut list table.

The fakes stand in for a weldment part's feature tree (a Solid Bodies folder
holding ``CutListFolder`` features) and for a drawing view whose
``InsertWeldmentTable`` returns a table of text cells.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import weldment_cut_lists as cl
from solidworks_mcp.adapters.solidworks.weldment_cut_lists import (
    NO_CUT_LIST,
    SolidWorksWeldmentCutListMixin,
    check_cut_list_changes,
    find_template,
    folder_summary,
    match_folder,
)

# ---- fakes --------------------------------------------------------------------------


class _Properties:
    def __init__(self, values: dict[str, str]) -> None:
        self.values = dict(values)
        self.add_code = 0

    def GetNames(self):
        return tuple(self.values)

    def Get6(self, name, _cached):
        value = self.values.get(name, "")
        return (0, value, value, False, False)

    def Add3(self, name, kind, value, option):
        assert (kind, option) == (30, 2)
        if self.add_code == 0:
            self.values[name] = value
        return self.add_code


class _Folder:
    """A ``CutListFolder`` feature."""

    def __init__(self, name: str, bodies: int, length: str) -> None:
        self._name = name
        self.keeps_name = False
        self.ignores_exclude = False
        self._excluded = False
        self.CustomPropertyManager = _Properties(
            {"LENGTH": length, "QUANTITY": str(bodies), "DESCRIPTION": "TUBE"}
        )
        self._body_folder = SimpleNamespace(GetBodyCount=lambda: bodies)
        self.next: Any = None

    @property
    def Name(self):
        return self._name

    @Name.setter
    def Name(self, value):
        if not self.keeps_name:
            self._name = value

    @property
    def ExcludeFromCutList(self):
        return self._excluded

    @ExcludeFromCutList.setter
    def ExcludeFromCutList(self, value):
        if not self.ignores_exclude:
            self._excluded = value

    def GetTypeName2(self):
        return "CutListFolder"

    def GetSpecificFeature2(self):
        return self._body_folder

    def GetNextSubFeature(self):
        return self.next


class _BodyFolder:
    def __init__(self) -> None:
        self.automatic = True
        self.update = False
        self.updates = 0

    def SetAutomaticCutList(self, value):
        self.automatic = value
        return True

    def GetAutomaticCutList(self):
        return self.automatic

    def SetAutomaticUpdate(self, value):
        self.update = value
        return True

    def GetAutomaticUpdate(self):
        return self.update

    def UpdateCutList(self):
        self.updates += 1
        return True


class _Feature:
    def __init__(self, kind: str, specific: Any = None, first_sub: Any = None) -> None:
        self.kind = kind
        self.specific = specific
        self.first_sub = first_sub
        self.next: Any = None

    def GetTypeName2(self):
        return self.kind

    def GetSpecificFeature2(self):
        return self.specific

    def GetFirstSubFeature(self):
        return self.first_sub

    def GetNextFeature(self):
        return self.next


class _Part:
    def __init__(self, folders: list[_Folder], weldment: bool = False) -> None:
        self.type = 1
        self.body_folder = _BodyFolder()
        self.folders = folders
        for current, following in zip(folders, folders[1:], strict=False):
            current.next = following
        self.bodies = _Feature(
            "SolidBodyFolder", self.body_folder, folders[0] if folders else None
        )
        origin = _Feature("OriginProfileFeature")
        if weldment:
            marker = _Feature("WeldmentFeature")
            origin.next, marker.next = marker, self.bodies
        else:
            origin.next = self.bodies
        self.first = origin

    def FirstFeature(self):
        return self.first


class _Table:
    def __init__(self, cells: list[list[str]]) -> None:
        self.cells = cells
        self.RowCount = len(cells)
        self.ColumnCount = len(cells[0]) if cells else 0

    def Text(self, row, col):
        return self.cells[row][col]


class _View:
    def __init__(self, table: Any) -> None:
        self.table = table
        self.calls: list[tuple[Any, ...]] = []

    def InsertWeldmentTable(self, *args):
        self.calls.append(args)
        return self.table


class _Harness(SolidWorksWeldmentCutListMixin):
    def __init__(self, model: Any, prefs: dict[int, str] | None = None) -> None:
        self.currentModel = model
        prefs = prefs or {}
        self.swApp = SimpleNamespace(
            GetUserPreferenceStringValue=lambda index: prefs.get(index, "")
        )
        self.box: Any = (0.0, 0.0, 0.2, 0.02)
        self.moved_box: Any = None
        self.sheet: Any = (0.0, 0.0, 0.279, 0.216)
        self.slides = True

    def _handle_com_operation(self, name, operation, *args):
        try:
            data = operation(*args)
        except Exception as e:  # mirrors PyWin32Adapter._handle_com_operation
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _get_attr_or_call(self, obj, name):
        value = getattr(obj, name)
        return value() if callable(value) else value

    def _require_doc_type(self, allowed, operation):
        if self.currentModel.type not in allowed:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} needs an active part document",
            )
        return None

    def _require_drawing(self):
        if self.currentModel.type != 3:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="needs an active drawing"
            )
        return None

    def _table_box(self, _table):
        return self.box

    def _sheet_bounds(self, _drawing):
        return self.sheet

    def _slide_onto_sheet(self, _table, _box, _sheet):
        if self.slides:
            self.box = self.moved_box
        return self.slides


def _frame() -> _Part:
    return _Part(
        [
            _Folder("TUBE<1>", 2, "550.8"),
            _Folder("TUBE<2>", 2, "350.8"),
            _Folder("TUBE<3>", 1, "374.6"),
        ]
    )


# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ((None, "x", None, None), "need the folder to change"),
        ((None, None, {"A": "1"}, None), "need the folder to change"),
        ((None, None, None, True), "need the folder to change"),
        (("f", " ", None, None), "rename_to must not be empty"),
        (("f", None, {" ": "1"}, None), "property names must not be empty"),
    ],
)
def test_bad_folder_edits_are_refused(args, problem) -> None:
    assert problem in check_cut_list_changes(*args)


@pytest.mark.parametrize(
    "args", [(None, None, None, None), ("f", None, None, None), ("f", "g", {}, False)]
)
def test_good_folder_edits_pass(args) -> None:
    assert check_cut_list_changes(*args) is None


def test_folders_match_exactly_then_in_any_case() -> None:
    names = ["Tube<1>", "tube<1>", "Legs"]
    assert match_folder(names, "tube<1>") == 1
    assert match_folder(names, "LEGS") == 2
    assert match_folder(names, "nope") == (
        "No cut list folder named 'nope'. Folders: 'Tube<1>', 'tube<1>', 'Legs'"
    )
    assert match_folder([], "x").endswith("Folders: none")


def test_the_template_is_the_first_folder_that_has_it(tmp_path) -> None:
    second = tmp_path / "b"
    second.mkdir()
    (second / cl.CUT_LIST_TEMPLATE).write_text("")
    found = find_template(["", f"{tmp_path / 'a'};{second}"], os.path.exists)
    assert found == os.path.join(str(second), cl.CUT_LIST_TEMPLATE)
    assert find_template([str(tmp_path / "a")], os.path.exists) == ""


def test_a_folder_summary_reads_the_member_fields() -> None:
    cut = {
        "name": "TUBE<1>",
        "body_count": 2,
        "properties": {
            "LENGTH": {"resolved": "550.8"},
            "QUANTITY": {"resolved": "2"},
            "DESCRIPTION": {"resolved": "TUBE"},
        },
    }
    plain = folder_summary(cut, True)
    assert plain == {
        "name": "TUBE<1>",
        "body_count": 2,
        "excluded": True,
        "quantity": 2,
        "length_mm": 550.8,
        "description": "TUBE",
    }
    full = folder_summary(cut, False, with_properties=True)
    assert full["properties"] == {
        "LENGTH": "550.8",
        "QUANTITY": "2",
        "DESCRIPTION": "TUBE",
    }


# ---- manage_cut_list ----------------------------------------------------------------


@pytest.mark.asyncio
async def test_with_no_input_the_cut_list_is_updated_and_listed() -> None:
    part = _frame()
    harness = _Harness(part)
    result = await harness.manage_cut_list()
    assert result.is_success, result.error
    data = result.data
    assert data["changes"] == [] and data["folder"] is None
    assert data["updated"] is True and part.body_folder.updates == 1
    assert [(f["name"], f["quantity"], f["length_mm"]) for f in data["folders"]] == [
        ("TUBE<1>", 2, 550.8),
        ("TUBE<2>", 2, 350.8),
        ("TUBE<3>", 1, 374.6),
    ]
    assert "properties" not in data["folders"][0]


@pytest.mark.asyncio
async def test_a_folder_is_renamed_given_properties_and_excluded() -> None:
    part = _frame()
    harness = _Harness(part)
    result = await harness.manage_cut_list(
        "tube<1>",
        rename_to="Long rails",
        properties={"FINISH": "PAINT BLACK"},
        exclude=True,
        automatic=False,
        automatic_update=True,
    )
    assert result.is_success, result.error
    data = result.data
    assert data["changes"] == [
        "automatic cut list off",
        "automatic update on",
        "renamed 'TUBE<1>' to 'Long rails'",
        "set FINISH = 'PAINT BLACK'",
        "excluded 'Long rails'",
    ]
    assert data["automatic"] is False and data["automatic_update"] is True
    assert data["folder"]["name"] == "Long rails"
    assert data["folder"]["excluded"] is True
    assert data["folder"]["properties"]["FINISH"] == "PAINT BLACK"
    assert data["folders"][0]["excluded"] is True
    included = await harness.manage_cut_list("Long rails", exclude=False)
    assert included.data["changes"] == ["included 'Long rails'"]
    same = await harness.manage_cut_list("Long rails", rename_to="Long rails")
    assert same.data["changes"] == []


@pytest.mark.asyncio
async def test_refused_folder_changes() -> None:
    part = _frame()
    harness = _Harness(part)
    duplicate = await harness.manage_cut_list("TUBE<1>", rename_to="tube<2>")
    assert "named 'tube<2>' already exists" in duplicate.error
    missing = await harness.manage_cut_list("nope", exclude=True)
    assert "No cut list folder named 'nope'" in missing.error
    part.folders[0].keeps_name = True
    kept = await harness.manage_cut_list("TUBE<1>", rename_to="Rails")
    assert "kept the name 'TUBE<1>'" in kept.error
    part.folders[1].CustomPropertyManager.add_code = 1
    refused = await harness.manage_cut_list("TUBE<2>", properties={"A": "1"})
    assert "Add3 returned 1" in refused.error
    part.folders[2].ignores_exclude = True
    ignored = await harness.manage_cut_list("TUBE<3>", exclude=True)
    assert "did not change the exclusion of 'TUBE<3>'" in ignored.error
    bad = await harness.manage_cut_list(rename_to="x")
    assert "need the folder" in bad.error


@pytest.mark.asyncio
async def test_a_weldment_with_no_folders_yet_is_listed_empty() -> None:
    harness = _Harness(_Part([], weldment=True))
    result = await harness.manage_cut_list()
    assert result.is_success, result.error
    assert result.data["folders"] == []
    assert result.data["note"] == cl.NO_FOLDERS_YET


@pytest.mark.asyncio
async def test_automatic_sorts_a_weldment_with_no_folders_into_folders() -> None:
    """Benchmark Q21: E.SLDPRT has automatic cut list off and no folders."""
    part = _Part([], weldment=True)
    part.body_folder.automatic = False
    made = [_Folder("Cut-List-Item3", 4, "")]

    def update():
        part.body_folder.updates += 1
        if part.body_folder.automatic:
            part.bodies.first_sub = made[0]
        return True

    part.body_folder.UpdateCutList = update
    result = await _Harness(part).manage_cut_list(automatic=True)
    assert result.is_success, result.error
    assert result.data["automatic"] is True
    assert result.data["changes"] == ["automatic cut list on"]
    assert [(f["name"], f["quantity"]) for f in result.data["folders"]] == [
        ("Cut-List-Item3", 4)
    ]
    assert result.data["note"] is None


@pytest.mark.asyncio
async def test_a_part_without_a_cut_list_or_a_drawing_is_refused() -> None:
    harness = _Harness(_Part([]))
    assert NO_CUT_LIST in (await harness.manage_cut_list()).error
    drawing = SimpleNamespace(type=3)
    assert "needs an active part" in (await _Harness(drawing).manage_cut_list()).error


# ---- insert_weldment_cut_list -------------------------------------------------------

_CELLS = [
    ["ITEM NO.", "QTY.", "DESCRIPTION", "LENGTH"],
    ["1", "2", "TUBE", "550.8"],
    ["2", "2", "TUBE", "350.8"],
]


@pytest.fixture
def drawing(monkeypatch) -> tuple[_Harness, _View]:
    view = _View(_Table(_CELLS))
    views = {"drawing view1": view}
    monkeypatch.setattr(
        cl, "_resolve_drawing_view", lambda _a, _d, name: views.get(name.lower())
    )
    monkeypatch.setattr(cl, "_view_names", lambda _a, _d: ["Drawing View1"])
    return _Harness(SimpleNamespace(type=3)), view


@pytest.mark.asyncio
async def test_the_table_is_placed_by_the_anchor_with_the_default_template(
    tmp_path, drawing
) -> None:
    (tmp_path / cl.CUT_LIST_TEMPLATE).write_text("")
    harness, view = drawing
    harness.swApp = SimpleNamespace(
        GetUserPreferenceStringValue=lambda index: str(tmp_path) if index == 34 else ""
    )
    result = await harness.insert_weldment_cut_list("Drawing View1")
    assert result.is_success, result.error
    template = os.path.join(str(tmp_path), cl.CUT_LIST_TEMPLATE)
    assert view.calls == [(True, 0.0, 0.0, 3, "", template)]
    assert result.data == {
        "view": "Drawing View1",
        "template": template,
        "row_count": 2,
        "columns": ["ITEM NO.", "QTY.", "DESCRIPTION", "LENGTH"],
        "rows": [["1", "2", "TUBE", "550.8"], ["2", "2", "TUBE", "350.8"]],
        "table_box_mm": [0.0, 0.0, 200.0, 20.0],
        "moved_onto_sheet": False,
    }


@pytest.mark.asyncio
async def test_a_position_and_template_are_used_as_given(tmp_path, drawing) -> None:
    template = tmp_path / "mine.sldwldtbt"
    template.write_text("")
    harness, view = drawing
    harness.box = None
    result = await harness.insert_weldment_cut_list(
        "Drawing View1", str(template), 20.0, 30.0
    )
    assert result.is_success, result.error
    assert view.calls == [(False, 0.02, 0.03, 3, "", str(template))]
    assert result.data["table_box_mm"] is None


@pytest.mark.asyncio
async def test_no_template_found_passes_none_and_an_empty_table_reads(
    drawing,
) -> None:
    harness, view = drawing
    view.table = _Table([])
    result = await harness.insert_weldment_cut_list("Drawing View1")
    assert result.is_success, result.error
    assert view.calls[0][5] == ""
    assert result.data["template"] is None
    assert (result.data["columns"], result.data["rows"]) == ([], [])


@pytest.mark.asyncio
async def test_a_table_off_the_sheet_is_slid_back(drawing) -> None:
    harness, _ = drawing
    harness.box = (0.1, 0.2, 0.3, 0.25)
    harness.moved_box = (0.07, 0.19, 0.27, 0.21)
    result = await harness.insert_weldment_cut_list("Drawing View1")
    assert result.is_success, result.error
    assert result.data["moved_onto_sheet"] is True
    assert result.data["table_box_mm"] == [70.0, 190.0, 270.0, 210.0]


@pytest.mark.asyncio
async def test_a_table_that_stays_off_the_sheet_is_an_error(drawing) -> None:
    harness, _ = drawing
    harness.box = (0.02, 0.25, 0.22, 0.27)
    placed = await harness.insert_weldment_cut_list("Drawing View1", None, 20, 250)
    assert "runs off the sheet: table [20.0, 250.0, 220.0, 270.0] mm" in placed.error
    assert "sheet 279 x 216 mm" in placed.error
    harness.slides = False
    anchored = await harness.insert_weldment_cut_list("Drawing View1")
    assert "runs off the sheet" in anchored.error


@pytest.mark.asyncio
async def test_table_errors(tmp_path, drawing) -> None:
    harness, view = drawing
    bad = await harness.insert_weldment_cut_list("Drawing View1", "x.sldbomtbt")
    assert "must be a .sldwldtbt" in bad.error
    missing_template = await harness.insert_weldment_cut_list(
        "Drawing View1", str(tmp_path / "none.sldwldtbt")
    )
    assert "does not exist" in missing_template.error
    missing = await harness.insert_weldment_cut_list("Drawing View9")
    assert "No view named 'Drawing View9'. Views: Drawing View1" in missing.error
    view.table = None
    empty = await harness.insert_weldment_cut_list("Drawing View1")
    assert "the view must show a weldment part" in empty.error
    harness.currentModel = SimpleNamespace(type=1)
    assert "active drawing" in (await harness.insert_weldment_cut_list("V")).error


@pytest.mark.asyncio
async def test_no_views_are_named_none(monkeypatch, drawing) -> None:
    harness, _ = drawing
    monkeypatch.setattr(cl, "_view_names", lambda _a, _d: [])
    missing = await harness.insert_weldment_cut_list("Drawing View9")
    assert missing.error.endswith("Views: none")
