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
