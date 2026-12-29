"""Regression tests for ``save_file``'s save-over-own-path data loss.

Passing the document's own path to ``save_file`` used to take the Save-As
branch, which closed the document and deleted the file on disk before calling
``SaveAs3`` on the now-closed document. The result was an empty part and lost
geometry.

These tests drive the adapter with fakes, so they need no SolidWorks.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import io as io_mod


class _FakeModel:
    """Stands in for IModelDoc2, recording which save path was taken."""

    def __init__(self, path: str) -> None:
        self._path = path
        self.save3_calls = 0
        self.save_as3_calls: list[str] = []

    def GetPathName(self) -> str:
        """Return the document's current on-disk path."""
        return self._path

    def Save3(self, options: int, errors: Any, warnings: Any) -> bool:
        """Plain save; leaves the file where it is."""
        self.save3_calls += 1
        return True

    def SaveAs3(self, path: str, version: int, options: int) -> bool:
        """Save-As; writes the document to a new path."""
        self.save_as3_calls.append(path)
        Path(path).write_bytes(b"saved-as geometry")
        return True


class _OpenDoc:
    """Another open document: its path and title."""

    Visible = True

    def __init__(self, path: str, title: str) -> None:
        self._path, self._title = path, title

    def GetSaveFlag(self) -> bool:
        """Nothing to save."""
        return False

    def GetPathName(self) -> str:
        """Return where the document is saved."""
        return self._path

    def GetTitle(self) -> str:
        """Return the document's title."""
        return self._title


class _FakeApp:
    """Stands in for ISldWorks, recording CloseDoc arguments."""

    def __init__(self, *open_docs: Any) -> None:
        self.closed: list[str] = []
        self.open_docs = list(open_docs)
        #: "open": a dialog keeps the window open; "loaded": an open assembly
        #: keeps the closed part in memory, without a window.
        self.stuck = ""
        self.listable = self.lists_after_close = True
        self.active_unreadable = False

    def GetOpenDocumentByName(self, name: str) -> Any:
        """The open document at path ``name``, or None."""
        for doc in self.open_docs:
            if os.path.normcase(doc.GetPathName()) == os.path.normcase(name):
                return doc
        return None

    def CloseDoc(self, name: str) -> None:
        """Record the document SolidWorks was asked to close, and close it."""
        self.closed.append(name)
        self.listable = self.lists_after_close
        if self.stuck == "open":
            return
        for doc in list(self.open_docs):
            if name in (doc.GetPathName(), doc.GetTitle()):
                if self.stuck == "loaded":
                    doc.Visible = False
                else:
                    self.open_docs.remove(doc)

    def GetDocuments(self) -> tuple[Any, ...]:
        """Every document in memory, with a window or without."""
        if not self.listable:
            raise RuntimeError("busy")
        return tuple(self.open_docs)

    @property
    def ActiveDoc(self) -> Any:
        """The last document with a window, unless told otherwise."""
        if self.active_unreadable:
            raise RuntimeError("busy")
        shown = [d for d in self.open_docs if getattr(d, "Visible", True)]
        return shown[-1] if shown else None


class _FakeAdapter:
    """Minimal adapter surface used by SolidWorksIOMixin.save_file."""

    def __init__(self, model: _FakeModel, app: _FakeApp) -> None:
        self.currentModel = model
        self.swApp = app

    def _attempt(self, fn, default=None):
        """Call fn, swallowing failures the way the real adapter does."""
        try:
            return fn()
        except Exception:
            return default

    @staticmethod
    def _get_attr_or_call(obj: Any, name: str) -> Any:
        """Read a member that may be a property or a zero-arg method."""
        member = getattr(obj, name, None)
        return member() if callable(member) else member

    def _handle_com_operation(self, _name: str, operation):
        """Run the operation directly; COM plumbing is not under test here."""
        from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus

        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=operation())
        except Exception as exc:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))


def _mixin_for(adapter: _FakeAdapter) -> Any:
    """Bind SolidWorksIOMixin to a fake adapter."""
    mixin = io_mod.SolidWorksIOMixin()
    mixin._adapter = lambda _self: adapter  # type: ignore[method-assign]
    return mixin


