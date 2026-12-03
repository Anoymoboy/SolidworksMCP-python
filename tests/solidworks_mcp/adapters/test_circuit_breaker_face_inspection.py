"""list_faces and resolve_face_id pass through CircuitBreakerAdapter."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter


class _FacesStub:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def list_faces(
        self, surface_type: Any, min_area_mm2: Any, limit: Any, component: Any = None
    ) -> AdapterResult[dict]:
        self.calls.append(
            ("list_faces", (surface_type, min_area_mm2, limit, component))
        )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"returned": 2})

    async def resolve_face_id(self, face_id: str) -> AdapterResult[dict]:
        self.calls.append(("resolve_face_id", (face_id,)))
        return AdapterResult(status=AdapterResultStatus.ERROR, error="gone")


def test_breaker_defines_its_own_passthroughs() -> None:
    assert "list_faces" in vars(CircuitBreakerAdapter)
    assert "resolve_face_id" in vars(CircuitBreakerAdapter)


@pytest.mark.asyncio
async def test_list_faces_is_forwarded_with_its_filters() -> None:
    stub = _FacesStub()

    result = await CircuitBreakerAdapter(adapter=stub).list_faces(
        ["cylinder"], 5.0, 10, "Plate-1"
    )

    assert result.is_success and result.data == {"returned": 2}
    assert stub.calls == [("list_faces", (["cylinder"], 5.0, 10, "Plate-1"))]


@pytest.mark.asyncio
async def test_resolve_errors_do_not_trip_the_breaker() -> None:
    stub = _FacesStub()
    breaker = CircuitBreakerAdapter(adapter=stub)

    for _ in range(8):
        result = await breaker.resolve_face_id("pr1:abc")
        assert result.error == "gone"

    assert len(stub.calls) == 8  # every call reached the adapter
