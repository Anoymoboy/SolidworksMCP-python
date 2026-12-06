"""Notes on a part's or assembly's 3D model (add-model-notes).

Measured live on SOLIDWORKS 2025 (``spikes/annotations/probe_model_notes.py``;
``com-api-pitfalls.md`` #79): ``IModelDoc2.InsertNote(text)`` in a part
makes a note in the "Unassigned Items" annotation view. With a face
selected first (``Select4`` with a null ``VT_DISPATCH`` callout) the note
gets a leader to the face (``GetAttachedEntityTypes`` (2,)); with nothing
selected it is free. ``IAnnotation.SetPosition(x, y, z)`` places it in model
metres (an attached note stays in its face's plane).
``IModelDocExtension.GetAnnotations()`` lists them; ``IAnnotation.Select2``
then ``DeleteSelection2(0)`` deletes one (``Select3`` with a null callout
did not select).
"""

from __future__ import annotations

import math
from typing import Any

from .drawing_sheet import ANNOTATION_TYPES

#: ``swAnnotationType_e`` of a note.
NOTE = 6
#: ``swSelectType_e`` entity types an annotation can be attached to.
ENTITY_TYPES = {1: "vertex", 2: "face", 3: "edge"}

# ---- pure helpers ------------------------------------------------------------------


def _point(value: Any, label: str) -> list[float]:
    if (
        not isinstance(value, (list, tuple))
        or len(value) != 3
        or not all(
            isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)
            for v in value
        )
    ):
        raise ValueError(f"{label} must be a model point [x, y, z] in mm.")
    return [float(v) for v in value]


def note_request(
    text: Any, position_mm: Any, face_point_mm: Any = None
) -> dict[str, Any]:
    """The checked note.

    Raises:
        ValueError: For empty text or a bad point.
    """
    if not isinstance(text, str) or not text.strip():
        raise ValueError("text must be the note's words.")
    return {
        "text": text.strip(),
        "position_mm": _point(position_mm, "position_mm"),
        "face_point_mm": None
        if face_point_mm is None
        else _point(face_point_mm, "face_point_mm"),
    }


def annotation_name(value: Any) -> str:
    """An annotation's name, stripped.

    Raises:
        ValueError: When empty.
    """
    if not isinstance(value, str) or not value.strip():
        raise ValueError("name must be an annotation's name, e.g. 'DetailItem1'.")
    return value.strip()


def describe(
    name: Any, kind: Any, text: Any, position_m: Any, attached: Any, leaders: Any
) -> dict[str, Any]:
    """An annotation as the tools report it."""
    attached_to = [ENTITY_TYPES.get(int(t), f"type {t}") for t in list(attached or [])]
    return {
        "name": None if name is None else str(name),
        "type": ANNOTATION_TYPES.get(kind, f"type {kind}"),
        "text": None if text is None else str(text),
        "position_mm": None
        if not position_m
        else [round(float(v) * 1000.0, 4) for v in list(position_m)[:3]],
        "attached_to": attached_to,
        "leaders": int(leaders or 0),
    }


def unknown(name: str, names: list[str]) -> str:
    """The message for an annotation that is not there."""
    return f"No annotation named {name!r}; the model has: {', '.join(names) or 'none'}."


# ---- COM side ---------------------------------------------------------------------


def _null() -> Any:
    import pythoncom
    import win32com.client as win32

    return win32.VARIANT(pythoncom.VT_DISPATCH, None)


def annotations(adapter: Any) -> list[tuple[dict[str, Any], Any]]:
    """Every annotation of the model, described, with its ``IAnnotation``."""
    from .com_utils import flag
    from .io import _sw_type_info

    ext = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2").Extension
    flag(adapter, ext, "GetAnnotations")
    found = []
    for raw in adapter._attempt(lambda: list(ext.GetAnnotations() or []), default=[]):
        ann = _sw_type_info.flagged(raw, "IAnnotation")
        flag(
            adapter,
            ann,
            "GetType",
            "GetName",
            "GetPosition",
            "GetAttachedEntityTypes",
            "GetLeaderCount",
            "GetSpecificAnnotation",
            "Select2",
        )
        kind = adapter._attempt(lambda a=ann: a.GetType())
        text = None
        if kind == NOTE:
            note = _sw_type_info.flagged(
                adapter._attempt(lambda a=ann: a.GetSpecificAnnotation()), "INote"
            )
            flag(adapter, note, "GetText")
            text = adapter._attempt(lambda n=note: n.GetText())
        found.append(
            (
                describe(
                    adapter._attempt(lambda a=ann: a.GetName()),
                    kind,
                    text,
                    adapter._attempt(lambda a=ann: a.GetPosition()),
                    adapter._attempt(lambda a=ann: a.GetAttachedEntityTypes()),
                    adapter._attempt(lambda a=ann: a.GetLeaderCount(), default=0),
                ),
                ann,
            )
        )
    return found


