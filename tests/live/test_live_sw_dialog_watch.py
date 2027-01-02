"""A question SolidWorks asks during a call is left for a person.

Some SolidWorks calls stop on a modal dialog. The dialog watch closes only the
messages it knows; at a question the call waits, and the result names it.

``SendMsgToUser2`` stands in for the dialog: it shows a Yes/No message box and
does not return until it is answered. Its text cannot be read from outside, so
no program can tell this box from another one: **a person has to answer it**.
The test sends nothing to any window and runs only with ``SW_TEST_MANUAL=1``.

Run with::

    $env:SW_TEST_MANUAL = "1"
    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_dialog_watch.py::test_a_question_is_left_for_a_person

Wait 10 seconds or more, then press No in the box. Without a person use
``tests/solidworks_mcp/adapters/solidworks/test_dialog_watch.py``.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import os
import time

import pytest

from tests.live.evidence import evidence

_SW_MB_QUESTION = 3  # swMessageBoxIcon_e
_SW_MB_YES_NO = 5  # swMessageBoxBtn_e
_SW_MB_NO = 7  # swMessageBoxResult_e


@pytest.mark.skipif(
    os.getenv("SW_TEST_MANUAL") != "1", reason="a person has to answer the dialog"
)
@pytest.mark.asyncio
async def test_a_question_is_left_for_a_person(scratch, monkeypatch):
    adapter = scratch.adapter
    monkeypatch.setenv("SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS", "3")

    started = time.monotonic()
    result = adapter._handle_com_operation(
        "ask_user",
        lambda: adapter.swApp.SendMsgToUser2(
            "Dialog watch test: wait 10 seconds, then press No.",
            _SW_MB_QUESTION,
            _SW_MB_YES_NO,
        ),
    )
    waited = time.monotonic() - started
    evidence(
        "a question",
        {"answer": result.data, "seconds": round(waited, 1), **(result.metadata or {})},
    )

    assert result.is_success
    assert result.data == _SW_MB_NO
    assert waited >= 8, "answered too early to show that the watch leaves it"
    note = result.metadata["dialogs"]
    assert "waited for a person" in note
    assert "Yes, No" in note

    listed = await adapter.list_open_documents()
    evidence("next call", {"status": str(listed.status)})
    assert listed.is_success
