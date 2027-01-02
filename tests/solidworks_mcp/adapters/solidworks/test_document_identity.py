"""The document a tool works on must be the one active in SolidWorks.

The fake session follows what live SOLIDWORKS 2025 does: two handles to one
document compare equal, a handle to a closed document raises "disconnected",
and somebody can activate, open or close a document at any time without the
adapter being told.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import document_identity as identity

A, B = r"C:\models\a.SLDPRT", r"C:\models\b.SLDPRT"


class _Document:
    """One document; ``handle()`` gives a new dispatch for it, as COM does."""

    def __init__(self, path: str = "", title: str = "", kind: int = 1) -> None:
        self.path, self.kind = path, kind
        self.title = title or path.rsplit("\\", 1)[-1]
        self.pointer = object()
        self.closed = False
        self.saves = 0
        self.changed: Any = None  # the save flag; None: until it is saved
        self.saved_as: list[str] = []
        self.changes: list[Any] = []
        self.sketch: Any = None
        self.sketch_manager = SimpleNamespace(AddToDB=False)

    def handle(self) -> _Handle:
        return _Handle(self)


class _Handle:
    def __init__(self, document: _Document) -> None:
        self._oleobj_ = document.pointer
        self._document = document

    def _alive(self) -> _Document:
        if self._document.closed:
            raise RuntimeError("The object invoked has disconnected from its clients.")
        return self._document

    def GetPathName(self) -> str:
        return self._alive().path

    def GetTitle(self) -> str:
        return self._alive().title

    def GetType(self) -> int:
        return self._alive().kind

    def GetSaveFlag(self) -> bool:
        document = self._alive()
        return document.saves == 0 if document.changed is None else document.changed

    def Save3(self, *_args: Any) -> bool:
        self._alive().saves += 1
        return True

    def SaveAs3(self, path: str, *_args: Any) -> int:
        self._alive().saved_as.append(path)
        with open(path, "wb") as out:
            out.write(b"exported")
        return 0

    @property
    def Extension(self) -> Any:
        document = self._alive()
        return SimpleNamespace(
            SetUserPreferenceDouble=lambda *args: document.changes.append(args),
            GetUserPreferenceDouble=lambda *_args: 0.001,
        )

    @property
    def SelectionManager(self) -> Any:
        self._alive()
        return SimpleNamespace(GetSelectedObjectCount2=lambda _mark: 0)

    def ClearSelection2(self, _all: bool) -> None:
        self._alive().changes.append("selection cleared")

    @property
    def SketchManager(self) -> Any:
        manager = self._alive().sketch_manager
        manager.ActiveSketch = self._alive().sketch
        return manager


class _App:
    """``ISldWorks`` over a list of documents."""

    def __init__(self, *documents: _Document) -> None:
        self._oleobj_ = object()
        self.documents = list(documents)
        self.active: _Document | None = documents[-1] if documents else None
        self.refuse_activation = False
        self.unreadable = False
        # Somebody activates this document after so many more reads of ActiveDoc.
        self.switch: tuple[int, _Document] | None = None
        self.calls: list[tuple[str, str]] = []

    @property
    def ActiveDoc(self) -> _Handle | None:
        if self.unreadable:
            raise AttributeError("<unknown>.ActiveDoc")
        if self.switch is not None:
            reads, other = self.switch
            if reads == 0:
                self.active, self.switch = other, None
            else:
                self.switch = (reads - 1, other)
        return self.active.handle() if self.active else None

    def RevisionNumber(self) -> str:
        return "33.5.0"

    def _find(self, name: str) -> _Document | None:
        wanted = name.casefold()
        return next(
            (
                d
                for d in self.documents
                if wanted in (d.path.casefold(), d.title.casefold())
            ),
            None,
        )

    def GetDocuments(self) -> tuple[_Handle, ...]:
        return tuple(d.handle() for d in self.documents)

    def GetOpenDocumentByName(self, name: str) -> _Handle | None:
        found = self._find(name)
        return found.handle() if found else None

    def ActivateDoc3(self, name: str, *_args: Any) -> _Handle | None:
        self.calls.append(("activate", name))
        found = self._find(name)
        if found is None or self.refuse_activation:
            return None
        self.active = found
        return found.handle()

    def CloseDoc(self, name: str) -> None:
        self.calls.append(("close", name))
        self.user_closes(self._find(name))

    def OpenDoc6(self, path: str, kind: int, *_args: Any) -> _Handle:
        found = self._find(path)
        if found is None:
            found = _Document(path, kind=kind)
            found.changed = False
            self.documents.append(found)
        return found.handle()

    # What a person does in the SolidWorks window.
    def user_activates(self, document: _Document) -> None:
        self.active = document

    def user_closes(self, document: _Document | None) -> None:
        assert document is not None
        document.closed = True
        self.documents.remove(document)
        if self.active is document:
            self.active = self.documents[-1] if self.documents else None


@pytest.fixture
def session(monkeypatch: pytest.MonkeyPatch) -> Any:
    """An adapter working on A, with B open too and A active."""
    prefix = "solidworks_mcp.adapters.pywin32_adapter."
    monkeypatch.setattr(prefix + "PYWIN32_AVAILABLE", True)
    monkeypatch.setattr(prefix + "platform.system", lambda: "Windows")
    adapter = PyWin32Adapter({})
    a, b = _Document(A), _Document(B)
    app = _App(b, a)
    adapter.swApp = app
    adapter.currentModel = a.handle()
    monkeypatch.setattr(adapter, "is_connected", lambda: True)
    return SimpleNamespace(adapter=adapter, app=app, a=a, b=b)


def _refused(result: Any, *names: str) -> str:
    assert result.is_error, result
    assert "document_conflict" in (result.metadata or {}), result
    for name in names:
        assert name in result.error
    return str(result.error)


# ---- comparing documents ----------------------------------------------------------


def test_two_handles_to_one_document_are_the_same(session) -> None:
    assert identity.same_document(
        session.adapter, session.a.handle(), session.a.handle()
    )
    assert (
        identity.same_document(session.adapter, session.a.handle(), session.b.handle())
        is False
    )


def test_paths_are_compared_normalised(session) -> None:
    other = _Document(A.upper().replace("\\MODELS", "\\x\\..\\MODELS"))
    assert identity.same_document(session.adapter, session.a.handle(), other.handle())


SHARED = r"\\server\share\models\a.SLDPRT"


@pytest.mark.parametrize(
    ("one", "other", "same"),
    [
        (A, "c:/MODELS/A.sldprt", True),
        (A, r"C:\models\.\x\..\a.SLDPRT", True),
        (SHARED, "//SERVER/Share/models/x/../A.sldprt", True),
        (A, r"D:\models\a.SLDPRT", False),
        (A, r"C:\models\old\a.SLDPRT", False),
        (A, r"C:\models\..\a.SLDPRT", False),
        (A, B, False),
        (A, SHARED, False),
        (SHARED, r"\\other\share\models\a.SLDPRT", False),
        (SHARED, r"\\server\other\models\a.SLDPRT", False),
        # ".." does not climb out of a share.
        (SHARED, r"\\server\other\..\share\models\a.SLDPRT", False),
    ],
)
def test_paths_follow_windows_rules_on_every_host(one, other, same) -> None:
    assert identity.same_path(one, other) is same
    assert identity.same_path(other, one) is same


def test_unsaved_documents_are_told_apart(session) -> None:
    one, two = _Document(title="Part1"), _Document(title="Part1")
    adapter = session.adapter
    assert identity.same_document(adapter, one.handle(), one.handle())
    assert identity.same_document(adapter, one.handle(), two.handle()) is False
    # Same title, but one of them has a file.
    saved = _Document(r"C:\models\Part1", title="Part1")
    assert identity.same_document(adapter, one.handle(), saved.handle()) is False


def test_a_closed_document_cannot_be_compared(session) -> None:
    handle = session.a.handle()
    session.a.closed = True
    assert identity.same_document(session.adapter, handle, session.b.handle()) is None


# ---- refusing ambiguous work ------------------------------------------------------


@pytest.mark.asyncio
async def test_save_is_refused_after_a_switch_in_the_window(session) -> None:
    session.app.user_activates(session.b)
    error = _refused(await session.adapter.save_file(), A, B)
    assert "activate_document" in error
    assert (session.a.saves, session.b.saves) == (0, 0)


@pytest.mark.asyncio
async def test_save_as_is_refused_and_writes_nothing(session, tmp_path) -> None:
    session.app.user_activates(session.b)
    target = tmp_path / "new" / "copy.SLDPRT"
    _refused(await session.adapter.save_file(str(target)), A, B)
    assert not target.parent.exists()
    assert session.a.saved_as == session.b.saved_as == []


@pytest.mark.asyncio
@pytest.mark.parametrize("save", [False, True])
async def test_close_is_refused_and_closes_nothing(session, save) -> None:
    session.app.user_activates(session.b)
    _refused(await session.adapter.close_model(save), A, B)
    assert [d.path for d in session.app.documents] == [B, A]
    assert session.a.saves == session.b.saves == 0
    assert session.app.calls == []


@pytest.mark.asyncio
async def test_exports_are_refused_before_they_touch_a_file(session, tmp_path) -> None:
    session.app.user_activates(session.b)
    old = tmp_path / "part.step"
    old.write_bytes(b"earlier")
    _refused(await session.adapter.export_file(str(old), "step"), A, B)
    assert old.read_bytes() == b"earlier"
    picture = tmp_path / "pictures" / "part.png"
    _refused(await session.adapter.export_image({"file_path": str(picture)}), A, B)
    assert not picture.parent.exists()
    assert session.app.calls == []  # it used to activate A's window by itself


@pytest.fixture(params=["another name", "same title", "never saved"])
def race(request, session) -> Any:
    """Somebody activates another document right after the first check passed."""
    other = {
        "another name": session.b,
        "same title": _Document(r"C:\elsewhere\a.SLDPRT"),
        "never saved": _Document(title="a.SLDPRT"),
    }[request.param]
    session.other = other
    session.app.switch = (1, other)
    return session


@pytest.mark.asyncio
@pytest.mark.parametrize("format_type", ["step", "stl", "pdf"])
async def test_an_export_checks_the_document_it_writes(
    race, tmp_path, format_type
) -> None:
    """It read ActiveDoc a second time, and wrote whatever that gave."""
    old = tmp_path / f"part.{format_type}"
    old.write_bytes(b"earlier")
    _refused(await race.adapter.export_file(str(old), format_type), A)
    assert old.read_bytes() == b"earlier"
    assert race.a.saved_as == race.other.saved_as == []
    assert race.a.changes == race.other.changes == []


@pytest.fixture
def camera(session, monkeypatch) -> list[str]:
    """Pictures the active window, whichever document is asked for."""
    done: list[str] = []

    def save(_doc: Any, path: str, _width: int, _height: int) -> bool:
        done.append(session.app.active.path)
        with open(path, "wb") as out:
            out.write(b"picture")
        return True

    monkeypatch.setattr(session.adapter, "_save_screenshot_sized", save)
    monkeypatch.setattr(session.adapter, "_zoom_to_fit", lambda _d: done.append("zoom"))
    return done


@pytest.mark.asyncio
async def test_a_picture_checks_the_document_it_shows(camera, race, tmp_path) -> None:
    old = tmp_path / "part.png"
    old.write_bytes(b"earlier")
    _refused(await race.adapter.export_image({"file_path": str(old)}), A)
    assert old.read_bytes() == b"earlier"
    assert camera == [] and race.app.calls == []


@pytest.mark.asyncio
@pytest.mark.parametrize("reads", [2, 3])
async def test_a_switch_while_picturing_keeps_the_earlier_file(
    camera, session, tmp_path, reads
) -> None:
    """The bitmap is of the window in front, so that is checked around it."""
    session.app.switch = (reads, session.b)
    old = tmp_path / "part.png"
    old.write_bytes(b"earlier")
    _refused(await session.adapter.export_image({"file_path": str(old)}), A, B)
    assert old.read_bytes() == b"earlier"
    assert list(tmp_path.iterdir()) == [old]


@pytest.mark.asyncio
async def test_a_picture_of_the_right_document_is_written(
    camera, session, tmp_path
) -> None:
    picture = tmp_path / "part.png"
    assert (await session.adapter.export_image({"file_path": str(picture)})).is_success
    assert camera == ["zoom", A]


@pytest.mark.asyncio
async def test_a_switch_after_the_check_changes_no_other_document(race) -> None:
    """These too worked on a second read of ActiveDoc."""
    adapter, app = race.adapter, race.app
    for call in (
        adapter.list_features,
        adapter.get_selected_entities,
        adapter.clear_selection,
        lambda: adapter.validate_export("part.step"),
    ):
        app.user_activates(race.a)
        app.switch = (1, race.other)
        _refused(await call(), A)
        assert adapter.currentModel._document is race.a
    assert race.a.changes == race.other.changes == []


@pytest.mark.asyncio
async def test_a_document_setting_goes_to_the_document_checked(race) -> None:
    result = await race.adapter.set_solidworks_options({"shaded_deviation": 0.001})
    assert result.is_success
    assert len(race.a.changes) == 1 and race.other.changes == []


@pytest.mark.asyncio
async def test_model_info_reads_the_active_document_once(race) -> None:
    race.app.switch = (0, race.other)
    info = await race.adapter.get_model_info()
    assert "document_conflict" in info.data
    race.app.user_activates(race.a)
    race.app.switch = (1, race.other)
    info = await race.adapter.get_model_info()
    assert info.data["path"] == A and "document_conflict" not in info.data


@pytest.mark.asyncio
async def test_measurements_are_refused_too(session) -> None:
    session.app.user_activates(session.b)
    for read in (
        session.adapter.get_model_geometry_summary,
        session.adapter.get_mass_properties,
        session.adapter.list_features,
        session.adapter.get_selected_entities,
    ):
        _refused(await read(), A, B)
    assert session.adapter.currentModel._document is session.a


@pytest.mark.asyncio
@pytest.mark.parametrize("choice", ["a", "b"])
async def test_activate_document_settles_it_either_way(session, choice) -> None:
    session.app.user_activates(session.b)
    _refused(await session.adapter.save_file())
    chosen = getattr(session, choice)
    assert (await session.adapter.activate_document(chosen.path)).is_success
    # The fake writes no file, so only which document was asked to save counts.
    await session.adapter.save_file()
    other = session.b if chosen is session.a else session.a
    assert (chosen.saves, other.saves) == (1, 0)


@pytest.mark.asyncio
async def test_open_model_settles_it(session) -> None:
    session.app.user_activates(session.b)
    assert (await session.adapter.open_model(A)).is_success
    assert identity.document_conflict(session.adapter) is None


@pytest.mark.asyncio
async def test_switching_back_in_the_window_needs_nothing_more(session) -> None:
    session.app.user_activates(session.b)
    _refused(await session.adapter.save_file())
    session.app.user_activates(session.a)
    await session.adapter.save_file()
    assert (session.a.saves, session.b.saves) == (1, 0)


@pytest.mark.asyncio
async def test_a_document_closed_in_the_window_is_named(session) -> None:
    assert (await session.adapter.activate_document(A)).is_success
    session.app.user_closes(session.a)
    error = _refused(await session.adapter.save_file(), A, B)
    assert "no longer open" in error
    assert session.b.saves == 0


@pytest.mark.asyncio
async def test_a_document_closed_and_opened_again_is_explained(session) -> None:
    adapter, app = session.adapter, session.app
    assert (await adapter.activate_document(A)).is_success
    app.user_closes(session.a)
    again = _Document(A)
    app.documents.append(again)
    app.user_activates(again)
    error = _refused(await adapter.save_file(), A)
    assert "closed and opened again" in error and "open_model" not in error
    assert (await adapter.activate_document(A)).is_success
    assert identity.document_conflict(adapter) is None


@pytest.mark.asyncio
async def test_an_exited_solidworks_is_not_called_a_conflict(
    session, monkeypatch
) -> None:
    """Its own recovery (runbook #3) still answers."""
    session.app.unreadable = True
    monkeypatch.setattr(session.adapter, "_solidworks_gone", lambda: True)
    monkeypatch.setattr(
        session.adapter, "_recover_from_disconnect", lambda: "Reconnected."
    )
    result = await session.adapter.save_file()
    assert result.is_error and result.error.endswith("Reconnected.")
    assert not identity.is_conflict(result)
    result.metadata = {"session_busy": True}
    assert identity.is_conflict(result)


@pytest.mark.asyncio
async def test_no_active_document_is_not_the_tracked_one(session) -> None:
    session.app.active = None
    error = _refused(await session.adapter.save_file(), A)
    assert "no active document" in error.lower()


@pytest.mark.asyncio
async def test_an_unreadable_active_document_is_refused(session) -> None:
    session.app.unreadable = True
    error = _refused(await session.adapter.save_file(), A)
    assert "could not be read" in error
    assert session.a.saves == 0


@pytest.mark.asyncio
async def test_unsaved_documents_are_named_by_title(session) -> None:
    one, two = _Document(title="Part1"), _Document(title="Part2")
    session.app.documents += [one, two]
    session.adapter.currentModel = one.handle()
    session.app.user_activates(two)
    _refused(await session.adapter.save_file(), "Part1 (never saved)", "Part2")


@pytest.mark.asyncio
async def test_with_nothing_tracked_a_save_never_guesses(session) -> None:
    assert (await session.adapter.close_model()).is_success
    assert session.app.active is session.b
    result = await session.adapter.save_file()
    assert result.error == "No active model"
    assert session.b.saves == 0


def test_operations_inside_an_operation_are_not_checked_again(session) -> None:
    """A sub-assembly edit activates the child and goes back by itself."""
    adapter, app = session.adapter, session.app

    def outer() -> str:
        app.user_activates(session.b)
        inner = adapter._handle_com_operation("inner", lambda: "inner ran")
        app.user_activates(session.a)
        return str(inner.data)

    assert adapter._handle_com_operation("outer", outer).data == "inner ran"
    app.user_activates(session.b)
    _refused(adapter._handle_com_operation("outer", outer))


def test_plain_test_doubles_without_an_active_document_still_work(session) -> None:
    session.adapter.swApp = SimpleNamespace()
    session.adapter.currentModel = SimpleNamespace()
    assert session.adapter._handle_com_operation("read", lambda: 1).data == 1


# ---- reading and following the active document -----------------------------------


@pytest.mark.asyncio
async def test_get_model_info_describes_the_active_one_but_keeps_the_target(
    session,
) -> None:
    session.app.user_activates(session.b)
    info = await session.adapter.get_model_info()
    assert info.is_success, info.error
    assert info.data["path"] == B
    assert info.data["document_conflict"]["tracked"] == A
    assert info.data["document_conflict"]["active"] == B
    assert "activate_document" in info.data["document_conflict"]["message"]
    # The next save used to go to B without a word.
    _refused(await session.adapter.save_file(), A, B)


@pytest.mark.asyncio
async def test_get_model_info_adopts_the_active_one_when_there_is_no_target(
    session,
) -> None:
    session.adapter.currentModel = None
    session.app.user_activates(session.b)
    info = await session.adapter.get_model_info()
    assert info.data["path"] == B
    assert "document_conflict" not in info.data
    assert session.adapter.currentModel._document is session.b


@pytest.mark.asyncio
async def test_a_failed_activation_does_not_change_the_target(session) -> None:
    session.app.refuse_activation = True
    result = await session.adapter.activate_document(B)
    assert result.is_error
    assert session.adapter.currentModel._document is session.a


# ---- sketch state belongs to a document --------------------------------------------


def _sketching(session: Any, document: _Document) -> None:
    document.sketch = SimpleNamespace(Name="Sketch1")
    adapter = session.adapter
    adapter.currentSketch = document.sketch
    adapter.currentSketchManager = document.sketch_manager
    adapter._last_sketch_name = "Sketch1"
    adapter._sketch_entities["Line_1"] = object()


@pytest.mark.asyncio
async def test_sketch_state_does_not_follow_to_another_document(session) -> None:
    _sketching(session, session.a)
    adapter = session.adapter
    assert (await adapter.activate_document(B)).is_success
    assert adapter.currentSketch is None
    assert adapter.currentSketchManager is None
    assert adapter._last_sketch_name is None
    assert adapter._sketch_entities == {}


@pytest.mark.asyncio
async def test_sketch_state_survives_activating_the_same_document(session) -> None:
    _sketching(session, session.a)
    adapter = session.adapter
    assert (await adapter.activate_document(A)).is_success
    assert adapter.currentSketchManager is session.a.sketch_manager
    assert "Line_1" in adapter._sketch_entities


@pytest.mark.asyncio
async def test_an_open_sketch_is_picked_up_on_the_way_back(session) -> None:
    _sketching(session, session.a)
    adapter = session.adapter
    await adapter.activate_document(B)
    await adapter.activate_document(A)
    assert adapter.currentSketch is session.a.sketch
    assert adapter.currentSketchManager.ActiveSketch is session.a.sketch
    assert adapter._last_sketch_name == "Sketch1"


@pytest.mark.asyncio
async def test_closing_the_document_ends_its_sketch(session) -> None:
    _sketching(session, session.a)
    assert (await session.adapter.close_model()).is_success
    assert session.adapter.currentSketchManager is None


# ---- conversions work on a file of their own -----------------------------------------


@pytest.mark.asyncio
async def test_a_conversion_leaves_the_session_as_it_was(session, tmp_path) -> None:
    _sketching(session, session.a)
    session.app.user_activates(session.b)
    source = tmp_path / "other.SLDPRT"
    source.write_bytes(b"part")
    adapter = session.adapter
    result = await adapter.convert_file_format(str(source), "iges")
    assert result.is_success, result.error
    # Neither the person's window nor the adapter's target moved.
    assert session.app.active is session.b
    assert adapter.currentModel._document is session.a
    assert "Line_1" in adapter._sketch_entities
    _refused(await adapter.save_file(), A, B)
    assert session.app.documents == [session.b, session.a]


def _on_export(session: Any, monkeypatch: pytest.MonkeyPatch, happens: Any) -> None:
    """Somebody else does ``happens(source document)`` right after the export."""
    real = session.adapter.export_file

    async def export(*args: Any, **kwargs: Any) -> Any:
        result = await real(*args, **kwargs)
        happens(
            next(d for d in session.app.documents if d.path.endswith("other.SLDPRT"))
        )
        return result

    monkeypatch.setattr(session.adapter, "export_file", export)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("flag", "why"),
    [
        (True, "it has unsaved changes"),
        ("no answer", "whether it has unsaved changes could not be read"),
    ],
)
async def test_a_conversion_never_discards_somebody_elses_edit(
    session, tmp_path, monkeypatch, flag, why
) -> None:
    source = tmp_path / "other.SLDPRT"
    source.write_bytes(b"part")
    _on_export(session, monkeypatch, lambda doc: setattr(doc, "changed", flag))

    result = await session.adapter.convert_file_format(str(source), "iges")

    assert result.data["closed"] is False
    assert len(result.data["warnings"]) == 1 and why in result.data["warnings"][0]
    assert [d.path for d in session.app.documents] == [B, A, str(source)]
    assert session.app.active is session.a
    assert not [c for c in session.app.calls if c[0] == "close"]