def listing(adapter: Any) -> dict[str, Any]:
    """The model's annotations as the tools report them."""
    rows = [row for row, _ in annotations(adapter)]
    return {"annotations": rows, "count": len(rows)}


class SolidWorksModelNotesMixin:
    """Notes on the active part's or assembly's 3D model."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _model_op(self, operation: str, fn: Any) -> Any:
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import run_clean
        from .io import _doc_type
        from .simulation import _invalid

        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) not in (1, 2):
            return _invalid(
                f"{operation} needs an active part or assembly; on a drawing use "
                "add_note."
            )
        return run_clean(self, operation, fn)

    async def add_model_note(
        self,
        text: str,
        position_mm: list[float],
        face_point_mm: list[float] | None = None,
    ) -> Any:
        """See ``SolidWorksAdapter.add_model_note``."""
        from .simulation import _invalid

        try:
            request = note_request(text, position_mm, face_point_mm)
        except ValueError as exc:
            return _invalid(str(exc))

        def _add() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info
            from .part_features import resolve_faces

            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "InsertNote", "ClearSelection2")
            self._attempt(lambda: model.ClearSelection2(True))
            before = {row["name"] for row, _ in annotations(self)}
            if request["face_point_mm"] is not None:
                face = resolve_faces(self, [request["face_point_mm"]])[0]
                entity = _sw_type_info.flagged(face, "IEntity")
                flag(self, entity, "Select4")
                if not self._attempt(
                    lambda: entity.Select4(False, _null()), default=False
                ):
                    raise RuntimeError(
                        "SOLIDWORKS did not select the face for the note."
                    )
            note = self._attempt(
                lambda: model.InsertNote(request["text"]), default=None
            )
            self._attempt(lambda: model.ClearSelection2(True))
            if note is None:
                raise RuntimeError("SOLIDWORKS did not add the note.")
            note = _sw_type_info.flagged(note, "INote")
            flag(self, note, "GetAnnotation")
            ann = _sw_type_info.flagged(note.GetAnnotation(), "IAnnotation")
            flag(self, ann, "SetPosition")
            x, y, z = (v / 1000.0 for v in request["position_mm"])
            self._attempt(lambda: ann.SetPosition(x, y, z))
            made = [row for row, _ in annotations(self) if row["name"] not in before]
            if not made or made[0]["text"] != request["text"]:
                raise RuntimeError(
                    "SOLIDWORKS added the note but it does not read back."
                )
            if (
                request["face_point_mm"] is not None
                and "face" not in made[0]["attached_to"]
            ):
                raise RuntimeError(
                    "SOLIDWORKS added the note but did not attach it to the face."
                )
            return {**made[0], "model": listing(self)}

        return self._model_op("add_model_note", _add)

    async def list_model_annotations(self) -> Any:
        """See ``SolidWorksAdapter.list_model_annotations``."""
        return self._model_op("list_model_annotations", lambda: listing(self))

    async def delete_model_annotation(self, name: str) -> Any:
        """See ``SolidWorksAdapter.delete_model_annotation``."""
        from .simulation import _invalid

        try:
            wanted = annotation_name(name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _delete() -> dict[str, Any]:
            from .com_utils import flag
            from .io import _sw_type_info

            found = annotations(self)
            match = [
                (row, ann)
                for row, ann in found
                if str(row["name"]).casefold() == wanted.casefold()
            ]
            if not match:
                raise LookupError(unknown(wanted, [str(r["name"]) for r, _ in found]))
            row, ann = match[0]
            model = _sw_type_info.flagged(self.currentModel, "IModelDoc2")
            flag(self, model, "ClearSelection2")
            ext = model.Extension
            flag(self, ext, "DeleteSelection2")
            self._attempt(lambda: model.ClearSelection2(True))
            selected = self._attempt(lambda: ann.Select2(False, 0), default=False)
            done = selected and self._attempt(
                lambda: ext.DeleteSelection2(0), default=False
            )
            after = listing(self)
            if not done or any(
                str(r["name"]).casefold() == wanted.casefold()
                for r in after["annotations"]
            ):
                raise RuntimeError(
                    f"SOLIDWORKS did not delete annotation {row['name']!r}."
                )
            return {"deleted": row, **after}

        return self._model_op("delete_model_annotation", _delete)
