"""Global variables and equations (add-configurations-equations, phase B).

Measured live on SOLIDWORKS 2025 (``spikes/configurations/probe_configurations.py``;
``com-api-pitfalls.md`` #59):

* ``IEquationMgr.Add2(-1, text, True)`` appends and returns the new index,
  or -1 (adding nothing) for an unknown name, bad syntax or a circular
  equation. ``Add3`` and ``SetEquationAndConfigurationOption`` return -1
  under late binding, so equations apply to every configuration.
* An edit puts the indexed ``Equation`` property through ``Invoke``; a text
  SOLIDWORKS cannot use is dropped silently, so the text is read back.
* ``Value(i)`` is in model units (mm for lengths); ``Delete(i)`` returns -1
  for a bad index; ``EditRebuild3`` makes the dimensions follow.
* An external file (pitfall #122): ``FilePath`` then ``LinkToFile = True``
  brings in the file's new equations, but one the part already has keeps its
  old value until ``UpdateValuesFromExternalEquationFile()``. A linked part
  reads the file again when it opens (the dimensions follow on a rebuild);
  an equation added while linked is not written to the file.

The module has two halves: pure helpers (parsing, the mock evaluator,
messages; no COM, unit-tested directly) and the COM side (the mixin).
"""

from __future__ import annotations

import re
from collections.abc import Callable
from pathlib import Path
from typing import Any

_EXAMPLE = '"Width" = 40 or "D1@Sketch1" = "Width" / 2'
_LHS = re.compile(r'^\s*"([^"]+)"\s*=(.*)$', re.DOTALL)
_NAME = re.compile(r'"([^"]+)"')
_TOKEN = re.compile(r'\s*(?:(\d+\.?\d*|\.\d+)|"([^"]+)"|([-+*/()]))')

# ---- pure helpers ------------------------------------------------------------------


def split_equation(text: str) -> tuple[str, str] | None:
    """``(name, expression)`` for ``"Name" = expression``, or None."""
    match = _LHS.match(text)
    if match is None or not match.group(2).strip():
        return None
    return match.group(1).strip(), match.group(2).strip()


def equation_text(value: Any) -> str:
    """An equation's text, stripped.

    Raises:
        ValueError: Unless it reads ``"Name" = expression``.
    """
    if isinstance(value, str) and split_equation(value) is not None:
        return value.strip()
    raise ValueError(
        f'equation must read "Name" = expression, e.g. {_EXAMPLE} '
        "(names in double quotes, lengths in mm)."
    )


def equation_file_request(file_path: Any, link: bool) -> str | None:
    """The equation file's absolute path (None when unlinking).

    Raises:
        ValueError: Unless linking names an existing ``.txt`` file.
    """
    if not link:
        return None
    if not isinstance(file_path, str) or not file_path.strip():
        raise ValueError(
            "file_path is required to link: a .txt file of equations, one per "
            'line ("Name"= expression).'
        )
    path = Path(file_path.strip())
    if path.suffix.lower() != ".txt":
        raise ValueError(f"The equation file must be a .txt file, not {path.name!r}.")
    if not path.is_file():
        raise ValueError(f"No equation file at {path}.")
    return str(path.resolve())


def file_names(text: str) -> list[str]:
    """The names an equation file sets, in order (lines that are no equation skipped)."""
    names = []
    for line in text.lstrip("\ufeff").splitlines():
        name = lhs_name(line)
        if name is not None and name not in names:
            names.append(name)
    return names


def read_file_names(path: str) -> list[str]:
    """The names the equation file at ``path`` sets.

    Raises:
        ValueError: When it sets none.
    """
    names = file_names(Path(path).read_text(encoding="utf-8-sig", errors="replace"))
    if not names:
        raise ValueError(
            f"{path} has no equations: write one per line, e.g. "
            f"{_EXAMPLE.split(' or ')[0]}."
        )
    return names


def lhs_name(text: str) -> str | None:
    """The name an equation sets (its quoted left-hand side), or None."""
    parts = split_equation(text)
    return None if parts is None else parts[0]


def references(text: str) -> list[str]:
    """The quoted names an equation's right-hand side uses."""
    parts = split_equation(text)
    return [] if parts is None else _NAME.findall(parts[1])


