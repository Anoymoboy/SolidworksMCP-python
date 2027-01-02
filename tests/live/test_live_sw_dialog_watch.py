"""A question SolidWorks asks during a call is left for a person.

Some SolidWorks calls stop on a modal dialog. The dialog watch closes only the
messages it knows; at a question the call waits, and the result names it.

``SendMsgToUser2`` stands in for the dialog: it shows a Yes/No message box and
does not return until it is answered. A helper thread in this test answers it,
in place of a person, well after the watch's timeout.

Run with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_dialog_watch.py::test_a_question_is_left_for_a_person

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import threading
import time

import pytest

from solidworks_mcp.adapters.solidworks.dialog_watch import (
    close_dialog,
    solidworks_dialogs,
)
from tests.live.evidence import evidence

_SW_MB_QUESTION = 3  # swMessageBoxIcon_e
_SW_MB_YES_NO = 5  # swMessageBoxBtn_e
_SW_MB_NO = 7  # swMessageBoxResult_e


@pytest.mark.asyncio
async def test_a_question_is_left_for_a_person(scratch, monkeypatch):
    adapter = scratch.adapter
    monkeypatch.setenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", "3")
    pid = adapter._session_owner().pid
    before = {box.hwnd for box in solidworks_dialogs(pid=pid)}

    def answer() -> None:
        """Close this test's own box 8 s after the call began."""
        time.sleep(8)
        for box in solidworks_dialogs(pid=pid):
            if box.hwnd not in before:
                close_dialog(box, 0)

    helper = threading.Thread(target=answer, daemon=True)
    started = time.monotonic()
    helper.start()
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
    assert 8 <= waited < 20, "the watch answered the question itself"
    note = result.metadata["dialogs"]
    assert "waited for a person" in note
    assert "Yes, No" in note

    listed = await adapter.list_open_documents()
    evidence("next call", {"status": str(listed.status)})
    assert listed.is_success
