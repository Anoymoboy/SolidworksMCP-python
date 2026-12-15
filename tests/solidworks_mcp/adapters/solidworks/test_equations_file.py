"""Equations linked to an external file (``equations``), pure and over fake COM.

The fake follows the 2026-12-15 probe (com-api-pitfalls #122): ``FilePath``
and ``LinkToFile`` link the file, and ``UpdateValuesFromExternalEquationFile``
takes its values (replacing an equation the part has, adding the others).
"""

from __future__ import annotations

from pathlib import Path

import pytest

from solidworks_mcp.adapters.solidworks import equations as eq
from tests.solidworks_mcp.adapters.solidworks.test_equations import (
    WIDTH,
    _Doc,
    _Mgr,
    _Mixin,
    part,  # noqa: F401 - the fixture
)

# ---- pure helpers ------------------------------------------------------------------


def test_equation_file_request(tmp_path: Path) -> None:
    good = tmp_path / "sizes.TXT"
    good.write_text('"Width"= 60\n', encoding="utf-8")

    assert eq.equation_file_request(None, False) is None
    assert eq.equation_file_request(f" {good} ", True) == str(good.resolve())
    for bad, message in (
        (None, "file_path is required to link"),
        (" ", "file_path is required to link"),
        (str(tmp_path / "a.csv"), "must be a .txt file, not 'a.csv'"),
        (str(tmp_path / "gone.txt"), "No equation file at"),
    ):
        with pytest.raises(ValueError, match=message):
            eq.equation_file_request(bad, True)


def test_file_names(tmp_path: Path) -> None:
    text = '﻿"Width"= 60\n\n\'a comment\n"D1@Sketch1"= "Width"\n"Width"= 70\n'
    file = tmp_path / "sizes.txt"
    file.write_text(text, encoding="utf-8")
    empty = tmp_path / "empty.txt"
    empty.write_text("no equations here\n", encoding="utf-8")

    assert eq.file_names(text) == ["Width", "D1@Sketch1"]
    assert eq.read_file_names(str(file)) == ["Width", "D1@Sketch1"]
    with pytest.raises(ValueError, match="has no equations: write one per line"):
        eq.read_file_names(str(empty))


# ---- fake COM ----------------------------------------------------------------------


class _FileMgr(_Mgr):
    def __init__(self, doc: _Doc) -> None:
        super().__init__(doc)
        self.FilePath = ""
        self._linked = False
        self.refuse_link = False
        self.refuse_unlink = False

    @property
    def LinkToFile(self) -> bool:  # noqa: N802
        return self._linked

    @LinkToFile.setter
    def LinkToFile(self, value: bool) -> None:  # noqa: N802
        if value and self.refuse_link:
            return
        if not value and self.refuse_unlink:
            return
        self._linked = bool(value)

    def UpdateValuesFromExternalEquationFile(self) -> bool:  # noqa: N802
        self.doc.calls.append("update")
        for line in Path(self.FilePath).read_text(encoding="utf-8").splitlines():
            name = eq.lhs_name(line)
            rows = self._rows()
            found = eq.find_by_name(name, rows)
            trial = list(self.texts)
            if found is None:
                trial.append(line)
            else:
                trial[found["index"]] = line
            try:
                eq.evaluate_all(trial, {"D1@Sketch1": 40.0})
            except ValueError:
                continue
            self.texts = trial
        return True


@pytest.fixture
def linked(part: _Mixin) -> _Mixin:  # noqa: F811 - the imported fixture
    part.currentModel.mgr = _FileMgr(part.currentModel)
    return part


def _file(tmp_path: Path, text: str) -> str:
    file = tmp_path / "sizes.txt"
    file.write_text(text, encoding="utf-8")
    return str(file)


@pytest.mark.asyncio
async def test_link_read_again_and_unlink(linked: _Mixin, tmp_path: Path) -> None:
    mgr = linked.currentModel.mgr
    mgr.texts = [WIDTH]
    path = _file(tmp_path, '"Width"= 70\n"Depth"= 5\n"D9@Nothing"= 1\n')

    first = await linked.link_equation_file(path)
    listed = await linked.list_equations()
    unlinked = await linked.link_equation_file(link=False)
    after = await linked.list_equations()

    data = first.data
    assert data["file"] == str(Path(path).resolve()) and data["linked"] is True
    assert data["from_file"] == ["Width", "Depth", "D9@Nothing"]
    assert data["not_taken"] == ["D9@Nothing"]
    assert [r["equation"] for r in data["equations"]] == ['"Width"= 70', '"Depth"= 5']
    assert data["count"] == 2
    assert linked.currentModel.calls[-2:] == ["update", "rebuild"]
    assert listed.data["linked_file"] == str(Path(path).resolve())
    assert unlinked.data == {
        "file": str(Path(path).resolve()),
        "linked": False,
        "equations": data["equations"],
        "count": 2,
    }
    assert after.data["linked_file"] is None


@pytest.mark.asyncio
async def test_link_refusals(linked: _Mixin, tmp_path: Path) -> None:
    mgr = linked.currentModel.mgr
    path = _file(tmp_path, '"Width"= 70\n')

    missing = await linked.link_equation_file(str(tmp_path / "gone.txt"))
    mgr.refuse_link = True
    refused = await linked.link_equation_file(path)
    mgr.refuse_link = False
    assert (await linked.link_equation_file(path)).is_success
    mgr.refuse_unlink = True
    kept = await linked.link_equation_file(link=False)

    assert "No equation file at" in (missing.error or "")
    assert refused.error == (
        f"SOLIDWORKS did not link the equations to {Path(path).resolve()}."
    )
    assert kept.error == "SOLIDWORKS kept the equations linked."