def row(index: int, text: str, value: Any, global_variable: Any) -> dict[str, Any]:
    """One ``list_equations`` entry."""
    return {
        "index": index,
        "equation": text,
        "name": lhs_name(text),
        "value": None if value is None else round(float(value), 9),
        "global_variable": bool(global_variable),
    }


def find_by_name(name: str | None, rows: list[dict[str, Any]]) -> dict[str, Any] | None:
    """The entry setting ``name``: exact, then ignoring case."""
    if name is None:
        return None
    exact = next((r for r in rows if r["name"] == name), None)
    if exact is not None:
        return exact
    folded = name.casefold()
    return next((r for r in rows if (r["name"] or "").casefold() == folded), None)


def check_target(index: Any, name: Any) -> tuple[int | None, str | None]:
    """``(index, name)`` with exactly one given.

    Raises:
        ValueError: For neither, both, a negative index or a blank name.
    """
    if name is not None and (not isinstance(name, str) or not name.strip()):
        raise ValueError("name must be an equation's name, e.g. 'Width'.")
    if isinstance(index, bool) or (index is not None and not isinstance(index, int)):
        raise ValueError("index must be a whole number (list_equations).")
    if (index is None) == (name is None):
        raise ValueError("Give the equation's index or its name (not both).")
    if index is not None and index < 0:
        raise ValueError("index must be 0 or more (list_equations).")
    return index, None if name is None else name.strip()


def _listing(rows: list[dict[str, Any]]) -> str:
    return ", ".join(f"{r['index']}: {r['equation']}" for r in rows) or "none"


def resolve(
    rows: list[dict[str, Any]], index: int | None, name: str | None
) -> dict[str, Any]:
    """The entry ``index`` or ``name`` refers to.

    Raises:
        LookupError: Naming the equations the part has.
    """
    if index is not None:
        if index < len(rows):
            return rows[index]
        raise LookupError(
            f"No equation at index {index}; the part has {len(rows)} "
            f"({_listing(rows)}). Use list_equations."
        )
    found = find_by_name(name, rows)
    if found is None:
        raise LookupError(
            f"No equation named {name!r}; the part has: {_listing(rows)}. "
            "Use list_equations."
        )
    return found


def duplicate(
    name: str | None, rows: list[dict[str, Any]], skip: int | None = None
) -> None:
    """Refuse a second equation for the same name.

    Raises:
        ValueError: When another entry already sets ``name``.
    """
    clash = find_by_name(name, rows)
    if clash is not None and clash["index"] != skip:
        raise ValueError(
            f"The part already has an equation for {clash['name']!r} "
            f"({clash['index']}: {clash['equation']}); change it with edit_equation."
        )


def users(target: dict[str, Any], rows: list[dict[str, Any]]) -> None:
    """Refuse deleting a variable other equations use.

    Raises:
        ValueError: Naming the equations that use it.
    """
    folded = (target["name"] or "").casefold()
    using = [
        r
        for r in rows
        if r["index"] != target["index"]
        and folded in (n.casefold() for n in references(r["equation"]))
    ]
    if using:
        raise ValueError(
            f"{target['name']!r} is used by {_listing(using)}; delete or edit "
            "those first."
        )


def refused_message(text: str, reason: str | None = None) -> str:
    """The message for an equation SOLIDWORKS would not add."""
    why = f" ({reason})" if reason else ""
    return (
        f"SOLIDWORKS refused the equation {text!r}{why}: an unknown name, bad "
        f"syntax or a circular reference; nothing was added. Names are in double "
        f"quotes, e.g. {_EXAMPLE}; list_model_dimensions gives dimension names."
    )


def kept_message(kept: str, wanted: str, reason: str | None = None) -> str:
    """The message for an edit SOLIDWORKS dropped."""
    why = f" ({reason})" if reason else ""
    return (
        f"SOLIDWORKS kept {kept!r} and did not apply {wanted!r}{why}: an unknown "
        "name, bad syntax or a circular reference. The equation is unchanged."
    )


def same_text(a: str | None, b: str) -> bool:
    """Whether two equation texts match, ignoring spaces and case."""
    return (
        a is not None and "".join(a.split()).casefold() == "".join(b.split()).casefold()
    )