@pytest.mark.asyncio
async def test_saving_to_own_path_preserves_the_file(tmp_path: Path) -> None:
    """The regression: saving over the document's own path must not delete it."""
    part = tmp_path / "bracket.sldprt"
    part.write_bytes(b"original geometry")
    original_size = part.stat().st_size

    model = _FakeModel(str(part))
    app = _FakeApp()
    result = await _mixin_for(_FakeAdapter(model, app)).save_file(str(part))

    assert result.is_success, result.error
    # The file must still be there, with its contents intact.
    assert part.exists()
    assert part.read_bytes() == b"original geometry"
    assert part.stat().st_size == original_size

    # It must take the plain-Save path, and must not close the document
    # being saved or Save-As over itself.
    assert model.save3_calls == 1
    assert model.save_as3_calls == []
    assert app.closed == []


@pytest.mark.asyncio
async def test_saving_to_own_path_is_case_and_separator_insensitive(
    tmp_path: Path,
) -> None:
    """Windows paths differing only in case are still the same file."""
    part = tmp_path / "Bracket.SLDPRT"
    part.write_bytes(b"original geometry")

    model = _FakeModel(str(part))
    app = _FakeApp()
    # Same file, spelled differently.
    odd_case = str(part).upper() if os.name == "nt" else str(part)
    result = await _mixin_for(_FakeAdapter(model, app)).save_file(odd_case)

    assert result.is_success, result.error
    assert part.read_bytes() == b"original geometry"
    if os.name == "nt":
        assert model.save3_calls == 1
        assert model.save_as3_calls == []


@pytest.mark.asyncio
async def test_saving_to_a_new_path_still_uses_save_as(tmp_path: Path) -> None:
    """Save-As to a genuinely different path is unaffected by the fix."""
    part = tmp_path / "bracket.sldprt"
    part.write_bytes(b"original geometry")
    target = tmp_path / "copy.sldprt"

    model = _FakeModel(str(part))
    app = _FakeApp()
    result = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))

    assert result.is_success, result.error
    assert target.exists()
    assert model.save_as3_calls == [str(target)]
    assert model.save3_calls == 0
    # Nothing holds the target path open, so nothing is closed.
    assert app.closed == []
    assert part.read_bytes() == b"original geometry"


@pytest.mark.asyncio
async def test_failed_save_as_leaves_the_existing_target_intact(
    tmp_path: Path,
) -> None:
    """A rejected Save-As must not have already deleted the target."""
    part = tmp_path / "bracket.sldprt"
    part.write_bytes(b"original geometry")
    target = tmp_path / "existing.sldprt"
    target.write_bytes(b"valuable existing file")

    class _RefusingModel(_FakeModel):
        def SaveAs3(self, path: str, version: int, options: int) -> bool:
            """Refuse the save without writing anything."""
            self.save_as3_calls.append(path)
            return False

    model = _RefusingModel(str(part))
    result = await _mixin_for(_FakeAdapter(model, _FakeApp())).save_file(str(target))

    assert not result.is_success
    # The old file survives, because nothing is deleted up front.
    assert target.read_bytes() == b"valuable existing file"


@pytest.mark.asyncio
async def test_save_as_closes_only_the_document_open_at_the_target(
    tmp_path: Path,
) -> None:
    """Another document saved at the target path is closed, by that path."""
    target = tmp_path / "copy.sldprt"
    holder = _OpenDoc(str(target), "copy.sldprt")
    model = _FakeModel("")
    app = _FakeApp(holder)
    result = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))

    assert result.is_success, result.error
    assert app.closed == [str(target)]
    assert model.save_as3_calls == [str(target)]


