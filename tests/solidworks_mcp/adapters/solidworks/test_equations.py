"""Global variables and equations (``equations``), pure and over fake COM.

The fakes follow the 2026-12-04 probe (com-api-pitfalls #59): ``Add2(-1, text,
True)`` returns the new index or -1 (adding nothing) for a text it cannot
evaluate; a put of ``Equation(i)`` is dropped silently when bad; ``Delete(i)``
returns -1 for a bad index; ``Value(i)`` is in model units.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import equations as eq
from solidworks_mcp.adapters.solidworks import io

WIDTH = '"Width" = 60'
DRIVER = '"D1@Sketch1" = "Width"'

# ---- pure helpers ------------------------------------------------------------------


def test_split_and_check_text() -> None:
    assert eq.split_equation(' "Width" = 60 ') == ("Width", "60")
    assert eq.split_equation('"A" = "B" = 1') == ("A", '"B" = 1')
    for bad in ("Width = 60", '"Width" =  ', '"" = 1', "60"):
        assert eq.split_equation(bad) is None
    assert eq.equation_text(f"  {WIDTH} ") == WIDTH
    for bad in (None, 5, "Width = 60"):
        with pytest.raises(ValueError, match='equation must read "Name" = expression'):
            eq.equation_text(bad)


def test_names_rows_and_lookup() -> None:
    assert eq.lhs_name(DRIVER) == "D1@Sketch1"
    assert eq.lhs_name("nonsense") is None
    assert eq.references('"A" = "Width" * 2 + "D1@Sketch1"') == ["Width", "D1@Sketch1"]
    assert eq.references("nonsense") == []
    assert eq.row(0, WIDTH, 60.0000000001, 1) == {
        "index": 0,
        "equation": WIDTH,
        "name": "Width",
        "value": 60.0,
        "global_variable": True,
    }
    rows = [eq.row(0, WIDTH, 60, True), eq.row(1, DRIVER, 60, False)]
    assert eq.row(2, "x", None, 0)["value"] is None
    assert eq.find_by_name(None, rows) is None
    assert eq.find_by_name("Width", rows)["index"] == 0
    assert eq.find_by_name("d1@sketch1", rows)["index"] == 1
    assert eq.find_by_name("Nope", rows) is None


def test_check_target() -> None:
    assert eq.check_target(0, None) == (0, None)
    assert eq.check_target(None, " Width ") == (None, "Width")
    for index, name, message in (
        (None, None, "index or its name"),
        (0, "Width", "index or its name"),
        (-1, None, "0 or more"),
        (True, None, "whole number"),
        (1.5, None, "whole number"),
        (None, " ", "an equation's name"),
        (None, 3, "an equation's name"),
    ):
        with pytest.raises(ValueError, match=message):
            eq.check_target(index, name)


def test_resolve_duplicate_and_users() -> None:
    rows = [eq.row(0, WIDTH, 60, True), eq.row(1, DRIVER, 60, False)]
    assert eq.resolve(rows, 1, None)["name"] == "D1@Sketch1"
    assert eq.resolve(rows, None, "width")["index"] == 0
    with pytest.raises(
        LookupError, match=r"No equation at index 2; the part has 2 \(0: "
    ):
        eq.resolve(rows, 2, None)
    with pytest.raises(LookupError, match="No equation named 'Nope'"):
        eq.resolve(rows, None, "Nope")
    with pytest.raises(LookupError, match="the part has: none"):
        eq.resolve([], None, "Nope")
    with pytest.raises(ValueError, match="already has an equation for 'Width'"):
        eq.duplicate("WIDTH", rows)
    eq.duplicate("Width", rows, skip=0)
    eq.duplicate("Depth", rows)
    with pytest.raises(ValueError, match=r"'Width' is used by 1: .*delete or edit"):
        eq.users(rows[0], rows)
    eq.users(rows[1], rows)


def test_messages() -> None:
    assert "refused the equation 'x': an unknown" in eq.refused_message("x")
    assert "'x' (unknown name 'Q'): " in eq.refused_message("x", "unknown name 'Q'")
    assert eq.kept_message("a", "b").startswith(
        "SOLIDWORKS kept 'a' and did not apply 'b':"
    )
    assert "'b' (why):" in eq.kept_message("a", "b", "why")
    assert eq.same_text('"Width"=80', '"width" = 80')
    assert not eq.same_text(None, "x")
    assert not eq.same_text('"Width" = 60', '"Width" = 80')


def test_evaluate() -> None:
    names = {"W": 60.0}.__getitem__
    assert eq.evaluate("1 + 2 * 3", names) == 7.0
    assert eq.evaluate('("W" - .5) / 2', names) == 29.75
    assert eq.evaluate('-"W" + 10.', names) == -50.0
    assert eq.evaluate("8 / 2 - 1", names) == 3.0
    for text, message in (
        ("1 # 2", "cannot read '# 2'"),
        ("(1 + 2", "not closed"),
        ("1 +", "operand is missing"),
        ("1 / 0", "division by zero"),
        ("1 2", "unexpected text"),
    ):
        with pytest.raises(ValueError, match=message):
            eq.evaluate(text, names)


def test_evaluate_all() -> None:
    rows, driven = eq.evaluate_all(
        [WIDTH, '"d1@sketch1" = "width" / 2'], {"d1@sketch1": 40.0}
    )
    assert [r["value"] for r in rows] == [60.0, 30.0]
    assert [r["global_variable"] for r in rows] == [True, False]
    assert driven == {"d1@sketch1": 30.0}
    assert eq.evaluate_all(['"B" = 2', '"A" = "B" + "B"'], {})[0][1]["value"] == 4.0
    for texts, message in (
        (['"A" = "A" + 1'], "circular reference through 'a'"),
        (['"A" = "B"', '"B" = 2 * "A"'], "circular reference"),
        (['"A" = "Q"'], "unknown name 'Q'"),
        (['"D9@Nothing" = 5'], "unknown dimension 'D9@Nothing'"),
    ):
        with pytest.raises(ValueError, match=message):
            eq.evaluate_all(texts, {})


# ---- fake COM ----------------------------------------------------------------------


class _Ole:
    def __init__(self, mgr: _Mgr) -> None:
        self.mgr = mgr

    def GetIDsOfNames(self, name: str) -> int:  # noqa: N802
        assert name == "Equation"
        return 8

    def Invoke(
        self, dispid: int, lcid: int, flags: int, ret: int, i: int, text: str
    ) -> None:  # noqa: N802
        self.mgr.doc.calls.append(("put", dispid, flags, i, text))
        if not self.mgr.drop_edits:
            self.mgr.texts[i] = text


class _Mgr:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc
        self.texts: list[str] = []
        self.mode = "solve"  # or "refuse", "leave" (adds a broken entry, -1)
        self.drop_edits = False
        self.keep_on_delete = False
        self._oleobj_ = _Ole(self)

    def _rows(self) -> list[dict[str, Any]]:
        return eq.evaluate_all(self.texts, {"D1@Sketch1": 40.0})[0]

    def GetCount(self) -> int:  # noqa: N802
        return len(self.texts)

    def Equation(self, i: int) -> str:  # noqa: N802
        return self.texts[i]

    def Value(self, i: int) -> float:  # noqa: N802
        return self._rows()[i]["value"]

    def GlobalVariable(self, i: int) -> bool:  # noqa: N802
        return "@" not in (eq.lhs_name(self.texts[i]) or "")

    def Add2(self, index: int, text: str, solve: bool) -> int:  # noqa: N802
        self.doc.calls.append(("add", index, text, solve))
        if self.mode == "refuse":
            return -1
        if self.mode == "leave":
            self.texts.append(text)
            return -1
        try:
            eq.evaluate_all([*self.texts, text], {"D1@Sketch1": 40.0})
        except ValueError:
            return -1
        self.texts.append(text)
        return len(self.texts) - 1

    def Delete(self, i: int) -> int:  # noqa: N802
        self.doc.calls.append(("delete", i))
        if self.keep_on_delete:
            return -1
        del self.texts[i]
        return 0


class _Doc:
    def __init__(self) -> None:
        self.calls: list[Any] = []
        self.mgr = _Mgr(self)
        self.no_manager = False

    def GetEquationMgr(self) -> Any:  # noqa: N802
        return None if self.no_manager else self.mgr

    def EditRebuild3(self) -> bool:  # noqa: N802
        self.calls.append("rebuild")
        return True


class _Mixin(eq.SolidWorksEquationsMixin):
    def __init__(self) -> None:
        self.currentModel = _Doc()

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
def part(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setitem(
        sys.modules, "pythoncom", types.SimpleNamespace(DISPATCH_PROPERTYPUT=4)
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    return _Mixin()


@pytest.mark.asyncio
async def test_add_list_edit_delete(part: _Mixin) -> None:
    doc = part.currentModel

    width = await part.add_equation(WIDTH)
    driver = await part.add_equation(DRIVER)
    edited = await part.edit_equation('"Width" = 80', name="width")
    listed = await part.list_equations()
    deleted = await part.delete_equation(name="D1@Sketch1")

    assert width.data["index"] == 0 and width.data["value"] == 60.0
    assert driver.data["name"] == "D1@Sketch1" and driver.data["value"] == 60.0
    assert driver.data["global_variable"] is False
    assert ("add", -1, DRIVER, True) in doc.calls
    assert edited.data["previous"] == WIDTH and edited.data["value"] == 80.0
    assert ("put", 8, 4, 0, '"Width" = 80') in doc.calls
    assert listed.data["count"] == 2
    assert [r["value"] for r in listed.data["equations"]] == [80.0, 80.0]
    assert deleted.data["equation"] == DRIVER
    assert [r["name"] for r in deleted.data["equations"]] == ["Width"]
    assert doc.calls.count("rebuild") == 4


@pytest.mark.asyncio
async def test_add_refusals(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_equation(WIDTH)

    bad_text = await part.add_equation("Width = 60")
    again = await part.add_equation('"width" = 70')
    unknown = await part.add_equation('"D9@Nothing" = 5')
    doc.mgr.mode = "leave"
    left = await part.add_equation('"Depth" = 5')

    assert 'equation must read "Name" = expression' in (bad_text.error or "")
    assert "already has an equation for 'Width'" in (again.error or "")
    assert (unknown.error or "").startswith(
        "SOLIDWORKS refused the equation '\"D9@Nothing\" = 5': an unknown name"
    )
    assert "refused the equation" in (left.error or "")
    assert ("delete", 1) in doc.calls and doc.mgr.texts == [WIDTH]


@pytest.mark.asyncio
async def test_edit_refusals(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_equation(WIDTH)
    await part.add_equation('"Depth" = 10')

    bad_target = await part.edit_equation('"Width" = 80')
    missing = await part.edit_equation('"Width" = 80', index=5)
    clash = await part.edit_equation('"Depth" = 80', index=0)
    doc.mgr.drop_edits = True
    dropped = await part.edit_equation('"Width" = "Q"', index=0)

    assert "index or its name" in (bad_target.error or "")
    assert "No equation at index 5" in (missing.error or "")
    assert "already has an equation for 'Depth'" in (clash.error or "")
    assert dropped.error == (
        'SOLIDWORKS kept \'"Width" = 60\' and did not apply \'"Width" = "Q"\': an '
        "unknown name, bad syntax or a circular reference. The equation is unchanged."
    )


@pytest.mark.asyncio
async def test_delete_refusals(part: _Mixin) -> None:
    doc = part.currentModel
    await part.add_equation(WIDTH)
    await part.add_equation(DRIVER)

    both = await part.delete_equation(0, "Width")
    used = await part.delete_equation(name="Width")
    unknown = await part.delete_equation(name="Nope")
    doc.mgr.keep_on_delete = True
    kept = await part.delete_equation(index=1)

    assert "index or its name" in (both.error or "")
    assert "'Width' is used by 1: " in (used.error or "")
    assert "No equation named 'Nope'" in (unknown.error or "")
    assert kept.error == (
        'SOLIDWORKS did not delete equation 1 ("D1@Sketch1" = "Width").'
    )


@pytest.mark.asyncio
async def test_no_manager_and_no_part(
    part: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    part.currentModel.no_manager = True
    none = await part.list_equations()
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    assembly = await part.add_equation(WIDTH)

    assert none.error == "SOLIDWORKS returned no equation manager for the part."
    assert "requires an active part document" in (assembly.error or "")


def test_broken_rows_name_what_the_part_lost(part: _Mixin) -> None:
    """A deleted feature left the Equations folder failing with no row named."""
    doc = part.currentModel
    doc.mgr.texts = [
        '"Width" = 60',
        '"D1@Boss-Extrude1" = "Width"',
        '"d1@sketch1" = "Height" / 2 + "Height"',
        '"Mass" = "SW-Mass@Part1.SLDPRT"',
    ]
    doc.Parameter = lambda name: object() if name.lower() == "d1@sketch1" else None

    broken = eq.broken_rows(part)

    assert broken == [
        {
            "index": 1,
            "equation": '"D1@Boss-Extrude1" = "Width"',
            "missing": ["D1@Boss-Extrude1"],
        },
        {
            "index": 2,
            "equation": '"d1@sketch1" = "Height" / 2 + "Height"',
            "missing": ["Height"],
        },
    ]
    hint = eq.broken_hint(broken)
    assert 'row 1 "D1@Boss-Extrude1" = "Width" (no D1@Boss-Extrude1)' in hint
    assert "(no Height)" in hint and "edit_equation" in hint
