"""Tests for ``solidworks_mcp.security.rate_limiting``."""

from __future__ import annotations

import time
from types import SimpleNamespace

import pytest
from fastmcp import Client, FastMCP

from solidworks_mcp.security import rate_limiting as rl_mod


def test_rate_limiter_window(monkeypatch):
    """The limiter counts per client inside a sliding window."""
    rl = rl_mod.RateLimiter(max_requests=2, time_window=5)

    # Fill limit
    assert rl.is_allowed("c1") is True
    assert rl.is_allowed("c1") is True
    assert rl.is_allowed("c1") is False
    assert rl.is_allowed("c2") is True

    # Advance time by replacing time.time to force expiry of old requests
    base = time.time()
    monkeypatch.setattr(rl_mod.time, "time", lambda: base + 10)
    assert rl.is_allowed("c1") is True


@pytest.mark.asyncio
async def test_calls_over_the_limit_do_not_run(monkeypatch) -> None:
    """Counted per authenticated key; a client_id argument changes nothing."""
    mcp = FastMCP("t")
    ran: list[str] = []

    @mcp.tool()
    async def build(client_id: str) -> dict[str, str]:
        ran.append(client_id)
        return {"status": "success"}

    rl_mod.setup_rate_limiting(mcp, SimpleNamespace(rate_limit_per_minute=2))
    token = SimpleNamespace(client_id="api-key-1")
    monkeypatch.setattr(rl_mod, "get_access_token", lambda: token)

    async with Client(mcp) as client:
        for name in ("a", "b", "c"):
            result = await client.call_tool(
                "build", {"client_id": name}, raise_on_error=False
            )
        token.client_id = "api-key-2"
        other = await client.call_tool("build", {"client_id": "d"})

    assert ran == ["a", "b", "d"]
    assert result.is_error
    assert result.structured_content["error_type"] == "rate_limited"
    assert "The tool did not run" in result.structured_content["message"]
    assert "RATE_LIMIT_PER_MINUTE" in result.structured_content["hint"]
    assert other.structured_content == {"status": "success"}
