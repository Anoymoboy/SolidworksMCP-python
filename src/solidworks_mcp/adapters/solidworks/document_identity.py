"""Which document the session works on, and whether SolidWorks agrees.

The adapter remembers the document it opened, created or activated
(``currentModel``). A person can activate, open or close another one in the
SolidWorks window at any time, and nothing tells the adapter. Half the API then
works on the remembered document and half on ``ISldWorks::ActiveDoc``: an
export wrote one part, the save after it another.

So every operation is checked first (``refuse_conflict``, called by
``_handle_com_operation``): when the two are not the same document it is
refused before it does anything, and the caller chooses with
``activate_document``. Nothing here changes the target by itself.

Measured live (SOLIDWORKS 2025 SP5): SolidWorks hands out the same COM object
for a document every time (``ActiveDoc``, ``GetOpenDocumentByName``, the
handle ``NewDocument`` gave), and never the same one for two documents; every
member of a handle to a closed document fails with RPC_E_DISCONNECTED, also
after the file is opened again.
"""

from __future__ import annotations

import ntpath
from dataclasses import dataclass
from typing import Any

from ...exceptions import SolidWorksOperationError
from .. import sw_type_info as _sw_type_info
from .session_owner import SESSION_BUSY

#: The ``AdapterResult.metadata`` key of a refusal, and its ``error_type``.
CONFLICT = "document_conflict"

#: Operations that do not work on the active document: they name their own
#: document, make a new one, or read the application, the session or files on
#: disk. Every other operation is checked, also a new one nobody listed.
INDEPENDENT_OPERATIONS = frozenset(
    {
        # choose the document
        "open_model",
        "activate_document",
        "create_part",
        "create_assembly",
        "create_drawing",
        "import_model",
        "import_dxf",
        # describe the session (get_model_info reports a conflict itself)
        "get_model_info",
        "list_open_documents",
        "list_unsaved_documents",
        "get_solidworks_health",
        "restart_solidworks",
        # the application (a document setting is checked in set_solidworks_options)
        "get_solidworks_options",
        "set_solidworks_options",
        "list_addins",
        "set_addin",
        # files on disk, given by path or in the library folders
        "pack_and_go_assembly",
        "list_references",
        "replace_reference",
        "replace_references",
        "find_appearances",
        "list_available_materials",
        "delete_material",
        "list_weldment_profiles",
        "standard_drawing_format",
        "standard_drawing_dialog",
    }
)


class DocumentConflictError(SolidWorksOperationError):
    """The session's document is not the one active in SolidWorks.

    Attributes:
        details: ``tracked``, ``active`` (each a path, a title or ``None``)
            and ``message``.
    """

    def __init__(self, message: str, tracked: str | None, active: str | None) -> None:
        """Keep the two names beside the message."""
        super().__init__(message)
        self.details = {"tracked": tracked, "active": active, "message": message}


@dataclass(frozen=True)
class _Name:
    """A document's path and title; ``None`` where one cannot be read."""

    path: str | None
    title: str | None

    @property
    def key(self) -> str | None:
        """What ``activate_document`` takes for this document."""
        return self.path or self.title

    def __str__(self) -> str:
        if self.path:
            return f'"{self.path}"'
        if self.title:
            return f"{self.title} (never saved)" if self.path == "" else self.title
        return "a document whose name could not be read"


def is_com(obj: Any) -> bool:
    """Whether ``obj`` is a pywin32 dispatch rather than a plain test double."""
    return "_oleobj_" in getattr(obj, "__dict__", {})


def _name(adapter: Any, doc: Any) -> _Name:
    def read(member: str) -> str | None:
        value = adapter._attempt(lambda: adapter._get_attr_or_call(doc, member))
        return value if isinstance(value, str) else None

    return _Name(read("GetPathName"), read("GetTitle"))


def same_path(one: str, other: str) -> bool:
    """Whether two paths name one file (case, separators and ``..`` aside).

    SolidWorks gives Windows paths, so Windows rules apply on every host.
    """
    return ntpath.normcase(ntpath.abspath(one)) == ntpath.normcase(
        ntpath.abspath(other)
    )