def evaluate(expression: str, lookup: Callable[[str], float]) -> float:
    """The value of ``expression``: numbers, quoted names, ``+ - * /`` and brackets.

    Used by the mock adapter (SOLIDWORKS evaluates the real ones).

    Raises:
        ValueError: For bad syntax, an unknown name (``lookup`` raises) or
            division by zero.
    """
    tokens: list[tuple[str, Any]] = []
    pos = 0
    text = expression.rstrip()
    while pos < len(text):
        match = _TOKEN.match(text, pos)
        if match is None:
            raise ValueError(f"cannot read {text[pos:].strip()!r}")
        number, name, op = match.groups()
        tokens.append(
            ("num", float(number)) if number else ("name", name) if name else ("op", op)
        )
        pos = match.end()
    tokens.append(("end", None))
    at = 0

    def peek() -> tuple[str, Any]:
        return tokens[at]

    def take() -> tuple[str, Any]:
        nonlocal at
        at += 1
        return tokens[at - 1]

    def atom() -> float:
        kind, value = take()
        if kind == "num":
            return float(value)
        if kind == "name":
            return float(lookup(value))
        if (kind, value) == ("op", "-"):
            return -atom()
        if (kind, value) == ("op", "("):
            inner = sum_()
            if take() != ("op", ")"):
                raise ValueError("a bracket is not closed")
            return inner
        raise ValueError("an operand is missing")

    def product() -> float:
        value = atom()
        while peek() in (("op", "*"), ("op", "/")):
            _, op = take()
            right = atom()
            if op == "/" and right == 0:
                raise ValueError("division by zero")
            value = value * right if op == "*" else value / right
        return value

    def sum_() -> float:
        value = product()
        while peek() in (("op", "+"), ("op", "-")):
            _, op = take()
            right = product()
            value = value + right if op == "+" else value - right
        return value

    result = sum_()
    if peek()[0] != "end":
        raise ValueError("unexpected text after the expression")
    return result


def _no_cycle(texts: list[str]) -> None:
    """Refuse equations that depend on themselves through others.

    Raises:
        ValueError: Naming a name on the loop.
    """
    uses = {
        (lhs_name(t) or "").casefold(): {n.casefold() for n in references(t)}
        for t in texts
    }
    done: set[str] = set()

    def visit(name: str, path: tuple[str, ...]) -> None:
        if name in path:
            raise ValueError(f"circular reference through {name!r}")
        if name not in done:
            for ref in uses.get(name, ()):
                visit(ref, (*path, name))
            done.add(name)

    for name in uses:
        visit(name, ())


def evaluate_all(
    texts: list[str], dimensions: dict[str, float]
) -> tuple[list[dict[str, Any]], dict[str, float]]:
    """Every equation's row, and the dimension values they set (the mock's solver).

    Equations run in order; a name is a global variable set earlier or a
    dimension. A name ``"X@Feature"`` on the left sets that dimension.

    Raises:
        ValueError: For an unknown name, a circular reference or bad syntax.
    """
    _no_cycle(texts)
    known = dict(dimensions)
    variables: dict[str, float] = {}
    rows: list[dict[str, Any]] = []
    driven: dict[str, float] = {}
    for index, text in enumerate(texts):
        name, expression = split_equation(text) or ("", "")

        def lookup(ref: str) -> float:
            for table in (variables, known):
                found = next(
                    (v for k, v in table.items() if k.casefold() == ref.casefold()),
                    None,
                )
                if found is not None:
                    return found
            raise ValueError(f"unknown name {ref!r}")

        value = evaluate(expression, lookup)
        is_dimension = "@" in name
        if is_dimension:
            if name not in known:
                raise ValueError(f"unknown dimension {name!r}")
            known[name] = driven[name] = value
        else:
            variables[name] = value
        rows.append(row(index, text, value, not is_dimension))
    return rows, driven


# ---- COM side ---------------------------------------------------------------------


def _model(adapter: Any) -> Any:
    from .com_utils import flag
    from .io import _sw_type_info

    model = _sw_type_info.flagged(adapter.currentModel, "IModelDoc2")
    flag(adapter, model, "GetEquationMgr", "EditRebuild3")
    return model


def manager(adapter: Any) -> Any:
    """The part's ``IEquationMgr``.

    Raises:
        RuntimeError: When SOLIDWORKS returns none.
    """
    from .com_utils import flag
    from .io import _sw_type_info

    model = _model(adapter)
    raw = adapter._attempt(lambda: model.GetEquationMgr(), default=None)
    if raw is None:
        raise RuntimeError("SOLIDWORKS returned no equation manager for the part.")
    mgr = _sw_type_info.flagged(raw, "IEquationMgr")
    flag(
        adapter,
        mgr,
        "Add2",
        "Delete",
        "GetCount",
        "Equation",
        "Value",
        "GlobalVariable",
    )
    return mgr


