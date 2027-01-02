"""What the exporters do to the file at the target (``export_file``, ``export_image``).

``SaveAs3`` returns 0 or True without a file and False with one
(com-api-pitfalls #70, #94, #134), so the fakes answer one thing and do another.
"""

from __future__ import annotations

import os
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest.mock import Mock

import pytest

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter


@pytest.fixture
def adapter(monkeypatch: pytest.MonkeyPatch) -> PyWin32Adapter:
    """The real adapter over a part whose ``SaveAs3`` answers ``answer``."""
    base = "solidworks_mcp.adapters.pywin32_adapter."
    monkeypatch.setattr(base + "PYWIN32_AVAILABLE", True)
    monkeypatch.setattr(base + "platform.system", lambda: "Windows")
    monkeypatch.setattr(
        base + "pywintypes", SimpleNamespace(com_error=RuntimeError), raising=False
    )
    monkeypatch.setattr(
        base + "_ComSessionCoordinator",
        lambda _adapter: SimpleNamespace(),
        raising=False,
    )
    made = PyWin32Adapter({})
    made.currentModel = SimpleNamespace(
        GetPathName=lambda: r"C:\work\arm.sldprt",
        GetTitle=lambda: "arm",
        SelectionManager=SimpleNamespace(GetSelectedObjectCount2=lambda mark: 0),
        ClearSelection2=lambda every: None,
        ShowNamedView2=Mock(),
        SaveAs3=Mock(return_value=True),
    )
    made.swApp = SimpleNamespace(ActiveDoc=made.currentModel, Frame=None)
    monkeypatch.setattr(made, "_zoom_to_fit", lambda doc: None)
    return made


def _writes(adapter: PyWin32Adapter, content: bytes, answer: Any = True) -> None:
    def save(path: str, *_args: Any) -> Any:
        Path(path).write_bytes(content)
        return answer

    adapter.currentModel.SaveAs3 = Mock(side_effect=save)


# ---- export_file -------------------------------------------------------------------


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("answer", "reason"),
    [(256, "error 256: this document cannot be saved with"), (True, "returned True")],
)
async def test_an_export_that_wrote_no_file_is_an_error(
    adapter: PyWin32Adapter, tmp_path: Path, answer: Any, reason: str
) -> None:
    adapter.currentModel.SaveAs3 = Mock(return_value=answer)

    result = await adapter.export_file(str(tmp_path / "bracket.dwg"), "dwg")

    assert result.is_error
    assert "SolidWorks wrote no file to" in result.error and reason in result.error
    assert os.listdir(tmp_path) == []


@pytest.mark.asyncio
async def test_an_empty_file_is_no_export(
    adapter: PyWin32Adapter, tmp_path: Path
) -> None:
    out = tmp_path / "plan.pdf"
    out.write_bytes(b"last good")
    _writes(adapter, b"")

    result = await adapter.export_file(str(out), "pdf")

    assert result.is_error
    assert out.read_bytes() == b"last good" and os.listdir(tmp_path) == ["plan.pdf"]


@pytest.mark.asyncio
@pytest.mark.parametrize("fmt", ["pdf", "step", "parasolid"])
async def test_a_failed_export_keeps_the_last_good_file(
    adapter: PyWin32Adapter, tmp_path: Path, fmt: str
) -> None:
    out = tmp_path / {"pdf": "p.pdf", "step": "p.STP", "parasolid": "p.x_t"}[fmt]
    out.write_bytes(b"last good")
    adapter.currentModel.SaveAs3 = Mock(side_effect=RuntimeError("busy"))

    result = await adapter.export_file(str(out), fmt)

    assert result.is_error and out.read_bytes() == b"last good"
    assert os.listdir(tmp_path) == [out.name]


