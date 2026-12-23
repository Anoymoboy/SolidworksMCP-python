"""Library appearances on a part (``SolidWorksLibraryAppearancesMixin``).

The fakes follow the 2026-12-07 probe (com-api-pitfalls #107): one render
material per file, holding every target given it; ids through byref
variants; a delete by the ids ``GetMaterialIds`` reads removes one target.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io, part_features
from solidworks_mcp.adapters.solidworks import library_appearances as la

_FILES = (
    "metal/aluminum/brushed aluminum.p2m",
    "metal/brass/brushed brass.p2m",
    "plastic/brushed brass.p2m",
    "organic/wood/oak.p2m",
)

# ---- pure helpers ------------------------------------------------------------------


@pytest.fixture
def library(tmp_path: Path) -> Path:
    folder = tmp_path / "data" / "graphics" / "Materials"
    for name in _FILES:
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_text("p2m")
    (folder / "readme.txt").write_text("x")
    return folder


def test_library_index_and_search(library: Path, tmp_path: Path) -> None:
    exe = str(tmp_path / "SLDWORKS.exe")
    assert la.library_folder(exe) == str(library)
    assert la.library_folder(str(tmp_path)) == str(library)
    index = la.library_index(str(library))

    assert [(e["folder"], e["name"]) for e in index] == [
        ("metal/aluminum", "brushed aluminum"),
        ("metal/brass", "brushed brass"),
        ("organic/wood", "oak"),
        ("plastic", "brushed brass"),
    ]
    assert [e["name"] for e in la.search_index(index, "BRASS metal")] == [
        "brushed brass"
    ]
    assert len(la.search_index(index, None)) == 4
    (library / "top.p2m").write_text("p2m")
    assert la.library_index(str(library))[0]["folder"] == ""


def test_resolve(library: Path) -> None:
    index = la.library_index(str(library))
    oak = str(library / "organic" / "wood" / "oak.p2m")

    assert la.resolve(index, " Oak ") == oak
    assert la.resolve(index, "wood/oak.p2m") == oak
    assert la.resolve(index, "metal\\brass\\brushed brass").endswith(
        "brushed brass.p2m"
    )
    assert la.resolve(index, oak) == oak
    with pytest.raises(ValueError, match="appearance is required"):
        la.resolve(index, " ")
    with pytest.raises(ValueError, match=r"'brushed brass' names 2 appearances"):
        la.resolve(index, "brushed brass")
    with pytest.raises(LookupError, match=r"No appearance 'oakk'.*Close: oak\."):
        la.resolve(index, "oakk")
    with pytest.raises(LookupError, match=r"find_appearances\.$"):
        la.resolve(index, "zzzzzz")
    with pytest.raises(LookupError, match="There is no appearance file"):
        la.resolve(index, str(library / "nope.p2m"))


def test_appearance_request() -> None:
    assert la.appearance_request(None, None) == {"scope": "part", "point_mm": None}
    assert la.appearance_request("Face", (1, 2, 3)) == {
        "scope": "face",
        "point_mm": [1.0, 2.0, 3.0],
    }
    for scope, point, message in (
        ("edge", None, "scope must be one of"),
        ("part", [1, 2, 3], "leave it out for the part"),
        ("body", None, "picks the body"),
        ("face", [1, "a", 3], "picks the face"),
        ("face", [1, 2, float("inf")], "picks the face"),
    ):
        with pytest.raises(ValueError, match=message):
            la.appearance_request(scope, point)


def test_names_and_matching() -> None:
    entry = {
        "name": "oak",
        "file": "C:/lib/Organic/oak.p2m",
        "targets": [
            {"kind": "body", "body": "Boss"},
            {"kind": "face", "face_area_mm2": 1200.0},
            {"kind": "part"},
        ],
    }
    assert la.appearance_name("C:\\lib\\oak.P2M") == "oak"
    assert la.appearance_name("plain") == "plain"
    assert la.matches(entry, "OAK") and la.matches(entry, "wood/oak.p2m")
    assert la.matches(entry, os.path.abspath("C:/lib/organic/oak.p2m")) is (
        os.name == "nt"
    )
    assert not la.matches(entry, "pine")
    assert la.has_target(entry, {"kind": "part"})
    assert la.has_target(entry, {"kind": "body", "body": "Boss"})
    assert la.has_target(entry, {"kind": "face", "face_area_mm2": 1200.0004})
    assert not la.has_target(entry, {"kind": "face", "face_area_mm2": 800.0})
    assert not la.has_target(
        {"targets": [{"kind": "body", "body": "Other"}]},
        {"kind": "body", "body": "Boss"},
    )
    assert not la.has_target(
        {"targets": [{"kind": "face"}]}, {"kind": "face", "face_area_mm2": 1.0}
    )


# ---- fake COM ----------------------------------------------------------------------


class _Face:
    def __init__(self, area: float, body: Any) -> None:
        self.area, self.body = area, body

    def GetArea(self) -> float:  # noqa: N802
        return self.area

    def GetBody(self) -> Any:  # noqa: N802
        return self.body


class _Stored:
    """One render material in the document."""

    def __init__(self, file: str) -> None:
        self.FileName = file
        self.entities: list[tuple[int, Any]] = []

    def GetEntities(self) -> list[Any]:  # noqa: N802
        return [e for _id, e in self.entities]

    def GetMaterialIds(self, first: Any, second: Any) -> None:  # noqa: N802
        first.value, second.value = self.entities[0][0], 0


class _New:
    def __init__(self, file: str, ext: _Ext) -> None:
        self.file, self.ext, self.entities = file, ext, []

    def AddEntity(self, entity: Any) -> bool:  # noqa: N802
        if self.ext.refuse_entity:
            return False
        self.entities.append(entity)
        return True


class _Ext:
    def __init__(self) -> None:
        self.stored: list[_Stored] = []
        self.next_id = 5
        self.refuse_entity = False
        self.refuse_add = False
        self.stuck = False

    def CreateRenderMaterial(self, file: str) -> _New:  # noqa: N802
        return _New(file, self)

    def AddDisplayStateSpecificRenderMaterial(self, new, option, names, a, b):  # noqa: N802
        assert (option, names) == (1, None)
        if self.refuse_add:
            return False
        stored = next((s for s in self.stored if s.FileName == new.file), None)
        if stored is None:
            stored = _Stored(new.file)
            self.stored.append(stored)
        for entity in new.entities:
            if all(e is not entity for _i, e in stored.entities):
                stored.entities.append((self.next_id, entity))
                self.next_id += 2
        a.value, b.value = stored.entities[0][0], 0
        return True

    def GetRenderMaterials2(self, option: int, names: Any) -> list[_Stored] | None:  # noqa: N802
        return list(self.stored) or None

    def DeleteDisplayStateSpecificRenderMaterial(
        self, first: list, second: list
    ) -> bool:  # noqa: N802
        if self.stuck:
            return False
        for stored in self.stored:
            stored.entities = [(i, e) for i, e in stored.entities if i not in first]
        self.stored = [s for s in self.stored if s.entities]
        return True


class _Model:
    def __init__(self) -> None:
        self.Extension = _Ext()
        self.redraws = 0

    def GraphicsRedraw2(self) -> None:  # noqa: N802
        self.redraws += 1


class _Mixin(la.SolidWorksLibraryAppearancesMixin):
    def __init__(self, model: Any, exe: str | None) -> None:
        self.currentModel = model
        self.swApp = (
            None if exe is None else SimpleNamespace(GetExecutablePath=lambda: exe)
        )

    def is_connected(self) -> bool:
        return self.swApp is not None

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


_BODY = SimpleNamespace(Name="Boss-Extrude1")
_TOP = _Face(0.0012, _BODY)


@pytest.fixture
def adapter(monkeypatch: pytest.MonkeyPatch, library: Path, tmp_path: Path) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    monkeypatch.setattr(part_features, "resolve_faces", lambda adapter, points: [_TOP])
    monkeypatch.setattr(la, "_byref_long", lambda: SimpleNamespace(value=-1))
    monkeypatch.setattr(la, "_long_array", list)
    return _Mixin(_Model(), str(tmp_path / "SLDWORKS.exe"))


@pytest.mark.asyncio
async def test_apply_list_and_remove(adapter: _Mixin, library: Path) -> None:
    part = await adapter.apply_appearance("brushed aluminum")
    face = await adapter.apply_appearance("wood/oak", "face", [20, 15, 20])
    body = await adapter.apply_appearance("wood/oak", "body", [20, 15, 20])
    again = await adapter.apply_appearance("brushed aluminum")
    listed = await adapter.list_appearances()

    assert part.is_success, part.error
    assert part.data["target"] == {"kind": "part"}
    assert part.data["file"] == str(
        library / "metal" / "aluminum" / "brushed aluminum.p2m"
    )
    assert face.data["target"] == {"kind": "face", "face_area_mm2": 1200.0}
    assert body.data["target"] == {"kind": "body", "body": "Boss-Extrude1"}
    assert again.is_success
    assert listed.data["count"] == 2
    assert [(a["name"], a["targets"]) for a in listed.data["appearances"]] == [
        ("brushed aluminum", [{"kind": "part"}]),
        (
            "oak",
            [
                {"kind": "face", "face_area_mm2": 1200.0},
                {"kind": "body", "body": "Boss-Extrude1"},
            ],
        ),
    ]

    oak = await adapter.remove_appearance("oak")
    rest = await adapter.remove_appearance()
    none = await adapter.remove_appearance()

    assert oak.data["removed"] == ["oak"]
    assert [a["name"] for a in oak.data["appearances"]] == ["brushed aluminum"]
    assert rest.data == {"removed": ["brushed aluminum"], "appearances": []}
    assert none.data == {"removed": [], "appearances": []}


@pytest.mark.asyncio
async def test_apply_failures(adapter: _Mixin) -> None:
    ext = adapter.currentModel.Extension
    ext.refuse_entity = True
    refused = await adapter.apply_appearance("oak", "face", [1, 2, 3])
    ext.refuse_entity, ext.refuse_add = False, True
    unapplied = await adapter.apply_appearance("oak")
    unknown = await adapter.apply_appearance("pine")
    bad = await adapter.apply_appearance("oak", "body", None)

    assert refused.error == "SOLIDWORKS would not take the face for the appearance."
    assert unapplied.error == "SOLIDWORKS did not apply oak to the part."
    assert unknown.error.startswith("No appearance 'pine' in the library")
    assert bad.error == "point_mm (three numbers, mm) picks the body."


@pytest.mark.asyncio
async def test_remove_failures(
    adapter: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    await adapter.apply_appearance("oak")
    unknown = await adapter.remove_appearance("pine")
    blank = await adapter.remove_appearance(" ")
    adapter.currentModel.Extension.stuck = True
    monkeypatch.setattr(la, "MAX_REMOVE_ROUNDS", 2)
    stuck = await adapter.remove_appearance("oak")

    assert unknown.error == "The part carries no appearance 'pine'; it carries ['oak']."
    assert blank.error == "appearance is a name; leave it out to remove all."
    assert stuck.error == "SOLIDWORKS did not remove the appearance oak."


@pytest.mark.asyncio
async def test_find(
    adapter: _Mixin, monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    found = await adapter.find_appearances("brass")
    monkeypatch.setattr(la, "_MAX_LISTED", 1)
    capped = await adapter.find_appearances()
    empty = await _Mixin(
        None, str(tmp_path / "nowhere" / "SLDWORKS.exe")
    ).find_appearances()
    offline = await _Mixin(None, None).find_appearances()

    assert found.data["count"] == 2 and found.data["total"] == 4
    assert found.data["appearances"][0] == {
        "name": "brushed brass",
        "folder": "metal/brass",
        "file": found.data["appearances"][0]["file"],
    }
    assert capped.data["truncated"] is True and len(capped.data["appearances"]) == 1
    assert "has no .p2m files" in empty.error
    assert offline.error == "Not connected to SolidWorks"


@pytest.mark.asyncio
async def test_part_guards(adapter: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    adapter.currentModel = None
    no_model = await adapter.list_appearances()
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    adapter.currentModel = _Model()
    drawing = [
        await adapter.apply_appearance("oak"),
        await adapter.list_appearances(),
        await adapter.remove_appearance(),
    ]

    assert no_model.error == "No active model"
    for result, name in zip(
        drawing,
        ("apply_appearance", "list_appearances", "remove_appearance"),
        strict=True,
    ):
        assert result.error.startswith(f"{name} needs an active part document")


def test_variants(monkeypatch: pytest.MonkeyPatch) -> None:
    import sys
    import types

    pythoncom = types.SimpleNamespace(VT_ARRAY=0x2000, VT_I4=3, VT_BYREF=0x4000)
    client = types.SimpleNamespace(VARIANT=lambda kind, value: (kind, value))
    monkeypatch.setitem(sys.modules, "pythoncom", pythoncom)
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)

    assert la._byref_long() == (0x4003, 0)
    assert la._long_array([5, 7]) == (0x2003, [5, 7])