def read_rows(adapter: Any, mgr: Any) -> list[dict[str, Any]]:
    """Every equation as SOLIDWORKS reads it now."""
    count = adapter._attempt(lambda: int(mgr.GetCount()), default=0) or 0
    rows = []
    for i in range(count):
        text = adapter._attempt(lambda i=i: mgr.Equation(i), default=None)
        value = adapter._attempt(lambda i=i: mgr.Value(i), default=None)
        is_global = adapter._attempt(lambda i=i: mgr.GlobalVariable(i), default=False)
        rows.append(row(i, str(text or ""), value, is_global))
    return rows


def missing_names(
    entry: dict[str, Any],
    rows: list[dict[str, Any]],
    exists: Callable[[str], bool],
) -> list[str]:
    """The names an equation uses that the part no longer has.

    A dimension (``D1@Boss-Extrude1``) is missing when SOLIDWORKS cannot find
    it, as after its feature was deleted; a plain name when no row defines
    it as a variable. File properties (``SW-Mass@...``) are not checked.
    """
    variables = {str(r["name"]).lower() for r in rows if r["global_variable"]}
    names = references(entry["equation"])
    if entry["name"] and not entry["global_variable"]:
        names = [entry["name"], *names]
    missing: list[str] = []
    for name in names:
        if name in missing or name.lower() in variables:
            continue
        if "@" not in name:
            missing.append(name)
        elif not name.upper().startswith("SW-") and not exists(name):
            missing.append(name)
    return missing


def broken_rows(adapter: Any) -> list[dict[str, Any]]:
    """The equations that name a dimension or variable the part does not have."""
    from .com_utils import flag

    rows = read_rows(adapter, manager(adapter))
    model = _model(adapter)
    flag(adapter, model, "Parameter")

    def exists(name: str) -> bool:
        return adapter._attempt(lambda: model.Parameter(name)) is not None

    broken = []
    for entry in rows:
        missing = missing_names(entry, rows, exists)
        if missing:
            broken.append(
                {
                    "index": entry["index"],
                    "equation": entry["equation"],
                    "missing": missing,
                }
            )
    return broken


def broken_hint(broken: list[dict[str, Any]]) -> str:
    """The rebuild hint naming each broken equation."""
    rows = "; ".join(
        f"row {b['index']} {b['equation']} (no {', '.join(b['missing'])})"
        for b in broken
    )
    return (
        f"These equations name what the part no longer has: {rows}. Point each "
        "at an existing dimension or variable with edit_equation, or remove it "
        "with delete_equation (list_model_dimensions gives the names)."
    )


def rebuild(adapter: Any) -> list[dict[str, Any]]:
    """Rebuild, then read the equations again."""
    model = _model(adapter)
    adapter._attempt(lambda: model.EditRebuild3())
    return read_rows(adapter, manager(adapter))


def linked_file(adapter: Any, mgr: Any) -> str | None:
    """The external file the equations are linked to, or None."""
    if not adapter._attempt(lambda: bool(mgr.LinkToFile), default=False):
        return None
    return str(adapter._attempt(lambda: mgr.FilePath, default="") or "") or None


def put_text(adapter: Any, mgr: Any, index: int, text: str) -> None:
    """Put ``Equation(index)`` (late binding cannot assign an indexed property)."""
    import pythoncom

    ole = mgr._oleobj_
    adapter._attempt(
        lambda: ole.Invoke(
            ole.GetIDsOfNames("Equation"),
            0,
            pythoncom.DISPATCH_PROPERTYPUT,
            0,
            index,
            text,
        )
    )


