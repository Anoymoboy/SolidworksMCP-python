"""Mock-adapter parity for convert_file_format and batch_export."""

from __future__ import annotations

from pathlib import Path

import pytest

from solidworks_mcp.adapters import mock_adapter as _mock
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.fixture(autouse=True)
def _no_sleep(monkeypatch: pytest.MonkeyPatch) -> None:
    async def instant(_seconds: float) -> None:
        return None

    monkeypatch.setattr(_mock.asyncio, "sleep", instant)


@pytest.mark.asyncio
async def test_convert_and_batch(tmp_path: Path) -> None:
    part = tmp_path / "a.sldprt"
    part.write_bytes(b"sw")
    (tmp_path / "b.slddrw").write_bytes(b"sw")
    adapter = MockSolidWorksAdapter({})
    await adapter.connect()

    step = await adapter.convert_file_format(str(part), "step")
    stl = await adapter.convert_file_format(str(part), "stl", str(tmp_path / "x.stl"))
    batch = await adapter.batch_export(str(tmp_path), str(tmp_path / "out"), "pdf")

    assert step.data["size_bytes"] == 2048
    assert step.data["target_file"] == str(tmp_path / "a.step")
    assert stl.data["size_bytes"] == (tmp_path / "x.stl").stat().st_size
    assert batch.data["counts"] == {
        "matched": 2,
        "exported": 1,
        "skipped": 1,
        "failed": 0,
    }
