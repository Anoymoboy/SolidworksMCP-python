"""The live tests never close a document they did not open, on real SolidWorks.

``CloseAllDocuments(True)`` ran after every live test, so a part somebody had
open with unsaved changes was closed without a question. The tests now close
only what they opened (``tests/live/open_documents.py``), and the drain script
and the tutorials pass False, which leaves unsaved work open.

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``).
"""

from __future__ import annotations

import pytest

from tests.live import open_documents
from tests.live.evidence import evidence


async def _titles(adapter) -> set[str]:
    listed = await adapter.list_open_documents()
    assert listed.is_success, listed.error
    return {row["title"] for row in listed.data}


async def _unsaved_part(adapter) -> str:
    """A never-saved part with a circle in it; returns its title."""
    before = await _titles(adapter)
    assert (await adapter.create_part()).is_success
    assert (await adapter.create_sketch("Front")).is_success
    assert (await adapter.add_circle(0, 0, 10)).is_success
    assert (await adapter.exit_sketch()).is_success
    (title,) = await _titles(adapter) - before
    return title


@pytest.mark.asyncio
async def test_only_the_tests_own_documents_are_closed(scratch, monkeypatch):
    adapter = scratch.adapter
    someones = await _unsaved_part(adapter)
    monkeypatch.setattr(open_documents, "_keep", None)
    open_documents.remember_open_documents(adapter, None)
    ours = await _unsaved_part(adapter)

    open_documents.close_test_documents(adapter)
    after_cleanup = await _titles(adapter)
    adapter._attempt(lambda: adapter.swApp.CloseAllDocuments(False))
    after_drain = await _titles(adapter)
    evidence(
        "documents left open",
        {
            "someone's": someones,
            "the test's": ours,
            "after the test": sorted(after_cleanup),
            "after CloseAllDocuments(False)": sorted(after_drain),
        },
    )

    assert someones in after_cleanup and ours not in after_cleanup
    assert someones in after_drain
