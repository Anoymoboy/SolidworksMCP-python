"""Converting SolidWorks files on disk (``file_conversion``)."""

from __future__ import annotations

import asyncio
import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import file_conversion as fc


def _ok(data: Any = None) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)


def _bad(error: str | None) -> AdapterResult[Any]:
    return AdapterResult(status=AdapterResultStatus.ERROR, error=error)


class _Fake(fc.SolidWorksFileConversionMixin):
    """Documents by path; the export writes ``payload`` (nothing when empty)."""

    def __init__(self, open_docs: list[str] | None = None, active: str | None = None):
        self.docs = list(open_docs or [])
        self.active = active
        self.changed: Any = False  # unsaved changes in what it opened
        self.calls: list[tuple[str, Any]] = []
        self.payload = b"data"
        self.list_result: AdapterResult[Any] | None = None
        self.open_error: str | None = None
        self.export_error: str | None = None

    async def list_open_documents(self) -> AdapterResult[Any]:
        if self.list_result is not None:
            return self.list_result
        return _ok(
            [
                {
                    "title": os.path.basename(p) or "Part1",
                    "path": p,
                    "is_active": p == self.active,
                    "unsaved_changes": self.changed,
                }
                for p in self.docs
            ]
        )

    async def open_model(self, path: str) -> AdapterResult[Any]:
        self.calls.append(("open", path))
        if self.open_error:
            return _bad(self.open_error)
        self.docs.append(path)
        self.active = path
        return _ok()

    async def activate_document(self, which: str) -> AdapterResult[Any]:
        self.calls.append(("activate", which))
        self.active = which
        return _ok()

    async def export_file(self, path: str, fmt: str) -> AdapterResult[Any]:
        self.calls.append(("export", (os.path.basename(path), fmt)))
        if self.export_error:
            return _bad(self.export_error)
        if self.payload:
            Path(path).write_bytes(self.payload)
        return _ok()

    async def close_model(self, save: bool = False) -> AdapterResult[Any]:
        self.calls.append(("close", self.active))
        self.docs.remove(self.active)
        self.active = None
        return _ok()


def _file(folder: Path, name: str) -> str:
    path = folder / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"sw")
    return str(path)


def test_format_and_type_checks(tmp_path: Path) -> None:
    assert fc.format_name(".STP") == "step"
    assert fc.format_name("x_b") == "parasolid"
    with pytest.raises(ValueError, match="target_format must be one of"):
        fc.format_name("obj")
    assert fc.source_type("a.SLDASM") == "Assembly"
    with pytest.raises(ValueError, match="is not a SolidWorks part"):
        fc.source_type("a.txt")
    fc.check_pair("Drawing", "pdf")
    with pytest.raises(
        ValueError, match="A drawing exports to dwg, jpg, pdf, not step"
    ):
        fc.check_pair("Drawing", "step")
    with pytest.raises(ValueError, match="pdf is for drawings; a part cannot"):
        fc.check_pair("Part", "pdf")


def test_conversion_request(tmp_path: Path) -> None:
    part = _file(tmp_path, "a.sldprt")

    plain = fc.conversion_request(part, "step")
    named = fc.conversion_request(part, "parasolid", str(tmp_path / "o" / "b.x_b"))
    foldered = fc.conversion_request(part, "stl", None, str(tmp_path / "out"))

    assert plain == {
        "source": part,
        "kind": "Part",
        "format": "step",
        "target": str(tmp_path / "a.step"),
    }
    assert named["target"] == str(tmp_path / "o" / "b.x_b")
    assert foldered["target"] == str(tmp_path / "out" / "a.stl")
    with pytest.raises(ValueError, match=r"must end in \.step or \.stp"):
        fc.conversion_request(part, "step", str(tmp_path / "a.igs"))
    with pytest.raises(FileNotFoundError, match="There is no file"):
        fc.conversion_request(str(tmp_path / "missing.sldprt"), "step")


