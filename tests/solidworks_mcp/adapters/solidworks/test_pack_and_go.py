"""Pack and Go built from dependency reads, file copies and reference swaps.

The fake keeps each file's references inside the file itself (one path per
line), so a copy carries its original's references, as a real SOLIDWORKS file
does, until ``ReplaceReferencedDocument`` rewrites them (pitfall #124).
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io
from solidworks_mcp.adapters.solidworks import pack_and_go as pg


def test_target_names_flatten_and_rename_clashes() -> None:
    plan = pg.target_names(
        [
            "C:/a/arm.SLDASM",
            "C:/a/block.SLDPRT",
            "C:/b/Block.sldprt",
            "C:/c/block.SLDPRT",
        ],
        "C:/out",
    )

    assert [Path(p).name for p in plan.values()] == [
        "arm.SLDASM",
        "block.SLDPRT",
        "Block_2.sldprt",
        "block_3.SLDPRT",
    ]


def test_outside(tmp_path: Path) -> None:
    inside = tmp_path / "a.SLDPRT"
    inside.write_text("")
    refs = [
        ("a", str(inside)),
        ("gone", str(tmp_path / "gone.SLDPRT")),
        ("far", "C:/elsewhere/b.SLDPRT"),
    ]

    assert pg.outside(refs, str(tmp_path)) == [
        str(tmp_path / "gone.SLDPRT"),
        "C:/elsewhere/b.SLDPRT",
    ]


# ---- fake COM ----------------------------------------------------------------------


class _Doc:
    def __init__(self, dirty: bool) -> None:
        self.dirty = dirty

    def GetSaveFlag(self) -> bool:  # noqa: N802
        return self.dirty


class _App:
    def __init__(self) -> None:
        self.open: dict[str, _Doc] = {}
        self.refuse = False
        self.keep: str | None = None  # a reference the swap leaves behind

    @staticmethod
    def _read(path: str) -> list[str]:
        file = Path(path)
        return file.read_text().splitlines() if file.exists() else []

    def GetDocumentDependencies2(self, path, traverse, search, ro):  # noqa: N802, ANN001, ANN201
        return tuple(v for r in self._read(path) for v in (Path(r).stem, r))

    def GetOpenDocumentByName(self, path: str) -> Any:  # noqa: N802
        return self.open.get(path)

    def ReplaceReferencedDocument(self, doc: str, old: str, new: str) -> bool:  # noqa: N802
        if self.refuse:
            return False
        refs = self._read(doc)
        if old not in refs:
            return False
        if old != self.keep:
            refs[refs.index(old)] = new
        Path(doc).write_text("\n".join(refs))
        return True


class _Adapter(io.SolidWorksIOMixin):
    def __init__(self) -> None:
        self.swApp: Any = _App()

    def _adapter(self, owner: Any) -> Any:
        return self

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
def arm(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Any]:
    """arm.SLDASM uses wrist.SLDASM and a block; the wrist uses another block."""
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    src, sub = tmp_path / "src", tmp_path / "src" / "sub"
    sub.mkdir(parents=True)
    block, other = src / "block.SLDPRT", sub / "block.SLDPRT"
    wrist, asm = sub / "wrist.SLDASM", src / "arm.SLDASM"
    block.write_text("")
    other.write_text("")
    wrist.write_text(str(other))
    asm.write_text(f"{wrist}\n{block}")
    return {
        "adapter": _Adapter(),
        "asm": str(asm),
        "block": str(block),
        "other": str(other),
        "out": str(tmp_path / "out"),
    }


@pytest.mark.asyncio
async def test_pack_copies_and_repoints_every_level(arm: dict[str, Any]) -> None:
    result = await arm["adapter"].pack_and_go_assembly(arm["asm"], arm["out"])

    data = result.data
    out = Path(arm["out"])
    assert [Path(p).name for p in data["copied_files"]] == [
        "arm.SLDASM",
        "block.SLDPRT",
        "block_2.SLDPRT",
        "wrist.SLDASM",
    ]
    assert data["renamed"] == {arm["other"]: "block_2.SLDPRT"}
    assert data["relinked"] == 3 and data["references_checked"] == 3
    assert data["masked_by_open"] == []
    assert (out / "arm.SLDASM").read_text().splitlines() == [
        str(out / "wrist.SLDASM"),
        str(out / "block.SLDPRT"),
    ]
    assert (out / "wrist.SLDASM").read_text() == str(out / "block_2.SLDPRT")
    assert Path(arm["asm"]).read_text().endswith(arm["block"])  # original untouched


@pytest.mark.asyncio
async def test_refusals(arm: dict[str, Any], tmp_path: Path) -> None:
    adapter, app = arm["adapter"], arm["adapter"].swApp
    app.open[arm["block"]] = _Doc(dirty=True)
    app.open[arm["asm"]] = _Doc(dirty=False)
    unsaved = await adapter.pack_and_go_assembly(arm["asm"], arm["out"])
    app.open.clear()
    app.refuse = True
    refused = await adapter.pack_and_go_assembly(arm["asm"], arm["out"])
    app.refuse, app.keep = False, arm["block"]
    stray = await adapter.pack_and_go_assembly(arm["asm"], str(tmp_path / "o2"))
    Path(arm["other"]).unlink()
    missing = await adapter.pack_and_go_assembly(arm["asm"], arm["out"])

    assert unsaved.error.startswith("Pack and Go failed: Error in pack_and_go")
    assert f"Save these first; Pack and Go copies files as saved: {arm['block']}" in (
        unsaved.error
    )
    assert "SOLIDWORKS did not repoint" in refused.error
    assert f"still uses files outside {tmp_path / 'o2'}: {arm['block']}" in (
        stray.error
    )
    assert f"1 file(s) the assembly uses are not on disk: {arm['other']}" in (
        missing.error
    )


@pytest.mark.asyncio
async def test_an_open_original_masks_the_readback(arm: dict[str, Any]) -> None:
    """SOLIDWORKS reads a reference back as the open same-named original."""
    adapter, app = arm["adapter"], arm["adapter"].swApp
    app.open[arm["block"]] = _Doc(dirty=False)
    app.keep = arm["block"]  # the copy reads back as the open original

    result = await adapter.pack_and_go_assembly(arm["asm"], arm["out"])

    assert result.data["masked_by_open"] == [arm["block"]]


@pytest.mark.asyncio
async def test_unread_references_are_not_no_references(
    arm: dict[str, Any], tmp_path: Path
) -> None:
    """A COM failure or an empty answer must not pack the assembly alone."""
    adapter, app = arm["adapter"], arm["adapter"].swApp
    real = app.GetDocumentDependencies2

    def busy(*_args: Any) -> Any:
        raise RuntimeError("The RPC server is unavailable.")

    app.GetDocumentDependencies2 = busy
    failed = await adapter.pack_and_go_assembly(arm["asm"], arm["out"])
    app.GetDocumentDependencies2 = lambda *_args: None
    empty = await adapter.pack_and_go_assembly(arm["asm"], arm["out"])
    nothing_copied = not Path(arm["out"]).exists()
    app.GetDocumentDependencies2 = lambda path, *rest: (
        () if path.startswith(arm["out"]) else real(path, *rest)
    )
    unread_copy = await adapter.pack_and_go_assembly(arm["asm"], arm["out"])

    assert "RPC server is unavailable" in failed.error
    assert f"listed no files that {arm['asm']} uses" in empty.error
    assert nothing_copied
    assert "lists no references" in unread_copy.error


@pytest.mark.asyncio
async def test_a_folder_of_originals_is_refused(arm: dict[str, Any]) -> None:
    """Packing into sub/ would put the other block.SLDPRT over the one there."""
    original = Path(arm["other"])
    original.write_text("")
    before = {p.name: p.read_text() for p in original.parent.iterdir()}

    result = await arm["adapter"].pack_and_go_assembly(arm["asm"], str(original.parent))

    assert "target_dir holds files this assembly uses" in result.error
    assert str(original) in result.error
    assert {p.name: p.read_text() for p in original.parent.iterdir()} == before
