"""Every adapter method a tool calls must reach SolidWorks through the wrappers.

The server wraps the SolidWorks adapter in ``CircuitBreakerAdapter`` (and
optionally ``ConnectionPoolAdapter``). A method the real adapter has but a
wrapper lacks fails on every live call while the unit tests, which call the
mock directly, still pass: ``pack_and_go_assembly`` was in that state until
2026-12-15. This test reads every ``adapter.<name>(`` call in the tool
modules and checks both wrappers have each method the real adapter has.
"""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.circuit_breaker import CircuitBreakerAdapter
from solidworks_mcp.adapters.connection_pool import ConnectionPoolAdapter
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

TOOLS = Path(__file__).resolve().parents[2] / "src" / "solidworks_mcp" / "tools"


def _called_by_tools() -> set[str]:
    text = "\n".join(p.read_text(encoding="utf-8") for p in TOOLS.glob("*.py"))
    return set(re.findall(r"\badapter\.([a-z_][a-z_0-9]*)\(", text))


def test_the_scan_finds_tool_calls() -> None:
    called = _called_by_tools()
    assert {"create_part", "pack_and_go_assembly", "export_image"} <= called


@pytest.mark.parametrize("wrapper", [CircuitBreakerAdapter, ConnectionPoolAdapter])
def test_wrappers_have_every_method_tools_call(wrapper: type) -> None:
    missing = sorted(
        name
        for name in _called_by_tools()
        if hasattr(PyWin32Adapter, name) and not hasattr(wrapper, name)
    )
    assert missing == [], (
        f"{wrapper.__name__} lacks {missing}: the tools call them and the real "
        "adapter has them, so they fail on every live call. Add a forwarding "
        "method."
    )


class _Recorder:
    def __init__(self) -> None:
        self.calls: list[tuple[str, tuple[Any, ...]]] = []

    async def connect(self) -> None:
        return None

    async def disconnect(self) -> None:
        return None

    async def pack_and_go_assembly(self, source_path: str, target_dir: str) -> Any:
        self.calls.append(("pack_and_go_assembly", (source_path, target_dir)))
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data={"ok": True})


@pytest.mark.asyncio
async def test_pack_and_go_goes_through_both_wrappers() -> None:
    inner = _Recorder()
    breaker = CircuitBreakerAdapter(inner)
    pool = ConnectionPoolAdapter(adapter_factory=lambda: inner, pool_size=1)

    through_breaker = await breaker.pack_and_go_assembly("C:/a.SLDASM", "C:/out")
    through_pool = await pool.pack_and_go_assembly("C:/a.SLDASM", "C:/out")

    assert through_breaker.is_success and through_pool.is_success
    assert inner.calls == [("pack_and_go_assembly", ("C:/a.SLDASM", "C:/out"))] * 2
