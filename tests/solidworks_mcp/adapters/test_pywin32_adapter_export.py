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