def test_batch_sources(tmp_path: Path) -> None:
    top = _file(tmp_path, "a.sldprt")
    _file(tmp_path, "~$a.sldprt")
    _file(tmp_path, "notes.txt")
    _file(tmp_path, "b.slddrw")
    deep = _file(tmp_path, "sub/c.sldasm")

    assert fc.batch_sources(str(tmp_path), ["*.sldprt"], False) == [top]
    assert fc.batch_sources(str(tmp_path), [], True) == [
        top,
        str(tmp_path / "b.slddrw"),
        deep,
    ]
    assert fc.batch_sources(str(tmp_path), ["*"], False) == [
        top,
        str(tmp_path / "b.slddrw"),
    ]
    with pytest.raises(FileNotFoundError, match="There is no folder"):
        fc.batch_sources(str(tmp_path / "none"), [], False)


@pytest.mark.asyncio
async def test_converts_a_closed_file_and_restores_the_active_one(
    tmp_path: Path,
) -> None:
    part = _file(tmp_path, "a.sldprt")
    fake = _Fake(open_docs=["", "C:/other.sldasm"], active="")

    result = await fake.convert_file_format(part, "step")

    assert result.is_success, result.error
    assert result.data == {
        "source_file": part,
        "target_file": str(tmp_path / "a.step"),
        "format": "step",
        "document_type": "Part",
        "size_bytes": 4,
        "was_open": False,
        "closed": True,
    }
    assert fake.calls == [
        ("open", part),
        ("export", ("a.step", "step")),
        ("close", part),
        ("activate", "Part1"),
    ]


@pytest.mark.asyncio
async def test_an_open_file_stays_open(tmp_path: Path) -> None:
    drawing = _file(tmp_path, "d.slddrw")
    (tmp_path / "d.pdf").write_bytes(b"old")
    fake = _Fake(open_docs=[drawing], active=drawing)

    result = await fake.convert_file_format(drawing, "pdf")

    assert result.data["was_open"] is True and result.data["closed"] is None
    assert fake.calls == [("activate", drawing), ("export", ("d.pdf", "pdf"))]
    assert fake.docs == [drawing]


@pytest.mark.asyncio
async def test_failures(tmp_path: Path) -> None:
    part = _file(tmp_path, "a.sldprt")

    listing = _Fake()
    listing.list_result = _bad(None)
    unopened = _Fake()
    unopened.open_error = "Failed to open model"
    refused = _Fake()
    refused.export_error = "boom"
    empty = _Fake()
    empty.payload = b""

    no_list = await listing.convert_file_format(part, "step")
    no_open = await unopened.convert_file_format(part, "step")
    no_export = await refused.convert_file_format(part, "step")
    nothing = await empty.convert_file_format(part, "step")
    bad = await _Fake().convert_file_format(part, "obj")

    assert no_list.error == "Could not list the open documents."
    assert no_open.error == f"Could not open {part}: Failed to open model"
    assert no_export.error == f"Could not export {part} to step: boom"
    assert refused.docs == []
    assert (
        nothing.error
        == f"SOLIDWORKS wrote nothing to {tmp_path / 'a.step'} for {part}."
    )
    assert bad.error.startswith("target_format must be one of")


@pytest.mark.asyncio
async def test_batch_export(tmp_path: Path) -> None:
    src = tmp_path / "src"
    a = _file(src, "a.sldprt")
    _file(src, "d.slddrw")
    c = _file(src, "sub/c.sldasm")
    out = tmp_path / "out"

    result = await _Fake().batch_export(str(src), str(out), "stl", None, True)

    assert result.is_success
    assert result.data["counts"] == {
        "matched": 3,
        "exported": 2,
        "skipped": 1,
        "failed": 0,
    }
    assert [e["target_file"] for e in result.data["exported"]] == [
        str(out / "a.stl"),
        str(out / "sub" / "c.stl"),
    ]
    assert [e["source_file"] for e in result.data["exported"]] == [a, c]
    assert result.data["skipped"][0]["reason"].startswith("A drawing exports to")


