"""Small COM helpers shared by the selection / face / rebuild modules.

One copy of each, so error-handling and flagging behaviour cannot drift
between modules.
"""

from __future__ import annotations

from typing import Any

from .. import sw_type_info as _sw_type_info


def attempt(adapter: Any, fn: Any, default: Any = None) -> Any:
    """Run ``fn`` through the adapter's ``_attempt`` (exceptions -> default)."""
    return adapter._attempt(fn, default=default)


def flag(adapter: Any, obj: Any, *names: str) -> None:
    """Flag just ``names`` as methods on ``obj`` (no-op for ``None``/fakes).

    Flagging a whole interface costs ~27 ms per fresh dispatch (see
    ``_WALK_MEMBERS`` in pywin32_adapter); SolidWorks hands back a fresh
    dispatch on most calls, so flag only what is about to be read.
    """
    attempt(adapter, lambda: _sw_type_info.flag_members(obj, *names), 0)


def open_name(adapter: Any, doc: Any) -> str | None:
    """The name ``ActivateDoc3`` and ``CloseDoc`` should get for ``doc``.

    The full path, or the title of a document that was never saved. A title is
    not enough: with file extensions hidden, ``bracket.SLDPRT`` and
    ``bracket.SLDASM`` are both titled ``bracket``, and SolidWorks then
    activates or closes whichever it finds first (COM pitfall #140).
    """
    for member in ("GetPathName", "GetTitle"):
        name = attempt(adapter, lambda m=member: adapter._get_attr_or_call(doc, m))
        if isinstance(name, str) and name.strip():
            return name
    return None


def as_list(value: Any) -> list[Any]:
    """Normalise a COM array/scalar/None return into a list."""
    if value is None:
        return []
    if isinstance(value, (list, tuple)):
        return list(value)
    return [value]


def selection_count(adapter: Any, model: Any) -> int | None:
    """Number of entities currently selected in ``model``, or None."""
    sel_mgr = attempt(adapter, lambda: model.SelectionManager)
    if sel_mgr is None:
        return None
    flag(adapter, sel_mgr, "GetSelectedObjectCount2")
    count = attempt(adapter, lambda: sel_mgr.GetSelectedObjectCount2(-1))
    return int(count) if isinstance(count, (int, float)) else None


def strip_op_prefix(error: str | None, operation_name: str) -> str | None:
    """Drop ``_handle_com_operation``'s generic ``"Error in <op>: "`` prefix.

    Expected failures (not found, nothing to select, rebuild errors) then read
    as plain sentences for the LLM caller.
    """
    if not error:
        return error
    return error.removeprefix(f"Error in {operation_name}: ")


def run_clean(adapter: Any, operation_name: str, operation: Any) -> Any:
    """Run ``operation`` via ``adapter._handle_com_operation`` with a clean error.

    Strips the generic ``"Error in <op>: "`` prefix so expected failures
    (not found, nothing to select, a study that is not ready) read as plain
    sentences for the LLM. Shared by the selection and simulation mixins.

    Returns:
        AdapterResult: The operation's result.
    """
    result = adapter._handle_com_operation(operation_name, operation)
    if not result.is_success:
        result.error = strip_op_prefix(result.error, operation_name)
    return result
