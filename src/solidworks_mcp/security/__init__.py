"""Security for the HTTP transport (remote and hybrid mode).

Local mode talks to the one client that started the server over stdio, so
nothing is checked there. Over HTTP every request needs an API key.
"""

from typing import Any

from ..config import DeploymentMode, SolidWorksMCPConfig
from .auth import setup_authentication, validate_api_key
from .cors import cors_middleware
from .rate_limiting import setup_rate_limiting


async def setup_security(mcp: Any, config: SolidWorksMCPConfig) -> None:
    """Require an API key, and limit the call rate, when serving HTTP.

    Args:
        mcp (Any): The mcp value.
        config (SolidWorksMCPConfig): Configuration values for the operation.

    Returns:
        None: None.

    Raises:
        ConfigurationError: Remote or hybrid mode without a usable API key.
    """
    if config.deployment_mode == DeploymentMode.LOCAL:
        return

    setup_authentication(mcp, config)
    if config.enable_rate_limiting:
        setup_rate_limiting(mcp, config)


__all__ = [
    "setup_security",
    "setup_authentication",
    "validate_api_key",
    "cors_middleware",
    "setup_rate_limiting",
]