@pytest.mark.asyncio
async def test_batch_export_failures(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    src = tmp_path / "src"
    _file(src, "a.sldprt")
    _file(src, "b.sldprt")
    refused = _Fake()
    refused.export_error = "boom"
    some = _Fake()
    real = some.export_file

    async def first_fails(path: str, fmt: str) -> AdapterResult[Any]:
        if path.endswith("a.step"):
            return _bad("boom")
        return await real(path, fmt)

    some.export_file = first_fails  # type: ignore[method-assign]

    all_failed = await refused.batch_export(str(src), str(tmp_path / "o"), "step")
    partly = await some.batch_export(str(src), str(tmp_path / "p"), "step")
    unknown = await _Fake().batch_export(str(src), str(tmp_path / "o"), "obj")
    none = await _Fake().batch_export(
        str(src), str(tmp_path / "o"), "step", ["*.slddrw"]
    )
    monkeypatch.setattr(fc, "MAX_BATCH", 1)
    many = await _Fake().batch_export(str(src), str(tmp_path / "o"), "step")

    assert (
        all_failed.error
        == f"No file was exported to step: {src / 'a.sldprt'}: Could not export {src / 'a.sldprt'} to step: boom"
    )
    assert all_failed.data["counts"]["failed"] == 2
    assert partly.is_success and partly.data["counts"]["exported"] == 1
    assert partly.data["failed"][0]["source_file"] == str(src / "a.sldprt")
    assert unknown.error.startswith("target_format must be one of")
    assert none.error == f"No SolidWorks files match ['*.slddrw'] in {src}."
    assert many.error.startswith("2 files match; at most 1 per batch_export")


@pytest.mark.asyncio
async def test_convert_selection(tmp_path: Path) -> None:
    from unittest.mock import AsyncMock

    part = _file(tmp_path, "a.sldprt")
    fake = _Fake(open_docs=[part], active=part)
    target = tmp_path / "a.step"
    target.write_bytes(b"previous")
    fake.export_file = AsyncMock(return_value=_bad(fc.EMPTY_SELECTION))
    refused = await fake.convert_file_format(part, "step", selected_only=True)
    assert fc.EMPTY_SELECTION in refused.error
    assert target.read_bytes() == b"previous"
    fake.export_file.assert_awaited_once_with(str(target), "step", selected_only=True)

    async def save(path, fmt, *, selected_only):
        assert selected_only and fmt == "step"
        Path(path).write_bytes(b"selected")
        result = _ok()
        result.metadata = {"export_selection": {"selection_count": 1}}
        return result

    fake.export_file = save
    batch = await fake.batch_export(
        str(tmp_path), str(tmp_path), "step", selected_only=True
    )
    assert batch.data["exported"][0]["selection_count"] == 1


@pytest.mark.asyncio
async def test_a_part_and_an_assembly_with_one_name_get_a_file_each(
    tmp_path: Path,
) -> None:
    """bracket.sldasm and bracket.sldprt used to share (and lose) bracket.step."""
    src, out = tmp_path / "src", tmp_path / "out"
    asm, part = _file(src, "bracket.sldasm"), _file(src, "bracket.sldprt")
    fake = _Fake()

    result = await fake.batch_export(str(src), str(out), "step")

    assert result.data["counts"]["exported"] == 2
    assert sorted(os.listdir(out)) == ["bracket.step", "bracket_sldprt.step"]
    assert [(e["source_file"], e["target_file"]) for e in result.data["exported"]] == [
        (asm, str(out / "bracket.step")),
        (part, str(out / "bracket_sldprt.step")),
    ]
    assert result.data["renamed"] == {part: "bracket_sldprt.step"}


def test_free_target_keeps_counting() -> None:
    taken = {os.path.normcase(p) for p in ("a.step", "a_sldprt.step")}

    assert fc.free_target("b.step", "b.sldprt", taken) == "b.step"
    assert fc.free_target("A.step", "A.SLDPRT", {os.path.normcase("A.step")}) == (
        "A_sldprt.step"
    )
    assert fc.free_target("a.step", "a.sldprt", taken) == "a_sldprt_2.step"


@pytest.mark.asyncio
async def test_a_failed_drawing_conversion_keeps_the_earlier_file(
    tmp_path: Path,
) -> None:
    drawing = _file(tmp_path, "d.slddrw")
    (tmp_path / "d.pdf").write_bytes(b"last good")
    fake = _Fake(open_docs=[drawing], active=drawing)
    fake.export_error = "boom"

    result = await fake.convert_file_format(drawing, "pdf")

    assert result.is_error
    assert (tmp_path / "d.pdf").read_bytes() == b"last good"


def test_export_reply_fields() -> None:
    result = _ok()
    assert fc.export_selection(result) == {}
    result.metadata = {
        "export_selection": {"selection_count": 1},
        "replaced_existing": True,
    }
    assert fc.export_selection(result) == {
        "selection_count": 1,
        "replaced_existing": True,
    }


# ---- what a conversion may close, and what it puts back ----------------------------

USER = "C:/work/user.sldasm"


class _Stubborn(_Fake):
    """Breaks a step: ``switch`` brings a user's document up, others fail or raise."""

    def __init__(self, **broken: Any) -> None:
        super().__init__(open_docs=[USER], active=USER)
        self.broken = broken

    def _step(self, name: str) -> AdapterResult[Any] | None:
        how = self.broken.get(name)
        if isinstance(how, BaseException):
            raise how
        return _bad(how) if how else None

    async def export_file(self, path: str, fmt: str) -> AdapterResult[Any]:
        result = await super().export_file(path, fmt)
        self.active = self.broken.get("switch", self.active)
        return self._step("export") or result

    async def activate_document(self, which: str) -> AdapterResult[Any]:
        name = os.path.basename(which).replace(".", "_")
        if self.broken.get(f"activate_{name}"):
            self.calls.append(("activate", which))
        return self._step(f"activate_{name}") or await super().activate_document(which)

    async def close_model(self, save: bool = False) -> AdapterResult[Any]:
        return self._step("close") or await super().close_model(save)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "export", [None, "boom", RuntimeError("boom"), AttributeError("boom")]
)
async def test_closes_its_own_file_when_the_export_switched_documents(
    tmp_path: Path, export: Any
) -> None:
    """It closed whatever was active: here the user's assembly, unsaved work and all."""
    part = _file(tmp_path, "a.sldprt")
    fake = _Stubborn(switch=USER, export=export)

    result = await fake.convert_file_format(part, "step")

    assert fake.docs == [USER] and fake.active == USER
    assert ("close", USER) not in fake.calls
    if export is None:
        assert result.data["closed"] is True and "warnings" not in result.data
    else:
        assert result.error == f"Could not export {part} to step: boom"


