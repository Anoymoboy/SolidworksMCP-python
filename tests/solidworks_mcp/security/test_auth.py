"""Tests for ``solidworks_mcp.security.auth``."""

from __future__ import annotations

from types import SimpleNamespace

import pytest

from solidworks_mcp.config import DeploymentMode, SolidWorksMCPConfig
from solidworks_mcp.exceptions import ConfigurationError
from solidworks_mcp.security import setup_security
from solidworks_mcp.security.auth import (
    ApiKeyVerifier,
    configured_api_keys,
    setup_authentication,
    validate_api_key,
)
from solidworks_mcp.security.rate_limiting import RateLimitMiddleware

KEY = "first-key-0123456789"
OTHER = "second-key-0123456789"


class _Mcp(SimpleNamespace):
    """The parts of FastMCP the security set-up touches."""

    def __init__(self) -> None:
        super().__init__(auth=None, middleware=[])

    def add_middleware(self, middleware: object) -> None:
        self.middleware.append(middleware)


def _remote(**settings: object) -> SolidWorksMCPConfig:
    return SolidWorksMCPConfig(deployment_mode=DeploymentMode.REMOTE, **settings)


def test_validate_api_key() -> None:
    assert validate_api_key("k", "k") is True
    assert validate_api_key("", "k") is False
    assert validate_api_key("k", "") is False
    assert validate_api_key("k\u00e9", "k") is False  # no TypeError


def test_configured_keys_come_from_both_settings() -> None:
    config = _remote(api_key=f" {KEY} ", api_keys=[OTHER, "  "])
    assert configured_api_keys(config) == [KEY, OTHER]


@pytest.mark.asyncio
async def test_only_a_configured_key_is_accepted() -> None:
    verifier = ApiKeyVerifier([KEY, OTHER])

    first = await verifier.verify_token(KEY)
    second = await verifier.verify_token(OTHER)

    assert first is not None and first.client_id == "api-key-1"
    assert second is not None and second.client_id == "api-key-2"
    for wrong in ("", "nope", KEY[:-1], KEY + "x", KEY.upper()):
        assert await verifier.verify_token(wrong) is None


@pytest.mark.parametrize("mode", [DeploymentMode.REMOTE, DeploymentMode.HYBRID])
@pytest.mark.parametrize("host", ["127.0.0.1", "0.0.0.0"])
def test_http_without_a_key_is_refused(mode, host) -> None:
    """Also on localhost: any program there could otherwise run macros."""
    config = SolidWorksMCPConfig(deployment_mode=mode, host=host)
    mcp = _Mcp()

    with pytest.raises(ConfigurationError) as info:
        setup_authentication(mcp, config)

    assert f"in {mode.value} mode without an API key" in str(info.value)
    assert "Set SOLIDWORKS_MCP_API_KEY" in str(info.value)
    assert mcp.auth is None


@pytest.mark.parametrize(
    "settings",
    [
        {"api_key": "fifteen-letters"},
        {"api_key": KEY, "api_keys": ["short"]},
        {"api_key": "sixteen-letters\u00e9"},
    ],
)
def test_a_weak_key_is_refused_without_repeating_it(settings) -> None:
    with pytest.raises(ConfigurationError, match="too short") as info:
        setup_authentication(_Mcp(), _remote(**settings))

    assert "fifteen-letters" not in str(info.value)


@pytest.mark.asyncio
async def test_remote_mode_gets_the_key_check_and_the_rate_limit() -> None:
    mcp = _Mcp()
    await setup_security(mcp, _remote(api_key=KEY))
    assert isinstance(mcp.auth, ApiKeyVerifier)
    assert [type(m) for m in mcp.middleware] == [RateLimitMiddleware]

    mcp = _Mcp()
    await setup_security(mcp, _remote(api_key=KEY, enable_rate_limiting=False))
    assert mcp.auth is not None and mcp.middleware == []


@pytest.mark.asyncio
async def test_local_mode_needs_no_key() -> None:
    mcp = _Mcp()
    await setup_security(mcp, SolidWorksMCPConfig())
    assert mcp.auth is None and mcp.middleware == []
