"""Replacing a file without losing it (``output_files``)."""

from __future__ import annotations

import os
from pathlib import Path

import pytest

from solidworks_mcp.adapters.solidworks import output_files as of


def test_save_error_names_the_bits() -> None:
    assert of.save_error(2) == "error 2: the file is read-only"
    assert of.save_error(3) == "error 3: general save error, the file is read-only"
    assert of.save_error(1 << 20) == f"error {1 << 20}"
    assert of.save_error(False) == "returned False"
    assert of.save_error(None) == "returned None"
    assert of.save_error(0) == "returned 0"


def test_stamp_and_content(tmp_path: Path) -> None:
    file = tmp_path / "a.step"
    assert of.stamp(None) is None and of.stamp(str(file)) is None
    assert of.has_content(str(file)) is False
    file.write_bytes(b"")
    assert of.stamp(str(file)) is not None and of.has_content(str(file)) is False
    before = of.stamp(str(file))
    file.write_bytes(b"data")
    assert of.stamp(str(file)) != before and of.has_content(str(file)) is True


def test_checked_extension() -> None:
    assert of.checked_extension("C:/a/B.STP", (".step", ".stp")) == "C:/a/B.STP"
    with pytest.raises(
        ValueError, match=r"out must end in \.step or \.stp \(got 'b\.sldprt'\)"
    ):
        of.checked_extension("C:/a/b.sldprt", (".step", ".stp"), "out")


def test_a_new_file_needs_no_backup(tmp_path: Path) -> None:
    file = tmp_path / "a.pdf"
    with of.replacing(str(file)) as replaced:
        file.write_bytes(b"new")
    assert replaced is False and os.listdir(tmp_path) == ["a.pdf"]


def test_an_earlier_file_is_replaced(tmp_path: Path) -> None:
    file = tmp_path / "a.pdf"
    file.write_bytes(b"old")
    with of.replacing(str(file)) as replaced:
        assert not file.exists()  # SolidWorks has nothing to ask about
        file.write_bytes(b"new")
    assert replaced is True
    assert file.read_bytes() == b"new" and os.listdir(tmp_path) == ["a.pdf"]


@pytest.mark.parametrize("partial", [None, b"half"])
def test_a_failed_write_puts_the_earlier_file_back(
    tmp_path: Path, partial: bytes | None
) -> None:
    file = tmp_path / "a.pdf"
    file.write_bytes(b"old")
    with (
        pytest.raises(RuntimeError, match="^SaveAs3 failed$"),
        of.replacing(str(file)),
    ):
        if partial:
            file.write_bytes(partial)
        raise RuntimeError("SaveAs3 failed")
    assert file.read_bytes() == b"old" and os.listdir(tmp_path) == ["a.pdf"]


def test_writing_nothing_is_a_failure(tmp_path: Path) -> None:
    file = tmp_path / "a.pdf"
    file.write_bytes(b"old")
    with (
        pytest.raises(RuntimeError, match="Nothing was written to"),
        of.replacing(str(file)),
    ):
        pass
    assert file.read_bytes() == b"old"


def test_what_is_not_replaced(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """A folder, a read-only file and a file in use are refused, untouched."""
    file = tmp_path / "a.pdf"
    file.write_bytes(b"old")
    ran = []

    with pytest.raises(IsADirectoryError, match="is a folder"):
        with of.replacing(str(tmp_path)):
            ran.append("folder")
    with monkeypatch.context() as patch:
        patch.setattr(of.os, "access", lambda path, mode: False)
        with pytest.raises(PermissionError, match="is read-only and was not replaced"):
            with of.replacing(str(file)):
                ran.append("read-only")
    with monkeypatch.context() as patch:

        def locked(src: str, dst: str) -> None:
            raise PermissionError("in use")

        patch.setattr(of.os, "replace", locked)
        with pytest.raises(PermissionError, match="is in use and was not replaced"):
            with of.replacing(str(file)):
                ran.append("in use")

    assert ran == [] and file.read_bytes() == b"old"


def test_a_file_that_cannot_go_back_is_named(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "a.pdf"
    file.write_bytes(b"old")
    real = os.replace

    def once(src: str, dst: str) -> None:
        if dst == str(file):
            raise PermissionError("in use")
        real(src, dst)

    monkeypatch.setattr(of.os, "replace", once)
    with pytest.raises(RuntimeError, match=r"boom The earlier file .* kept as .*\.old"):
        with of.replacing(str(file)):
            raise RuntimeError("boom")
    (kept,) = tmp_path.iterdir()
    assert kept.read_bytes() == b"old"


def test_a_backup_that_stays_does_not_fail_the_write(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    file = tmp_path / "a.pdf"
    file.write_bytes(b"old")

    def stuck(path: str) -> None:
        raise PermissionError("in use")

    monkeypatch.setattr(of.os, "remove", stuck)
    with of.replacing(str(file)) as replaced:
        file.write_bytes(b"new")
    assert replaced is True and file.read_bytes() == b"new"


@pytest.mark.parametrize("earlier", [None, b"old"])
def test_an_empty_file_is_a_failure(tmp_path: Path, earlier: bytes | None) -> None:
    file = tmp_path / "a.pdf"
    if earlier:
        file.write_bytes(earlier)
    with pytest.raises(RuntimeError, match="is empty"), of.replacing(str(file)):
        file.write_bytes(b"")
    # A first file is left as it is: nothing proves who made it.
    assert file.read_bytes() == (earlier or b"")
    assert os.listdir(tmp_path) == ["a.pdf"]


def test_a_first_write_that_leaves_nothing_is_a_failure(tmp_path: Path) -> None:
    file = tmp_path / "a.pdf"
    with (
        pytest.raises(RuntimeError, match="Nothing was written to"),
        of.replacing(str(file)),
    ):
        pass
    assert os.listdir(tmp_path) == []