@pytest.mark.asyncio
async def test_a_cancelled_export_is_cleaned_up_too(tmp_path: Path) -> None:
    part = _file(tmp_path, "a.sldprt")
    fake = _Stubborn(export=asyncio.CancelledError())

    with pytest.raises(asyncio.CancelledError):
        await fake.convert_file_format(part, "step")

    assert fake.docs == [USER] and fake.active == USER


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["still open", RuntimeError("still open")])
async def test_a_failed_close_is_reported_and_the_user_document_comes_back(
    tmp_path: Path, how: Any
) -> None:
    part = _file(tmp_path, "a.sldprt")
    fake = _Stubborn(close=how)

    result = await fake.convert_file_format(part, "step")

    assert result.is_success and result.data["closed"] is False
    assert result.data["warnings"] == [f"{part} was left open: still open"]
    assert fake.active == USER and part in fake.docs


@pytest.mark.asyncio
@pytest.mark.parametrize("how", ["busy", RuntimeError("busy")])
async def test_a_failed_return_is_reported(tmp_path: Path, how: Any) -> None:
    part = _file(tmp_path, "a.sldprt")
    fake = _Stubborn(activate_user_sldasm=how)
    both = _Stubborn(activate_user_sldasm=how, close="still open", export="boom")

    done = await fake.convert_file_format(part, "step")
    failed = await both.convert_file_format(part, "step")

    back = f"{USER} could not be made active again: busy"
    assert done.data["closed"] is True and done.data["warnings"] == [back]
    assert failed.error == (
        f"Could not export {part} to step: boom. {part} was left open: still open. "
        f"{back}"
    )