@pytest.mark.asyncio
async def test_a_target_in_use_is_an_error(
    adapter: PyWin32Adapter, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A PDF open in a viewer: the old picture is not the new export."""
    out = tmp_path / "plan.pdf"
    out.write_bytes(b"previous revision")

    def locked(*_args: Any) -> None:
        raise PermissionError("being used by another process")

    monkeypatch.setattr(os, "replace", locked)

    result = await adapter.export_file(str(out), "pdf")

    assert result.is_error and "is in use and was not replaced" in result.error
    adapter.currentModel.SaveAs3.assert_not_called()
    assert out.read_bytes() == b"previous revision"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "fmt", "wanted"),
    [
        ("base.sldprt", "step", ".step or .stp"),
        ("plan.dxf", "pdf", ".pdf"),
        ("notes.docx", "iges", ".igs or .iges"),
        ("photo.jpg", "gltf", ".gltf or .glb"),
        ("plan.jpg", "dwg", ".dwg"),
    ],
)
async def test_another_kind_of_file_is_never_replaced(
    adapter: PyWin32Adapter, tmp_path: Path, name: str, fmt: str, wanted: str
) -> None:
    out = tmp_path / name
    out.write_bytes(b"mine")
    _writes(adapter, b"native part")

    result = await adapter.export_file(str(out), fmt)

    assert result.is_error and f"must end in {wanted} (got '{name}')" in result.error
    assert out.read_bytes() == b"mine"
    adapter.currentModel.SaveAs3.assert_not_called()


@pytest.mark.asyncio
async def test_an_export_needs_a_path(adapter: PyWin32Adapter) -> None:
    result = await adapter.export_file(" ", "pdf")

    assert result.is_error and "file_path must be a path ending in .pdf" in result.error


@pytest.mark.asyncio
async def test_a_replaced_export_says_so(
    adapter: PyWin32Adapter, tmp_path: Path
) -> None:
    out = tmp_path / "plan.pdf"
    _writes(adapter, b"pdf", answer=0)

    first = await adapter.export_file(str(out), "pdf")
    again = await adapter.export_file(str(out), "pdf")

    assert first.is_success and again.is_success
    assert "replaced_existing" not in (first.metadata or {})
    assert again.metadata["replaced_existing"] is True


# ---- export_image ------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_picture_shows_the_view_asked_for(
    adapter: PyWin32Adapter, tmp_path: Path
) -> None:
    out = tmp_path / "arm.png"
    out.write_bytes(b"old")
    _writes(adapter, b"png")
    model = r"c:\WORK\arm.SLDPRT" if os.name == "nt" else None

    shown = await adapter.export_image(
        {"file_path": str(out), "view_orientation": "ISO", "model_path": model}
    )
    adapter.currentModel.ShowNamedView2.assert_called_once_with("", 7)
    adapter.currentModel.ShowNamedView2.side_effect = RuntimeError("lightweight")
    refused = await adapter.export_image(
        {"file_path": str(tmp_path / "b.png"), "view_orientation": "front"}
    )

    assert shown.data["view"] == "isometric"
    assert shown.data["replaced_existing"] is True and out.read_bytes() == b"png"
    # SolidWorks kept its view: the reply must not claim the other one.
    assert refused.data["view"] == "current"
    assert refused.data["requested_view"] == "front"
    assert "replaced_existing" not in refused.data


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("name", "payload", "message"),
    [
        ("a.png", {"view_orientation": "sideways"}, "view_orientation must be one of"),
        ("a.png", {"model_path": r"C:\p\other.sldprt"}, "is not the active document"),
        ("thesis.docx", {}, "file_path must end in .png"),
    ],
)
async def test_a_picture_that_cannot_be_taken_touches_nothing(
    adapter: PyWin32Adapter,
    tmp_path: Path,
    name: str,
    payload: dict[str, Any],
    message: str,
) -> None:
    out = tmp_path / name
    out.write_bytes(b"mine")
    _writes(adapter, b"png")

    result = await adapter.export_image({"file_path": str(out), **payload})

    assert result.is_error and message in result.error
    assert out.read_bytes() == b"mine"


@pytest.mark.asyncio
async def test_a_failed_picture_keeps_the_last_one(
    adapter: PyWin32Adapter, tmp_path: Path
) -> None:
    out = tmp_path / "arm.png"
    out.write_bytes(b"last good")

    result = await adapter.export_image({"file_path": str(out)})

    assert result.is_error and "All screenshot methods" in result.error
    assert out.read_bytes() == b"last good" and os.listdir(tmp_path) == ["arm.png"]


# ---- STL: one file, whatever the components --------------------------------------


class _StlApp:
    """Preferences by number; 72 is "all components in one file"."""

    def __init__(self, doc: Any) -> None:
        self.ActiveDoc, self.Frame = doc, None
        self.values: dict[int, Any] = {72: False, 70: True}
        self.GetUserPreferenceToggle = self.values.__getitem__
        self.SetUserPreferenceToggle = self.values.__setitem__
        self.GetUserPreferenceIntegerValue = self.values.__getitem__
        self.SetUserPreferenceIntegerValue = self.values.__setitem__
        self.GetUserPreferenceDoubleValue = self.values.__getitem__
        self.SetUserPreferenceDoubleValue = self.values.__setitem__


@pytest.fixture
def assembly(adapter: PyWin32Adapter) -> PyWin32Adapter:
    """Three components: SolidWorks writes one file each unless told otherwise."""
    doc = adapter.currentModel
    app = adapter.swApp = _StlApp(doc)
    doc.ResolveAllLightweightComponents = Mock()

    def save(path: str, version: int, options: int) -> int:
        target = Path(path)
        names = (
            [target.name]
            if app.values[72]
            else [f"{target.stem} - {n}.STL" for n in ("P-1", "P-2", "Q-1")]
        )
        for name in names:
            (target.parent / name).write_bytes(b"new")
        return 0

    doc.SaveAs3 = Mock(side_effect=save)
    return adapter


@pytest.mark.asyncio
async def test_an_assembly_is_one_stl_file(
    assembly: PyWin32Adapter, tmp_path: Path
) -> None:
    """Without the preference it left three part files and reported a failure."""
    theirs = tmp_path / "asm - P-1.STL"
    theirs.write_bytes(b"the user's")
    out = tmp_path / "asm.stl"

    result = await assembly.export_file(str(out), "stl")

    assert result.is_success, result.error
    assert sorted(os.listdir(tmp_path)) == ["asm - P-1.STL", "asm.stl"]
    assert out.read_bytes() == b"new" and theirs.read_bytes() == b"the user's"
    assert assembly.swApp.values == {72: False, 70: True}
    doc = assembly.currentModel
    assert doc.SaveAs3.call_args.args[1:] == (0, 3)  # silent, a copy
    doc.ResolveAllLightweightComponents.assert_called_once_with(True)


@pytest.mark.asyncio
@pytest.mark.parametrize("error", [None, RuntimeError("busy")])
async def test_component_files_never_reach_the_folder(
    assembly: PyWin32Adapter, tmp_path: Path, error: Any
) -> None:
    """SolidWorks splitting the export anyway is a failure that leaves nothing."""
    out = tmp_path / "asm.stl"
    out.write_bytes(b"old")

    def split(path: str, *_args: Any) -> int:
        for name in ("asm - P-1.STL", "asm - Q-1.STL"):
            (Path(path).parent / name).write_bytes(b"part")
        if error:
            raise error
        return 1

    assembly.currentModel.SaveAs3 = Mock(side_effect=split)

    result = await assembly.export_file(str(out), "stl")

    assert result.is_error
    if not error:
        assert "STL export failed" in result.error
        assert "asm - P-1.STL, asm - Q-1.STL" in result.error
        assert "error 1: general save error" in result.error
    assert os.listdir(tmp_path) == ["asm.stl"] and out.read_bytes() == b"old"
    assert assembly.swApp.values == {72: False, 70: True}


@pytest.mark.asyncio
async def test_an_stl_preference_that_cannot_be_set_stops_the_export(
    assembly: PyWin32Adapter, tmp_path: Path
) -> None:
    assembly.swApp.SetUserPreferenceToggle = lambda key, value: None

    result = await assembly.export_file(str(tmp_path / "asm.stl"), "stl")

    assert "rejected" in result.error and os.listdir(tmp_path) == []
    assembly.currentModel.SaveAs3.assert_not_called()


@pytest.mark.asyncio
async def test_a_selection_export_keeps_the_option_it_was_measured_with(
    adapter: PyWin32Adapter, tmp_path: Path
) -> None:
    """Only a whole-document export is silent: option 2 alone is "copy"."""
    _writes(adapter, b"new")
    doc = adapter.currentModel
    doc.SelectionManager.GetSelectedObjectCount2 = lambda mark: 1

    await adapter.export_file(str(tmp_path / "a.step"), "step", selected_only=True)
    doc.SelectionManager.GetSelectedObjectCount2 = lambda mark: 0
    await adapter.export_file(str(tmp_path / "a.step"), "step")

    assert [c.args[1:] for c in doc.SaveAs3.call_args_list] == [(0, 2), (0, 3)]


@pytest.mark.asyncio
@pytest.mark.parametrize("options", [None, {"quality": "fine", "units": "mm"}])
@pytest.mark.parametrize(
    "name", ["a.stl", "a.3mf", "a.step", "a.pdf", "a.x_t", "a.jpg", "a.glb"]
)
async def test_a_reported_save_error_keeps_the_last_good_file(
    assembly: PyWin32Adapter, tmp_path: Path, name: str, options: Any
) -> None:
    """Error bits beside a file with something in it: it may be half a file."""
    out = tmp_path / name
    out.write_bytes(b"previous good")
    _writes(assembly, b"partial", 256)
    fmt = {"x_t": "parasolid"}.get(name[2:], name[2:])
    if fmt == "stl" and options:
        options = {**options, "binary": True}
        assembly.swApp.values |= {211: 0, 69: True, 2: 0.1, 3: 0.1, 78: 2}

    result = await assembly.export_file(str(out), fmt, stl_options=options)

    assert result.is_error and "error 256: this document cannot" in result.error
    assert out.read_bytes() == b"previous good" and os.listdir(tmp_path) == [name]


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [0, True, False, None])
@pytest.mark.parametrize("name", ["a.stl", "a.step"])
async def test_an_answer_without_error_bits_does_not_undo_a_written_file(
    assembly: PyWin32Adapter, tmp_path: Path, name: str, answer: Any
) -> None:
    _writes(assembly, b"new", answer)

    result = await assembly.export_file(str(tmp_path / name), name[2:])

    assert result.is_success, result.error
    assert (tmp_path / name).read_bytes() == b"new"