@pytest.mark.asyncio
async def test_a_source_opened_again_by_somebody_is_theirs(
    session, tmp_path, monkeypatch
) -> None:
    source = tmp_path / "other.SLDPRT"
    source.write_bytes(b"part")

    def reopened(doc: _Document) -> None:
        session.app.user_closes(doc)
        session.app.OpenDoc6(doc.path, 1)

    _on_export(session, monkeypatch, reopened)

    result = await session.adapter.convert_file_format(str(source), "iges")

    assert "closed or saved under another name" in result.data["warnings"][0]
    assert str(source) in [d.path for d in session.app.documents]


@pytest.mark.asyncio
async def test_the_source_is_checked_again_in_the_close_itself(
    session, tmp_path
) -> None:
    """Manual ``close_model`` still discards; the conversion's own close does not."""
    adapter, app = session.adapter, session.app
    other = await adapter._close_unchanged(B, adapter.currentModel)
    app.switch = (1, session.b)  # after the check before the operation
    switched = await adapter._close_unchanged(A, adapter.currentModel)
    app.user_activates(session.a)
    app.switch = None

    assert "another document is active" in other.error
    assert "another document is active" in switched.error
    assert not app.calls
    session.a.changed = True
    assert (await adapter.close_model(False)).is_success
    assert app.documents == [session.b]