@pytest.mark.asyncio
async def test_save_as_never_closes_the_unsaved_document_being_saved(
    tmp_path: Path,
) -> None:
    """The regression: an unsaved part titled like its target is not closed.

    create_part titles a new part with its name, so closing "by file name"
    closed the part being saved, and SaveAs3 then failed on a dead document.
    """
    target = tmp_path / "ShelfBracket.SLDPRT"
    model = _FakeModel("")
    app = _FakeApp()
    app.GetOpenDocumentByName = lambda name: model  # SolidWorks matches the title
    result = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))

    assert result.is_success, result.error
    assert app.closed == []
    assert model.save_as3_calls == [str(target)]


def test_close_other_document_at_skips_what_it_cannot_confirm(
    tmp_path: Path,
) -> None:
    """No app, a document elsewhere, or an unsaved one: nothing closed."""
    target = str(tmp_path / "part.sldprt")
    model = _FakeModel("")
    io_mod._close_other_document_at(_FakeAdapter(model, None), target)

    for doc in (
        _OpenDoc(str(tmp_path / "other.sldprt"), "other.sldprt"),
        _OpenDoc("", "Part3"),
    ):
        app = _FakeApp()
        app.GetOpenDocumentByName = lambda name, doc=doc: doc
        io_mod._close_other_document_at(_FakeAdapter(model, app), target)
        assert app.closed == []


# ---- a save is judged by SolidWorks' answer, not by the file being there -----------


class _Dirty(_FakeModel):
    """A document with unsaved changes whose saves do what ``answer`` says."""

    def __init__(
        self, path: str, answer: Any = False, code: int = 0, dirty: bool = True
    ) -> None:
        super().__init__(path)
        self.answer, self.code, self.dirty = answer, code, dirty
        self.writes: bytes | None = None

    def GetSaveFlag(self) -> bool:
        """Whether the document has unsaved changes."""
        return self.dirty

    def GetTitle(self) -> str:
        """The document's title."""
        return "bracket"

    def Save3(self, options: int, errors: Any, warnings: Any) -> Any:
        """Answer as told, setting the error bits like SolidWorks does."""
        self.save3_calls += 1
        errors.value = self.code
        if self.writes is not None:
            Path(self._path).write_bytes(self.writes)
        return self.answer


def _part(tmp_path: Path, name: str = "bracket.sldprt") -> Path:
    part = tmp_path / name
    part.write_bytes(b"OLD")
    return part


@pytest.mark.asyncio
@pytest.mark.parametrize("own_path", [False, True])
@pytest.mark.parametrize(
    ("answer", "code", "reason"),
    [
        (False, 2, r"Save3 error 2: the file is read-only"),
        (True, 16, r"Save3 error 16: the file is locked"),
        (False, 0, r"Save3 returned False"),
    ],
)
async def test_a_refused_save_is_an_error(
    tmp_path: Path, own_path: bool, answer: Any, code: int, reason: str
) -> None:
    """The file from an earlier save is no proof of this one."""
    part = _part(tmp_path)
    model = _Dirty(str(part), answer, code)

    result = await _mixin_for(_FakeAdapter(model, _FakeApp())).save_file(
        str(part) if own_path else None
    )

    assert not result.is_success
    assert "Failed to save file" in result.error and reason in result.error
    assert part.read_bytes() == b"OLD"


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [False, None, 0])
async def test_a_good_save_with_an_odd_answer_is_not_a_failure(
    tmp_path: Path, answer: Any
) -> None:
    """A document with nothing left to save proves the save."""
    clean = _Dirty(str(_part(tmp_path)), answer, dirty=False)
    clean.writes = b"NEW GEOMETRY"

    result = await _mixin_for(_FakeAdapter(clean, _FakeApp())).save_file()

    assert result.is_success, result.error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "code", "dirty"),
    [
        (False, 0, True),
        (0, 0, True),
        (True, 1, True),
        (False, 2, None),
        (None, 0, True),
        # SolidWorks says it saved, and still has unsaved changes.
        (True, 0, True),
        # Error bits count, whatever else it says.
        (False, 2, False),
        (True, 1, False),
        (None, 1, False),
    ],
)
async def test_a_changed_file_does_not_overrule_a_failed_save(
    tmp_path: Path, answer: Any, code: int, dirty: Any
) -> None:
    """Half a file has a new time too; the document must stay open."""
    model = _Dirty(str(_part(tmp_path)), answer, code, dirty)
    model.writes = b"HALF"
    app = _FakeApp(model)
    adapter = _FakeAdapter(model, app)

    result = await _mixin_for(adapter).close_model(save=True)

    assert not result.is_success and "Failed to save file" in result.error
    assert app.closed == [] and adapter.currentModel is model


