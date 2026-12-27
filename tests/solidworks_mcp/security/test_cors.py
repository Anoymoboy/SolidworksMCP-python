"""Tests for ``solidworks_mcp.security.cors``."""

from __future__ import annotations

from starlette.middleware.cors import CORSMiddleware

from solidworks_mcp.config import SolidWorksMCPConfig
from solidworks_mcp.security.cors import cors_middleware


def test_cors_is_off_unless_enabled_with_an_origin() -> None:
    origin = ["https://a.example"]
    assert cors_middleware(SolidWorksMCPConfig()) == []
    assert cors_middleware(SolidWorksMCPConfig(cors_origins=origin)) == []
    assert cors_middleware(SolidWorksMCPConfig(enable_cors=True)) == []


def test_cors_allows_only_the_configured_origins() -> None:
    for name in ("cors_origins", "allowed_origins"):
        config = SolidWorksMCPConfig(enable_cors=True, **{name: ["https://a.example"]})
        (middleware,) = cors_middleware(config)
        assert middleware.cls is CORSMiddleware
        assert middleware.kwargs["allow_origins"] == ["https://a.example"]