@pytest.mark.asyncio
async def test_open_model_says_whether_the_file_was_open(session, tmp_path) -> None:
    adapter, app = session.adapter, session.app
    new = await adapter.open_model(str(tmp_path / "new.SLDPRT"))
    again = await adapter.open_model(str(tmp_path / "new.SLDPRT"))
    app.GetOpenDocumentByName = None  # not callable: no answer
    unknown = await adapter.open_model(str(tmp_path / "new.SLDPRT"))

    assert [r.data.properties["already_open"] for r in (new, again, unknown)] == [
        False, True, None
    ]  # fmt: skip


# ---- application settings -----------------------------------------------------------


@pytest.mark.asyncio
async def test_a_document_setting_needs_the_right_document(session) -> None:
    session.app.user_activates(session.b)
    _refused(await session.adapter.set_solidworks_options({"shaded_deviation": 0.001}))


def test_every_independent_operation_exists() -> None:
    """A renamed operation must not leave a hole or a dead name in the list."""
    from pathlib import Path

    import solidworks_mcp.adapters as adapters

    root = Path(adapters.__file__).parent
    source = "".join(
        p.read_text("utf-8")
        for p in root.rglob("*.py")
        if p.name not in ("document_identity.py", "mock_adapter.py", "base.py")
    )
    missing = [n for n in identity.INDEPENDENT_OPERATIONS if f'"{n}"' not in source]
    assert missing == []
    writes = {"save_file", "close_model", "export_file", "export_image"}
    assert not writes & identity.INDEPENDENT_OPERATIONS