@pytest.mark.asyncio
async def test_a_changed_file_counts_when_nothing_else_can_be_read(
    tmp_path: Path,
) -> None:
    """No answer from Save3 and no save flag: the file is what there is."""
    model = _Dirty(str(_part(tmp_path)), None, dirty=None)
    model.writes = b"NEW GEOMETRY"
    assert (await _mixin_for(_FakeAdapter(model, _FakeApp())).save_file()).is_success


@pytest.mark.asyncio
async def test_an_empty_file_is_no_save(tmp_path: Path) -> None:
    model = _Dirty(str(_part(tmp_path)), True, dirty=False)
    model.writes = b""
    in_place = await _mixin_for(_FakeAdapter(model, _FakeApp())).save_file()

    class _Empty(_FakeModel):
        def SaveAs3(self, path: str, version: int, options: int) -> int:
            """Report success (0) over an empty file."""
            Path(path).write_bytes(b"")
            return 0

    copy = await _mixin_for(_FakeAdapter(_Empty(""), _FakeApp())).save_file(
        str(tmp_path / "copy.sldprt")
    )
    assert not in_place.is_success and "is empty" in in_place.error
    assert not copy.is_success and "is empty" in copy.error


@pytest.mark.asyncio
async def test_a_document_never_saved_has_nowhere_to_go(tmp_path: Path) -> None:
    model = _Dirty("", True)

    result = await _mixin_for(_FakeAdapter(model, _FakeApp())).save_file()

    assert not result.is_success
    assert "has never been saved" in result.error and "save_as" in result.error
    assert model.save3_calls == 0


@pytest.mark.asyncio
async def test_a_save_that_leaves_no_file_is_an_error(tmp_path: Path) -> None:
    model = _Dirty(str(tmp_path / "gone.sldprt"), True)

    result = await _mixin_for(_FakeAdapter(model, _FakeApp())).save_file()

    assert not result.is_success and "File not written after save" in result.error


@pytest.mark.asyncio
async def test_save_as_needs_more_than_an_old_file_at_the_target(
    tmp_path: Path,
) -> None:
    """A success code with the earlier file untouched and the document unmoved."""
    part, target = _part(tmp_path), _part(tmp_path, "other.sldprt")

    class _SaysYes(_FakeModel):
        def SaveAs3(self, path: str, version: int, options: int) -> int:
            """Report success (0) and write nothing."""
            return 0

    result = await _mixin_for(_FakeAdapter(_SaysYes(str(part)), _FakeApp())).save_file(
        str(target)
    )

    assert not result.is_success and "still holds the earlier file" in result.error


@pytest.mark.asyncio
async def test_save_as_that_moved_the_document_is_a_success(tmp_path: Path) -> None:
    """A failure code is overruled only by a written file the document lives in."""
    part, target = _part(tmp_path), tmp_path / "copy.sldprt"

    class _Odd(_FakeModel):
        moves = True

        def SaveAs3(self, path: str, version: int, options: int) -> int:
            """Write the file, answer with a code."""
            Path(path).write_bytes(b"saved-as geometry")
            if self.moves:
                self._path = path
            return 1

    moved = await _mixin_for(_FakeAdapter(_Odd(str(part)), _FakeApp())).save_file(
        str(target)
    )
    unmoved = _Odd(str(part))
    unmoved.moves = False
    refused = await _mixin_for(_FakeAdapter(unmoved, _FakeApp())).save_file(
        str(tmp_path / "third.sldprt")
    )

    assert moved.is_success, moved.error
    assert not refused.is_success
    assert "SaveAs3 error 1: general save error" in refused.error