@pytest.mark.asyncio
async def test_a_file_it_cannot_make_active_is_left_open(tmp_path: Path) -> None:
    """Neither a refused switch nor one that did nothing lets it close."""
    part = _file(tmp_path, "a.sldprt")
    refused = _Stubborn(switch=USER, activate_a_sldprt="busy")
    unmoved = _Stubborn(switch=USER)

    async def nothing(which: str) -> AdapterResult[Any]:
        return _ok()

    unmoved.activate_document = nothing  # type: ignore[method-assign]

    one = await refused.convert_file_format(part, "step")
    two = await unmoved.convert_file_format(part, "step")

    for fake in (refused, unmoved):
        assert fake.docs == [USER, part]
        assert not [c for c in fake.calls if c[0] == "close"]
    assert one.data["warnings"] == [f"{part} was left open: busy"]
    assert two.data["warnings"] == [
        f"{part} was left open: another document stayed active"
    ]


@pytest.mark.asyncio
async def test_nothing_is_closed_when_the_documents_cannot_be_listed(
    tmp_path: Path,
) -> None:
    part = _file(tmp_path, "a.sldprt")
    fake = _Fake(open_docs=[USER], active=USER)
    real = fake.export_file

    async def export(path: str, fmt: str) -> AdapterResult[Any]:
        fake.list_result = _bad("busy")
        return await real(path, fmt)

    fake.export_file = export  # type: ignore[method-assign]

    result = await fake.convert_file_format(part, "step")

    assert result.data["closed"] is False and fake.docs == [USER, part]
    assert result.data["warnings"] == [f"{part} was left open: busy"]
    assert fake.active == USER


@pytest.mark.asyncio
async def test_a_file_that_came_up_in_a_failed_open_is_left(tmp_path: Path) -> None:
    """The open may have brought it up, or somebody else did: nothing tells."""
    part = _file(tmp_path, "a.sldprt")
    fake = _Fake(open_docs=[USER], active=USER)

    async def half(path: str) -> AdapterResult[Any]:
        fake.docs.append(path)
        return _bad("not shown")

    fake.open_model = half  # type: ignore[method-assign]

    result = await fake.convert_file_format(part, "step")

    assert result.error == (
        f"Could not open {part}: not shown. {part} was left open: it is not certain "
        "that this conversion opened it"
    )
    assert fake.docs == [USER, part] and fake.active == USER


@pytest.mark.asyncio
async def test_a_failed_open_without_a_list_says_so(tmp_path: Path) -> None:
    part = _file(tmp_path, "a.sldprt")
    fake = _Fake()

    async def broken(path: str) -> AdapterResult[Any]:
        fake.list_result = _bad("busy")
        return _bad("no answer")

    fake.open_model = broken  # type: ignore[method-assign]

    result = await fake.convert_file_format(part, "step")

    assert result.error == (
        f"Could not open {part}: no answer. {part} may still be open: busy"
    )


