"""list_faces and resolve_face_id pass through ConnectionPoolAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter


class _FacesStub:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    def is_connected(self) -> bool:
        return True

    async def list_faces(
        self, surface_type: Any, min_area_mm2: Any, limit: Any, component: Any = None
    ) -> AdapterResult[dict]:
        self.calls.append(
            ("list_faces", (surface_type, min_area_mm2, limit, component))
        )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"returned": 1})

    async def resolve_face_id(self, face_id: str) -> AdapterResult[dict]:
        self.calls.append(("resolve_face_id", (face_id,)))
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS, data={"face_id": face_id}
        )


def test_pool_defines_its_own_passthroughs() -> None:
    assert "list_faces" in vars(ConnectionPoolAdapter)
    assert "resolve_face_id" in vars(ConnectionPoolAdapter)


@pytest.mark.asyncio
async def test_both_are_forwarded() -> None:
    stub = _FacesStub()
    pool = ConnectionPoolAdapter(adapter_factory=lambda: stub, max_size=1)
    await pool.connect()
    try:
        listed = await pool.list_faces(None, None, 200)
        resolved = await pool.resolve_face_id("mock:3")
    finally:
        await pool.disconnect()

    assert listed.data == {"returned": 1}
    assert resolved.data == {"face_id": "mock:3"}
    assert stub.calls == [
        ("list_faces", (None, None, 200, None)),
        ("resolve_face_id", ("mock:3",)),
    ]
