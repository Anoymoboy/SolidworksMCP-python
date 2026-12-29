"""``IntelligentRouter`` unit behaviour (the runtime-feature tests cover the rest)."""

from __future__ import annotations

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.complexity_analyzer import ComplexityAnalyzer
from solidworks_mcp.adapters.intelligent_router import IntelligentRouter
from solidworks_mcp.cache.response_cache import CachePolicy, ResponseCache
from solidworks_mcp.config import AdapterType, SolidWorksMCPConfig
from solidworks_mcp.server import SolidWorksMCPServer


@pytest.mark.asyncio
async def test_an_exception_becomes_an_error_result() -> None:
    router = IntelligentRouter(
        analyzer=ComplexityAnalyzer(), cache=ResponseCache(CachePolicy(enabled=False))
    )

    async def _raises(payload: object) -> None:
        raise RuntimeError("COM went away")

    result, route = await router.execute(
        operation="create_extrusion",
        payload={},
        call_args=({},),
        call_kwargs={},
        com_operation=_raises,
        vba_operation=None,
    )

    assert result.is_error and "COM went away" in str(result.error)
    assert route.route == "com-error"


def test_interference_is_not_cached() -> None:
    """Interference changes as parts are mated; a cached answer went stale (#209)."""
    router = IntelligentRouter(
        analyzer=ComplexityAnalyzer(), cache=ResponseCache(CachePolicy(enabled=True))
    )

    assert "check_interference" not in router._cacheable_operations


def test_only_static_look_ups_are_cached() -> None:
    """Nothing that reads the open document or a file may be answered from cache."""
    router = IntelligentRouter(
        analyzer=ComplexityAnalyzer(), cache=ResponseCache(CachePolicy(enabled=True))
    )

    assert router._cacheable_operations == {"discover_solidworks_docs"}


@pytest.mark.asyncio
async def test_a_new_material_is_read_after_it_is_set() -> None:
    """The default server answered with the previous material for 60 s."""
    server = SolidWorksMCPServer(
        SolidWorksMCPConfig(adapter_type=AdapterType.MOCK, mock_solidworks=True)
    )
    await server.setup()
    adapter = server.adapter
    assert server.config.enable_response_cache and server._router is not None
    await adapter.connect()
    await adapter.create_part()

    names = []
    for material in ("AISI 304", "6061-T6 (SS)"):
        assert (await adapter.set_material(material)).is_success
        names.append((await adapter.get_material_properties()).data["material"])

    assert names == ["AISI 304", "6061-T6 (SS)"]


@pytest.mark.asyncio
async def test_a_document_conflict_is_not_retried_through_vba() -> None:
    """The macro would run on the active document, the very one refused."""
    router = IntelligentRouter(
        analyzer=ComplexityAnalyzer(), cache=ResponseCache(CachePolicy(enabled=False))
    )
    ran = []

    async def _com(_payload: object) -> AdapterResult:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Document conflict: ...",
            metadata={"document_conflict": {}},
        )

    async def _vba(_payload: object) -> AdapterResult:
        ran.append(1)
        return AdapterResult(status=AdapterResultStatus.SUCCESS)

    result, route = await router.execute(
        operation="get_dimension",
        payload={},
        call_args=({},),
        call_kwargs={},
        com_operation=_com,
        vba_operation=_vba,
    )

    assert result.is_error and not ran
    assert route.route == "com-error"