@pytest.mark.asyncio
async def test_save_as_refuses_a_target_open_with_unsaved_changes(
    tmp_path: Path,
) -> None:
    """Closing that document would lose its edits."""
    part, target = _part(tmp_path), _part(tmp_path, "b.sldprt")
    holder = _OpenDoc(str(target), "b.sldprt")
    holder.GetSaveFlag = lambda: True  # type: ignore[attr-defined]
    model, app = _FakeModel(str(part)), _FakeApp(holder)

    refused = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))

    assert not refused.is_success and "with unsaved changes" in refused.error
    assert app.closed == [] and model.save_as3_calls == []
    assert target.read_bytes() == b"OLD"

    holder.GetSaveFlag = lambda: False  # type: ignore[attr-defined]
    saved = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))
    assert saved.is_success, saved.error
    assert app.closed == [str(target)]


# ---- close_model(save=True) --------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("saved_before", [True, False])
async def test_close_model_keeps_a_document_it_could_not_save(
    tmp_path: Path, saved_before: bool
) -> None:
    path = str(_part(tmp_path)) if saved_before else ""
    model, app = _Dirty(path, False, 2), _FakeApp()
    adapter = _FakeAdapter(model, app)

    result = await _mixin_for(adapter).close_model(save=True)

    assert not result.is_success
    assert app.closed == [] and adapter.currentModel is model


@pytest.mark.asyncio
async def test_close_model_saves_then_closes(tmp_path: Path) -> None:
    order: list[str] = []
    model, app = _Dirty(str(_part(tmp_path)), True, dirty=False), _FakeApp()
    real_save, real_close = model.Save3, app.CloseDoc
    model.Save3 = lambda *a: order.append("save") or real_save(*a)  # type: ignore[method-assign]
    app.CloseDoc = lambda name: order.append("close") or real_close(name)  # type: ignore[method-assign]
    adapter = _FakeAdapter(model, app)

    result = await _mixin_for(adapter).close_model(save=True)

    assert result.is_success, result.error
    assert order == ["save", "close"] and adapter.currentModel is None
    assert app.closed == [str(tmp_path / "bracket.sldprt")]


# ---- closing is checked ------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize("flag", [None, "unreadable", "raises", "absent"])
async def test_save_as_keeps_a_target_whose_state_is_unknown(
    tmp_path: Path, flag: Any
) -> None:
    """Unknown is not clean: closing it could lose edits."""
    part, target = _part(tmp_path), _part(tmp_path, "b.sldprt")
    holder: Any = _OpenDoc(str(target), "b.sldprt")

    def read() -> Any:
        if flag == "raises":
            raise RuntimeError("busy")
        return flag

    holder.GetSaveFlag = None if flag == "absent" else read
    model, app = _FakeModel(str(part)), _FakeApp(holder)

    refused = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))

    assert not refused.is_success and "could not be read" in refused.error
    assert app.closed == [] and model.save_as3_calls == []
    assert target.read_bytes() == b"OLD"


@pytest.mark.asyncio
@pytest.mark.parametrize("save", [False, True])
async def test_close_model_reports_a_document_still_open(
    tmp_path: Path, save: bool
) -> None:
    """An add-in's "Save changes?" left it open, and close reported success."""
    model: Any = _Dirty(str(_part(tmp_path)), True, dirty=False)
    model.Visible = True
    app = _FakeApp(model)
    app.stuck = "open"
    adapter = _FakeAdapter(model, app)

    result = await _mixin_for(adapter).close_model(save=save)

    assert not result.is_success and "still open" in result.error
    assert adapter.currentModel is model

    app.stuck = ""
    assert (await _mixin_for(adapter).close_model()).is_success
    assert adapter.currentModel is None


@pytest.mark.asyncio
async def test_a_part_an_open_assembly_keeps_loaded_is_closed(tmp_path: Path) -> None:
    """Its window is gone; SolidWorks keeps the part in memory for the assembly."""
    model: Any = _Dirty(str(_part(tmp_path)), True, dirty=False)
    app = _FakeApp(model)
    app.stuck = "loaded"
    adapter = _FakeAdapter(model, app)

    assert (await _mixin_for(adapter).close_model()).is_success
    assert adapter.currentModel is None


