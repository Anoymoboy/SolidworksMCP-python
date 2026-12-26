"""API key check for the HTTP transport."""

import secrets
from typing import Any

from fastmcp.server.auth import AccessToken, TokenVerifier

from ..config import SolidWorksMCPConfig
from ..exceptions import ConfigurationError

#: Shortest key accepted. A key guards every tool, macros and file writes included.
MIN_KEY_LENGTH = 16

_HOW_TO_SET_A_KEY = (
    f"Set SOLIDWORKS_MCP_API_KEY to a random key of at least {MIN_KEY_LENGTH} "
    "characters (letters, digits, - and _), for example the output of: python -c "
    '"import secrets; print(secrets.token_urlsafe(32))". Clients send it as the '
    "header Authorization: Bearer <key>."
)


class ApiKeyVerifier(TokenVerifier):
    """Accept a bearer token that equals one of the configured API keys."""

    def __init__(self, keys: list[str]) -> None:
        """Keep the accepted keys.

        Args:
            keys (list[str]): The accepted keys.
        """
        super().__init__()
        self._keys = keys

    async def verify_token(self, token: str) -> AccessToken | None:
        """Check a bearer token; FastMCP answers 401 when this returns None.

        Args:
            token (str): The token the client sent.

        Returns:
            AccessToken | None: The access, named after the key's position.
        """
        # Every key is compared, so the time taken does not tell which matched.
        matches = [validate_api_key(token, key) for key in self._keys]
        if not any(matches):
            return None
        client = f"api-key-{matches.index(True) + 1}"
        return AccessToken(token=token, client_id=client, scopes=[])


def configured_api_keys(config: SolidWorksMCPConfig) -> list[str]:
    """The API keys of ``config``: ``api_key`` first, then ``api_keys``.

    Args:
        config (SolidWorksMCPConfig): Configuration values for the operation.

    Returns:
        list[str]: The keys, without surrounding spaces and without blanks.
    """
    keys = [config.api_key.get_secret_value()] if config.api_key else []
    return [key.strip() for key in [*keys, *config.api_keys] if key.strip()]


def setup_authentication(mcp: Any, config: SolidWorksMCPConfig) -> None:
    """Make every HTTP request need one of the configured API keys.

    Args:
        mcp (Any): The mcp value.
        config (SolidWorksMCPConfig): Configuration values for the operation.

    Returns:
        None: None.

    Raises:
        ConfigurationError: No key is configured, or one is too weak.
    """
    keys = configured_api_keys(config)
    if not keys:
        raise ConfigurationError(
            f"The server does not start in {config.deployment_mode.value} mode "
            f"without an API key. {_HOW_TO_SET_A_KEY}"
        )
    if any(len(key) < MIN_KEY_LENGTH or not key.isascii() for key in keys):
        raise ConfigurationError(
            "A configured API key is too short or has characters a header "
            f"cannot carry. {_HOW_TO_SET_A_KEY}"
        )
    mcp.auth = ApiKeyVerifier(keys)


def validate_api_key(provided_key: str, expected_key: str) -> bool:
    """Validate API key using constant-time comparison.

    Args:
        provided_key (str): The provided key value.
        expected_key (str): The expected key value.

    Returns:
        bool: True if validate api key, otherwise False.
    """
    if not provided_key or not expected_key:
        return False

    # As bytes: compare_digest refuses a str with non-ASCII characters.
    return secrets.compare_digest(provided_key.encode(), expected_key.encode())