@pytest.mark.asyncio
@pytest.mark.parametrize("export", [None, "boom"])
@pytest.mark.parametrize(
    ("changed", "why"),
    [
        (True, "it has unsaved changes"),
        (None, "whether it has unsaved changes could not be read"),
    ],
)
async def test_a_source_that_was_changed_meanwhile_is_left_open(
    tmp_path: Path, changed: Any, why: str, export: Any
) -> None:
    """Another client can edit the file between the export and the close."""
    part = _file(tmp_path, "src/a.sldprt")
    fake, batch = _Stubborn(export=export), _Stubborn(export=export)
    fake.changed = batch.changed = changed
    left = f"{part} was left open: {why}"

    one = await fake.convert_file_format(part, "step")
    many = await batch.batch_export(str(tmp_path / "src"), str(tmp_path / "o"), "step")

    for each in (fake, batch):
        assert each.docs == [USER, part] and each.active == USER
        assert not [c for c in each.calls if c[0] == "close"]
    if export:
        assert one.error == f"Could not export {part} to step: boom. {left}"
        assert many.data["failed"][0]["error"] == one.error
    else:
        assert one.data["closed"] is False and one.data["warnings"] == [left]
        assert many.data["warnings"] == [left]


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("already", "was_open", "warnings"),
    [
        (True, True, []),
        (None, False, ["it is not certain that this conversion opened it"]),
    ],
)
async def test_a_file_somebody_opened_first_is_left(
    tmp_path: Path, already: Any, was_open: bool, warnings: list[str]
) -> None:
    """It came up between the list and the open, so it is not the conversion's."""
    part = _file(tmp_path, "a.sldprt")
    fake = _Fake(open_docs=[USER], active=USER)
    real = fake.open_model

    async def opened(path: str) -> AdapterResult[Any]:
        await real(path)
        return _ok(SimpleNamespace(properties={"already_open": already}))

    fake.open_model = opened  # type: ignore[method-assign]

    result = await fake.convert_file_format(part, "step")

    assert result.is_success and result.data["was_open"] is was_open
    assert fake.docs == [USER, part] and fake.active == USER
    assert result.data.get("warnings", []) == [
        f"{part} was left open: {text}" for text in warnings
    ]


@pytest.mark.asyncio
async def test_a_file_already_open_is_never_closed(tmp_path: Path) -> None:
    """The user had it active; the export switched away, so it is brought back."""
    part = _file(tmp_path, "a.sldprt")
    fake = _Stubborn(switch=USER, export=RuntimeError("boom"))
    fake.docs.append(part)
    fake.active = part

    result = await fake.convert_file_format(part, "step")

    assert result.is_error and fake.docs == [USER, part]
    assert fake.active == part
    assert not [c for c in fake.calls if c[0] == "close"]


@pytest.mark.asyncio
async def test_a_batch_goes_back_to_where_it_started(tmp_path: Path) -> None:
    """After a failed close the next file took the stuck one for the user's."""
    src = tmp_path / "src"
    parts = [_file(src, "a.sldprt"), _file(src, "b.sldprt")]
    fake = _Stubborn(close="still open", activate_user_sldasm="busy")

    stuck = await fake.batch_export(str(src), str(tmp_path / "o"), "step")

    assert [c[1] for c in fake.calls if c[0] == "activate"] == [USER, USER]
    assert stuck.data["counts"]["exported"] == 2
    assert stuck.data["warnings"] == [
        text
        for part in parts
        for text in (
            f"{part} was left open: still open",
            f"{USER} could not be made active again: busy",
        )
    ]

    fake.broken = {}
    clean = await fake.batch_export(str(src), str(tmp_path / "o"), "step")
    assert "warnings" not in clean.data


@pytest.mark.asyncio
async def test_a_batch_needs_the_list_of_open_documents(tmp_path: Path) -> None:
    src = tmp_path / "src"
    _file(src, "a.sldprt")
    fake = _Fake()
    fake.list_result = _bad("busy")

    result = await fake.batch_export(str(src), str(tmp_path / "o"), "step")

    assert result.error == "busy" and fake.calls == []


@pytest.mark.asyncio
async def test_an_unknown_active_document_is_switched_back_anyway(
    tmp_path: Path,
) -> None:
    """The file was open and active; whether it still is cannot be read."""
    part = _file(tmp_path, "a.sldprt")
    fake = _Fake(open_docs=[part, USER], active=part)
    real = fake.export_file

    async def export(path: str, fmt: str) -> AdapterResult[Any]:
        fake.list_result = _bad("busy")
        fake.active = USER
        return await real(path, fmt)

    fake.export_file = export  # type: ignore[method-assign]

    result = await fake.convert_file_format(part, "step")

    assert result.is_success and "warnings" not in result.data
    assert fake.active == part and fake.docs == [part, USER]
