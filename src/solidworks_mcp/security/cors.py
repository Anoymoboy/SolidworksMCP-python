"""CORS (Cross-Origin Resource Sharing) configuration for remote deployments."""

from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware

from ..config import SolidWorksMCPConfig


def cors_middleware(config: SolidWorksMCPConfig) -> list[Middleware]:
    """The HTTP middleware that lets the configured web origins call the server.

    Args:
        config (SolidWorksMCPConfig): Configuration values for the operation.

    Returns:
        list[Middleware]: Empty unless CORS is on and has origins.
    """
    if not config.enable_cors or not config.cors_origins:
        return []
    return [
        Middleware(
            CORSMiddleware,
            allow_origins=config.cors_origins,
            allow_methods=["GET", "POST", "DELETE"],
            allow_headers=["*"],
            expose_headers=["mcp-session-id"],
        )
    ]