def same_document(adapter: Any, one: Any, other: Any) -> bool | None:
    """Whether two dispatches are one document; ``None`` when it cannot be told.

    The COM object decides, then the full path. A title does not: a part and
    an assembly can share one (COM pitfall #140).
    """
    if one is other:
        return True
    com = is_com(one) and is_com(other)
    if com and adapter._attempt(lambda: one._oleobj_ == other._oleobj_, default=False):
        return True
    a, b = _name(adapter, one), _name(adapter, other)
    if a.path and b.path:
        return same_path(a.path, b.path)
    if com:
        # Two objects, at most one of them with a file: two documents, if
        # both can still be read at all.
        return None if a.path is None or b.path is None else False
    if a.path is None or b.path is None:
        return None
    return False if a.path or b.path else a.title == b.title


#: What ``read_active`` gives when SolidWorks cannot be asked.
UNREADABLE = object()


def read_active(adapter: Any) -> Any:
    """``ActiveDoc`` now: a document, ``None`` or ``UNREADABLE``."""
    try:
        return adapter.swApp.ActiveDoc if adapter.swApp else None
    except Exception:  # noqa: BLE001 - a dead or busy SolidWorks
        return UNREADABLE


def active_document(adapter: Any, done: str = "Nothing was changed") -> Any:
    """``ActiveDoc``, read once and checked: the dispatch an operation may use.

    The check before an operation is no promise for its later reads: somebody
    can switch in between, and an export then wrote the other document. So
    code that needs ``ActiveDoc`` itself takes it from here, and works on
    that one dispatch.

    Args:
        adapter: The adapter.
        done: What a refusal says about the work so far.

    Returns:
        Any: The active document, which is the session's when it has one. The
        session's own, when a plain test double gives no evidence.

    Raises:
        DocumentConflictError: Another document is active.
    """
    active = read_active(adapter)
    conflict = document_conflict(adapter, active, done)
    if conflict is not None:
        raise conflict
    if active is None or active is UNREADABLE:
        return getattr(adapter, "currentModel", None)
    return active


_NOW = object()


def document_conflict(
    adapter: Any, active: Any = _NOW, done: str = "Nothing was changed"
) -> DocumentConflictError | None:
    """The conflict between ``currentModel`` and ``ActiveDoc``, or ``None``.

    ``active`` is what ``read_active`` gave; it is read here when left out.

    There is none while the session has no document of its own. A plain test
    double that has no ``ActiveDoc``, or no names to compare, gives no
    evidence of one either; for a real SolidWorks that is a conflict, because
    what cannot be identified must not be written to.
    """
    tracked, app = getattr(adapter, "currentModel", None), adapter.swApp
    if tracked is None or app is None:
        return None
    com = is_com(app)
    if active is _NOW:
        active = read_active(adapter)
    unreadable = active is UNREADABLE
    if unreadable:
        active = None
    if active is None and not com:
        return None
    same = None if active is None else same_document(adapter, tracked, active)
    if same or (same is None and active is not None and not com):
        return None

    mine = _name(adapter, tracked)
    closed = mine.path is None and mine.title is None and com and not unreadable
    if mine.key is None:
        mine = getattr(adapter, "_tracked_name", None) or mine
    theirs = _name(adapter, active) if active is not None else _Name(None, None)

    work = f"this session works on {mine}"
    if unreadable:
        state = f"{work}, but the active document could not be read from SolidWorks"
    elif active is None:
        state = f"{work}, but SolidWorks has no active document"
    else:
        state = f"{work}, but {theirs} is active in SolidWorks"
    reopened = bool(
        closed and mine.path and theirs.path and same_path(mine.path, theirs.path)
    )
    if reopened:
        state = f"{mine} was closed and opened again outside this session"
    elif closed:
        state += ". The session's document is no longer open"

    if unreadable:
        advice = "Close any open dialog in SolidWorks and try again"
    else:
        choices = []
        if not closed and mine.key:
            choices.append(f'activate_document with "{mine.key}" to go on with it')
        elif mine.path and not reopened:
            choices.append(f'open_model with "{mine.path}" to open it again')
        if reopened:
            choices.append(f'activate_document with "{theirs.key}" to go on with it')
        elif theirs.key:
            choices.append(
                f'activate_document with "{theirs.key}" to work on that one instead'
            )
        advice = (
            f"Call {', or '.join(choices)}, then repeat the call"
            if choices
            else "Open or activate a document (open_model, activate_document) first"
        )
    return DocumentConflictError(
        f"Document conflict: {state}. {done}. {advice}.",
        mine.key,
        theirs.key,
    )


