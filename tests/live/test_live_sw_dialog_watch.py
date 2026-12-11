"""A dialog a COM call leaves unanswered is closed, on real SolidWorks.

Some SolidWorks calls stop on a modal dialog and wait for a person; the
server makes every COM call on one thread, so before the dialog watch such a
call froze the whole server (a DXF import hung 13 minutes). The watch closes
the dialog after ``SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS`` and the result
names it.

``SendMsgToUser2`` stands in for the dialog: it shows a Yes/No message box and
does not return until it is answered.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_dialog_watch.py::test_an_unanswered_dialog_is_closed

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import time

import pytest

from tests.live.evidence import evidence

_SW_MB_QUESTION = 3  # swMessageBoxIcon_e
_SW_MB_YES_NO = 5  # swMessageBoxBtn_e
_SW_MB_NO = 7  # swMessageBoxResult_e


@pytest.mark.asyncio
async def test_an_unanswered_dialog_is_closed(scratch, monkeypatch):
    adapter = scratch.adapter
    monkeypatch.setenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", "3")

    started = time.monotonic()
    result = adapter._handle_com_operation(
        "ask_user",
        lambda: adapter.swApp.SendMsgToUser2(
            "Dialog watch test: leave this unanswered.",
            _SW_MB_QUESTION,
            _SW_MB_YES_NO,
        ),
    )
    waited = time.monotonic() - started
    evidence(
        "unanswered dialog",
        {"answer": result.data, "seconds": round(waited, 1), **(result.metadata or {})},
    )

    assert result.is_success
    assert result.data == _SW_MB_NO
    assert 3 <= waited < 15
    note = result.metadata["dialogs"]
    assert "during ask_user" in note
    assert "Yes, No" in note

    listed = await adapter.list_open_documents()
    evidence("next call", {"status": str(listed.status)})
    assert listed.is_success
