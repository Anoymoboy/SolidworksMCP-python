"""The base adapter's list_faces / resolve_face_id defaults report a missing capability."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import SolidWorksAdapter
from solidworks_mcp.adapters.mock_adapter import MockSolidWorksAdapter


@pytest.mark.asyncio
async def test_list_faces_default_says_the_adapter_lacks_it() -> None:
    # Call the base implementation directly: every concrete adapter overrides it.
    result = await SolidWorksAdapter.list_faces(MockSolidWorksAdapter({}))

    assert not result.is_success
    assert result.error == "list_faces is not implemented by this adapter"


@pytest.mark.asyncio
async def test_resolve_face_id_default_says_the_adapter_lacks_it() -> None:
    result = await SolidWorksAdapter.resolve_face_id(MockSolidWorksAdapter({}), "x")

    assert not result.is_success
    assert result.error == "resolve_face_id is not implemented by this adapter"