def refuse_conflict(adapter: Any) -> None:
    """Raise the conflict, if there is one.

    Raises:
        DocumentConflictError: Naming both documents and how to go on.
    """
    conflict = document_conflict(adapter)
    if conflict is not None:
        raise conflict


def is_conflict(result: Any) -> bool:
    """Whether an ``AdapterResult`` is such a refusal, or another client's turn.

    Neither says anything about SolidWorks' health, and a second way to do the
    same thing must not go round them.
    """
    metadata = getattr(result, "metadata", None) or {}
    return CONFLICT in metadata or SESSION_BUSY in metadata


def remember_name(adapter: Any) -> None:
    """Keep the tracked document's name: once closed, it cannot be asked."""
    tracked = adapter.currentModel
    if tracked is None:
        adapter._tracked_name = None
        return
    name = _name(adapter, tracked)
    if name.key:
        adapter._tracked_name = name


def _forget_sketch(adapter: Any) -> None:
    """Drop the open sketch, its entity ids and the last sketch's name."""
    adapter.currentSketch = None
    adapter.currentSketchManager = None
    adapter._last_sketch_name = None
    reset = getattr(adapter, "_reset_sketch_entity_registry", None)
    if callable(reset):
        reset()


def track_document(adapter: Any, doc: Any) -> None:
    """Make ``doc`` the session's document (``None``: no document).

    The sketch handles, entity ids and last sketch name belong to one
    document. Kept across a change they drew into, or extruded, the sketch
    of the document left behind.
    """
    previous = adapter.currentModel
    adapter.currentModel = doc
    if previous is None or doc is None or not same_document(adapter, previous, doc):
        _forget_sketch(adapter)


def adopt_open_sketch(adapter: Any) -> None:
    """Take up a sketch that is open for editing in the tracked document.

    Going to another document and back would otherwise lose it: the entity
    tools would find no active sketch while SolidWorks still shows it open.
    """
    if adapter.currentSketchManager is not None or not is_com(adapter.currentModel):
        return
    manager = adapter._attempt(
        lambda: _sw_type_info.flagged(
            adapter.currentModel.SketchManager, "ISketchManager"
        )
    )
    sketch = adapter._attempt(lambda: manager.ActiveSketch)
    if sketch is None:
        return
    adapter.currentSketchManager = manager
    adapter.currentSketch = sketch
    adapter._last_sketch_name = adapter._attempt(lambda: str(sketch.Name))
    # Exact coordinates, no inference snapping (as create_sketch; exit_sketch
    # turns it off again).
    adapter._attempt(lambda: setattr(manager, "AddToDB", True))


def unsaved_problem(changed: Any) -> str | None:
    """Why a document may not be closed without asking; ``None`` when it may.

    Only a save flag that was read as ``False`` allows it.
    """
    if changed is False:
        return None
    if changed is True:
        return "it has unsaved changes"
    return "whether it has unsaved changes could not be read"


@dataclass
class _Session:
    """What ``restore_session`` puts back."""

    state: dict[str, Any]
    entities: dict[str, Any]
    centers: dict[str, Any]


_SESSION_STATE = (
    "currentModel",
    "currentSketch",
    "currentSketchManager",
    "_last_sketch_name",
    "_sketch_entity_counter",
    "_tracked_name",
)


def remember_session(adapter: Any) -> _Session:
    """The session's document and sketch, before work on another file."""
    return _Session(
        {name: getattr(adapter, name, None) for name in _SESSION_STATE},
        dict(getattr(adapter, "_sketch_entities", {})),
        dict(getattr(adapter, "_sketch_entity_centers", {})),
    )


def restore_session(adapter: Any, session: _Session) -> None:
    """Go back to it, conflict and all: a conversion must not choose a document."""
    for name, value in session.state.items():
        setattr(adapter, name, value)
    adapter._sketch_entities = session.entities
    adapter._sketch_entity_centers = session.centers