class SolidWorksEquationsMixin:
    """List, add, edit and delete global variables and equations."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    def _equation_op(self, operation: str, fn: Any) -> Any:
        from .com_utils import run_clean
        from .simulation import _part_problem

        failure = _part_problem(self, operation)
        if failure:
            return failure
        return run_clean(self, operation, fn)

    async def list_equations(self) -> Any:
        """See ``SolidWorksAdapter.list_equations``."""

        def _list() -> dict[str, Any]:
            mgr = manager(self)
            rows = read_rows(self, mgr)
            return {
                "equations": rows,
                "count": len(rows),
                "linked_file": linked_file(self, mgr),
            }

        return self._equation_op("list_equations", _list)

    async def add_equation(self, equation: str) -> Any:
        """See ``SolidWorksAdapter.add_equation``."""
        from .simulation import _invalid

        try:
            text = equation_text(equation)
        except ValueError as exc:
            return _invalid(str(exc))
        name = lhs_name(text)

        def _add() -> dict[str, Any]:
            mgr = manager(self)
            before = read_rows(self, mgr)
            duplicate(name, before)
            index = self._attempt(lambda: mgr.Add2(-1, text, True), default=None)
            count = len(read_rows(self, mgr))
            if index is None or int(index) < 0 or count <= len(before):
                for extra in range(count - 1, len(before) - 1, -1):
                    self._attempt(lambda i=extra: mgr.Delete(i))
                raise RuntimeError(refused_message(text))
            after = rebuild(self)
            added = find_by_name(name, after) or after[-1]
            return {**added, "equations": after}

        return self._equation_op("add_equation", _add)

    async def edit_equation(
        self, equation: str, index: int | None = None, name: str | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.edit_equation``."""
        from .simulation import _invalid

        try:
            text = equation_text(equation)
            at, called = check_target(index, name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _edit() -> dict[str, Any]:
            mgr = manager(self)
            rows = read_rows(self, mgr)
            target = resolve(rows, at, called)
            duplicate(lhs_name(text), rows, skip=target["index"])
            put_text(self, mgr, target["index"], text)
            after = rebuild(self)
            now = after[target["index"]]
            if not same_text(now["equation"], text):
                raise RuntimeError(kept_message(now["equation"], text))
            return {**now, "previous": target["equation"], "equations": after}

        return self._equation_op("edit_equation", _edit)

    async def delete_equation(
        self, index: int | None = None, name: str | None = None
    ) -> Any:
        """See ``SolidWorksAdapter.delete_equation``."""
        from .simulation import _invalid

        try:
            at, called = check_target(index, name)
        except ValueError as exc:
            return _invalid(str(exc))

        def _delete() -> dict[str, Any]:
            mgr = manager(self)
            rows = read_rows(self, mgr)
            target = resolve(rows, at, called)
            users(target, rows)
            self._attempt(lambda: mgr.Delete(target["index"]), default=None)
            if len(read_rows(self, mgr)) >= len(rows):
                raise RuntimeError(
                    f"SOLIDWORKS did not delete equation {target['index']} "
                    f"({target['equation']})."
                )
            after = rebuild(self)
            return {**target, "equations": after}

        return self._equation_op("delete_equation", _delete)

    async def link_equation_file(
        self, file_path: str | None = None, link: bool = True
    ) -> Any:
        """See ``SolidWorksAdapter.link_equation_file``."""
        from .com_utils import flag
        from .simulation import _invalid

        try:
            path = equation_file_request(file_path, link)
            names = [] if path is None else read_file_names(path)
        except ValueError as exc:
            return _invalid(str(exc))

        def _link() -> dict[str, Any]:
            mgr = manager(self)
            if path is None:
                was = linked_file(self, mgr)
                self._attempt(lambda: setattr(mgr, "LinkToFile", False))
                if linked_file(self, mgr) is not None:
                    raise RuntimeError("SOLIDWORKS kept the equations linked.")
                rows = read_rows(self, mgr)
                return {
                    "file": was,
                    "linked": False,
                    "equations": rows,
                    "count": len(rows),
                }
            self._attempt(lambda: setattr(mgr, "FilePath", path))
            self._attempt(lambda: setattr(mgr, "LinkToFile", True))
            if linked_file(self, mgr) is None:
                raise RuntimeError(f"SOLIDWORKS did not link the equations to {path}.")
            # Linking adds the file's new equations; one the part had already
            # keeps its old value until the values are read from the file.
            flag(self, mgr, "UpdateValuesFromExternalEquationFile")
            self._attempt(lambda: mgr.UpdateValuesFromExternalEquationFile())
            rows = rebuild(self)
            return {
                "file": path,
                "linked": True,
                "from_file": names,
                "not_taken": [n for n in names if find_by_name(n, rows) is None],
                "equations": rows,
                "count": len(rows),
            }

        return self._equation_op("link_equation_file", _link)
