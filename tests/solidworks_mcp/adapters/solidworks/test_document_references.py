"""List and repoint document references (``document_references``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #77): the
dependencies come back flat as (name, path, ...) with stored paths even for
missing files; a reference is replaced only in a closed document.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import document_references as dr
from solidworks_mcp.adapters.solidworks import io

# ---- pure helpers ------------------------------------------------------------------


def test_checked_path() -> None:
    assert dr.checked_path(' "C:\\work\\a.SLDASM" ').endswith("a.SLDASM")
    for bad, message in (
        ("", "must be the full path"),
        (5, "must be the full path"),
        ("a.sldasm", "must be an absolute path"),
        ("C:\\work\\a.step", "must be a .sldprt"),
    ):
        with pytest.raises(ValueError, match=message):
            dr.checked_path(bad)


def test_pairs_and_describe() -> None:
    raw = ("block", "C:\\a\\block.SLDPRT", "plate", "C:\\a\\plate.SLDPRT", "odd")
    assert dr.pairs(raw) == [
        ("block", "C:\\a\\block.SLDPRT"),
        ("plate", "C:\\a\\plate.SLDPRT"),
    ]
    out = dr.describe(raw, exists=lambda p: "plate" in p)
    assert out["count"] == 2 and out["missing"] == ["C:\\a\\block.SLDPRT"]
    assert dr.describe(None)["references"] == []
    assert dr.same("C:/a/B.sldprt", "c:\\a\\b.SLDPRT") == (os.name == "nt")


def test_replace_request(tmp_path: Path) -> None:
    asm, new, drw = (tmp_path / n for n in ("a.SLDASM", "n.SLDPRT", "d.SLDDRW"))
    for f in (asm, new, drw):
        f.write_text("x")
    old = str(tmp_path / "o.SLDPRT")
    made = dr.replace_request(str(asm), old, str(new))
    assert made == {"document": str(asm), "old": old, "new": str(new)}
    with pytest.raises(ValueError, match="document_path .* does not exist"):
        dr.replace_request(str(tmp_path / "x.SLDASM"), old, str(new))
    with pytest.raises(ValueError, match="new_reference .* does not exist"):
        dr.replace_request(str(asm), old, str(tmp_path / "x.SLDPRT"))
    with pytest.raises(ValueError, match="same file type"):
        dr.replace_request(str(asm), old, str(drw))
    with pytest.raises(ValueError, match="different file"):
        dr.replace_request(str(asm), str(new), str(new))


# ---- fake COM ----------------------------------------------------------------------


class _App:
    def __init__(self) -> None:
        self.refs: dict[str, list[str]] = {}
        self.open: set[str] = set()
        self.ignore = False

    def GetDocumentDependencies2(self, path, traverse, search, ro):  # noqa: N802, ANN001, ANN201
        return tuple(v for r in self.refs.get(path, []) for v in (Path(r).stem, r))

    def GetOpenDocumentByName(self, path: str) -> Any:  # noqa: N802
        return object() if path in self.open else None

    def ReplaceReferencedDocument(self, doc: str, old: str, new: str) -> bool:  # noqa: N802
        if self.ignore or doc in self.open:
            return False
        refs = self.refs.get(doc, [])
        if old not in refs:
            return False
        refs[refs.index(old)] = new
        return True


class _Mixin(dr.SolidWorksDocumentReferencesMixin):
    def __init__(self) -> None:
        self.swApp: Any = _App()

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
def files(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    asm, plate = tmp_path / "asm.SLDASM", tmp_path / "plate.SLDPRT"
    asm.write_text("x")
    plate.write_text("x")
    block = str(tmp_path / "block.SLDPRT")  # missing: a broken reference
    adapter = _Mixin()
    adapter.swApp.refs[str(asm)] = [block]
    return {"adapter": adapter, "asm": str(asm), "plate": str(plate), "block": block}


@pytest.mark.asyncio
async def test_list_and_replace(files: dict[str, Any]) -> None:
    adapter = files["adapter"]

    listed = await adapter.list_references(files["asm"])
    fixed = await adapter.replace_reference(
        files["asm"], files["block"], files["plate"]
    )

    assert listed.data["missing"] == [files["block"]]
    assert fixed.data["references"][0]["path"] == files["plate"]
    assert fixed.data["missing"] == [] and fixed.data["with"] == files["plate"]


@pytest.mark.asyncio
async def test_refusals(files: dict[str, Any]) -> None:
    adapter, asm = files["adapter"], files["asm"]

    gone = await adapter.list_references(asm.replace("asm", "nope"))
    bad = await adapter.replace_reference(asm, files["block"], "rel.SLDPRT")
    other = await adapter.replace_reference(
        asm, files["plate"] + "x.SLDPRT", files["plate"]
    )
    adapter.swApp.ignore = True
    ignored = await adapter.replace_reference(asm, files["block"], files["plate"])
    adapter.swApp.open.add(asm)
    still_open = await adapter.replace_reference(asm, files["block"], files["plate"])

    assert "does not exist" in (gone.error or "")
    assert "must be an absolute path" in (bad.error or "")
    assert "does not reference" in (other.error or "")
    assert "did not replace" in (ignored.error or "")
    assert "is open in SOLIDWORKS" in (still_open.error or "")


@pytest.mark.asyncio
async def test_nothing_referenced(files: dict[str, Any]) -> None:
    adapter = files["adapter"]
    adapter.swApp.refs[files["asm"]] = []

    none = await adapter.replace_reference(files["asm"], files["block"], files["plate"])

    assert "it references: nothing" in (none.error or "")


class _Document:
    def __init__(self, path: str, dirty: bool = True) -> None:
        self.path = path
        self.dirty = dirty

    def GetPathName(self) -> str:  # noqa: N802
        return self.path

    def GetSaveFlag(self) -> bool:  # noqa: N802
        return self.dirty


@pytest.mark.asyncio
async def test_batch_preflight(files: dict[str, Any], tmp_path: Path) -> None:
    adapter, asm, old, new = (files[k] for k in ("adapter", "asm", "block", "plate"))
    app = adapter.swApp
    sub = str(tmp_path / "sub.SLDASM")
    app.refs[asm].extend([sub, sub])
    app.GetDocuments = lambda: [_Document(p) for p in app.open]
    pair = {"old": old, "new": new}
    for args in (
        {},
        {"replacements": []},
        {"folder_map": {"relative": str(tmp_path)}},
        {"replacements": [pair, pair]},
        {"replacements": [pair], "folder_map": {}},
        {"replacements": [{"old": sub, "new": new}]},
        {"replacements": [{"old": str(tmp_path / "other.SLDPRT"), "new": new}]},
        {"replacements": [pair], "all_levels": True},
    ):
        result = await adapter.replace_references(asm, **args)
        assert not result.is_success
        assert app.refs[asm][0] == old
    Path(sub).touch()
    app.open.add(sub)
    result = await adapter.replace_references(asm, [pair], all_levels=True)
    assert "is open" in result.error and app.refs[asm][0] == old
    app.open.clear()
    app.refs[sub] = [old]
    result = await adapter.replace_references(asm, [pair], all_levels=True)
    assert result.data["replaced"] == 2
    assert result.data["unchanged"] == [sub, sub]
    assert app.refs[sub] == [new]
    assert len(result.data["documents"]) == 2


@pytest.mark.asyncio
async def test_batch_partial_and_masked(files: dict[str, Any], tmp_path: Path) -> None:
    adapter, asm, old, second = (files[k] for k in ("adapter", "asm", "block", "plate"))
    app = adapter.swApp
    app.GetDocuments = lambda: [_Document(p) for p in app.open]
    dest = tmp_path / "dst"
    dest.mkdir()
    mapping = {str(tmp_path): str(dest)}
    first = dest / Path(old).name
    first.touch()
    app.refs[asm].append(second)
    result = await adapter.replace_references(asm, folder_map=mapping)
    assert "does not exist" in result.error and app.refs[asm] == [old, second]
    (dest / Path(second).name).touch()
    real = app.ReplaceReferencedDocument
    app.ReplaceReferencedDocument = lambda d, o, n: o != second and real(d, o, n)
    result = await adapter.replace_references(asm, folder_map=mapping)
    assert second in result.error and "Earlier changes" in result.error
    assert app.refs[asm] == [str(first), second]
    app.refs[asm] = [second]
    app.ReplaceReferencedDocument = lambda *_: True
    result = await adapter.replace_references(asm, folder_map=mapping)
    assert second in result.error
    app.open.add(second)
    result = await adapter.replace_references(asm, folder_map=mapping)
    assert result.data["masked_by_open"][0]["old"] == second
    assert result.data["replaced"] == 1
    app.refs[asm] = [second, str(first)]
    result = await adapter.replace_references(
        asm, [{"old": second, "new": str(first)}, {"old": str(first), "new": second}]
    )
    assert "Overlapping" in result.error


@pytest.mark.asyncio
async def test_silent_save(files: dict[str, Any]) -> None:
    adapter = files["adapter"]
    adapter.currentModel = None
    assert not (await adapter.save_assembly_references()).is_success
    part = _Document(files["plate"])
    other = _Document(files["block"])
    model: Any = _Document(files["asm"])
    adapter.currentModel = model
    model.GetType = lambda: 2
    model.GetDependencies2 = lambda *args: (
        "plate",
        part.path,
        "closed",
        "closed.SLDPRT",
    )
    adapter.swApp.GetDocuments = lambda: [model, part, other]
    model.Save3 = lambda *_: False
    assert "errors" in (await adapter.save_assembly_references()).error
    model.Save3 = lambda *_: True
    assert part.path in (await adapter.save_assembly_references()).error

    def save(options: int, *args: Any) -> bool:
        assert options == 5
        model.dirty = part.dirty = False
        return True

    model.Save3 = save
    result = await adapter.save_assembly_references()
    assert result.data["saved_documents"] == [model.path, part.path]
    assert other.dirty
    model.SaveAs4 = lambda path, version, *args: version == 0 and save(*args)
    result = await adapter.save_assembly_references("copy.SLDASM")
    assert result.data["saved_documents"] == ["copy.SLDASM"]


def test_large_destination_tree(tmp_path: Path) -> None:
    """Repeated instances need one write per path and two reads per file."""
    src, dst = tmp_path / "src", tmp_path / "dst"
    src.mkdir()
    dst.mkdir()
    asm = tmp_path / "top.SLDASM"
    sub = src / "child.SLDASM"
    copy = dst / sub.name
    asm.touch()
    sub.touch()
    copy.touch()
    old = [str(src / f"part{i}.SLDPRT") for i in range(707)]
    new = [str(dst / Path(p).name) for p in old]
    for p in new:
        Path(p).touch()
    refs = {str(asm): [str(sub)] * 2, str(sub): old.copy(), str(copy): old.copy()}
    calls = []

    def read(doc: str) -> list[str]:
        calls.append(doc)
        return [v for p in refs[doc] for v in (Path(p).stem, p)]

    def replace(doc: str, source: str, target: str) -> bool:
        refs[doc] = [target if p == source else p for p in refs[doc]]
        return True

    result = dr.batch_replace(
        str(asm), None, {str(src): str(dst)}, True, set(), read, replace
    )
    assert result["replaced"] == 708
    assert refs[str(asm)] == [str(copy)] * 2
    assert refs[str(copy)] == new and refs[str(sub)] == old
    assert calls == [str(asm), str(copy)] * 2


# ---- a failed read, and paths on other computers -------------------------------------


@pytest.mark.asyncio
async def test_a_failed_read_is_not_an_empty_list(files: dict[str, Any]) -> None:
    def busy(*_args: Any) -> Any:
        raise RuntimeError("The RPC server is unavailable.")

    files["adapter"].swApp.GetDocumentDependencies2 = busy

    listed = await files["adapter"].list_references(files["asm"])

    assert not listed.is_success and "RPC server" in (listed.error or "")


@pytest.mark.parametrize(
    ("path", "expected"),
    [
        ("C:\\work\\a.SLDPRT", None),
        ("\\\\?\\C:\\work\\a.SLDPRT", None),
        ("\\\\Files\\s\\a.SLDPRT", "files"),
        ("//files/s/a.SLDPRT", "files"),
        ("\\\\?\\UNC\\files\\s\\a.SLDPRT", "files"),
        ("\\\\.\\unc\\files\\s\\a.SLDPRT", "files"),
        ("\\\\?\\GLOBALROOT\\Device\\Mup\\files\\s", "globalroot"),
        ("\\\\?", ""),
    ],
)
def test_server(path: str, expected: str | None) -> None:
    assert dr.server(path) == expected


def test_a_path_on_another_server_is_not_looked_up() -> None:
    """The name comes from inside the CAD file: checking it would contact it."""
    looked: list[str] = []

    def exists(path: str) -> bool:
        looked.append(path)
        return True

    remote = "\\\\attacker.example\\s\\part.SLDPRT"
    share = "\\\\files\\cad\\plate.SLDPRT"
    raw = ("part", remote, "plate", share, "block", "C:\\a\\block.SLDPRT")

    local = dr.describe(raw, exists, "C:\\a\\arm.SLDASM")
    same_share = dr.describe(raw, exists, "\\\\FILES\\cad\\arm.SLDASM")

    assert remote not in looked
    assert looked == ["C:\\a\\block.SLDPRT", share, "C:\\a\\block.SLDPRT"]
    assert local["references"][0] == {
        "name": "part",
        "path": remote,
        "missing": None,
        "network_path": True,
    }
    assert local["count"] == 3 and local["missing"] == []
    assert "network_path" not in same_share["references"][1]