@pytest.mark.asyncio
async def test_save_as_stops_when_the_target_stays_open(tmp_path: Path) -> None:
    target = _part(tmp_path, "b.sldprt")
    model, app = _FakeModel(""), _FakeApp(_OpenDoc(str(target), "b.sldprt"))
    app.stuck = "open"

    result = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))

    assert not result.is_success and "still open" in result.error
    assert model.save_as3_calls == [] and target.read_bytes() == b"OLD"


@pytest.mark.asyncio
async def test_a_document_still_active_is_open_when_the_list_fails(
    tmp_path: Path,
) -> None:
    """GetDocuments failed after CloseDoc, and that counted as closed."""
    model: Any = _Dirty(str(_part(tmp_path)), True, dirty=False)
    model.Visible = True
    app = _FakeApp(model)
    app.stuck, app.lists_after_close = "open", False
    adapter = _FakeAdapter(model, app)

    result = await _mixin_for(adapter).close_model()

    assert not result.is_success and "still open" in result.error
    assert adapter.currentModel is model


@pytest.mark.asyncio
async def test_an_empty_list_does_not_overrule_the_active_document(
    tmp_path: Path,
) -> None:
    model: Any = _Dirty(str(_part(tmp_path)), True, dirty=False)
    app = _FakeApp(model)
    app.stuck = "open"
    app.GetDocuments = lambda: None  # type: ignore[method-assign,assignment]
    adapter = _FakeAdapter(model, app)

    assert not (await _mixin_for(adapter).close_model()).is_success
    assert adapter.currentModel is model


class _Gone(Exception):
    """``pywintypes.com_error``: the HRESULT comes first."""


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("visible", "outcome"),
    [
        (True, "still open"),  # behind another window
        (False, None),  # loaded for an open assembly
        (_Gone(-2147417848, "disconnected"), None),  # what a closed one answers
        (_Gone(-2147418111, "call rejected"), "could not be confirmed"),
        (None, "could not be confirmed"),
    ],
)
async def test_the_documents_own_handle_answers_when_nothing_else_does(
    tmp_path: Path, visible: Any, outcome: str | None
) -> None:
    class _Model(_Dirty):
        @property
        def Visible(self) -> Any:
            """Whether it has a window, or the error a closed document gives."""
            if isinstance(visible, Exception):
                raise visible
            return visible

    model = _Model(str(_part(tmp_path)), True, dirty=False)
    app = _FakeApp(model)
    app.stuck, app.lists_after_close, app.active_unreadable = "open", False, True
    adapter = _FakeAdapter(model, app)

    result = await _mixin_for(adapter).close_model()

    if outcome is None:
        assert result.is_success, result.error
        assert adapter.currentModel is None
    else:
        assert not result.is_success and outcome in result.error
        assert adapter.currentModel is model


@pytest.mark.asyncio
async def test_a_document_in_the_list_without_a_name_is_not_overlooked(
    tmp_path: Path,
) -> None:
    model: Any = _Dirty(str(_part(tmp_path)), True, dirty=False)
    nameless = _OpenDoc("", "")
    app = _FakeApp(model, nameless)
    app.active_unreadable = True
    model.Visible = None
    adapter = _FakeAdapter(model, app)

    result = await _mixin_for(adapter).close_model()

    assert not result.is_success and "could not be confirmed" in result.error


@pytest.mark.asyncio
async def test_save_as_stops_when_closing_cannot_be_confirmed(tmp_path: Path) -> None:
    target = _part(tmp_path, "b.sldprt")
    holder: Any = _OpenDoc(str(target), "b.sldprt")
    holder.Visible = None
    model, app = _FakeModel(""), _FakeApp(holder)
    app.lists_after_close, app.active_unreadable = False, True

    result = await _mixin_for(_FakeAdapter(model, app)).save_file(str(target))

    assert not result.is_success and "could not be confirmed" in result.error
    assert model.save_as3_calls == [] and target.read_bytes() == b"OLD"
