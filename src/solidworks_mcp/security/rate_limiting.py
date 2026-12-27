"""Rate limiting for API endpoints."""

import time
from collections import defaultdict
from typing import Any

from fastmcp.server.dependencies import get_access_token
from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.tool import ToolResult

from ..config import SolidWorksMCPConfig
from ..tools.error_classifier import ErrorClassifier
from ..tools.tool_boundary import error_payload


class RateLimiter:
    """Simple in-memory rate limiter.

    Args:
        max_requests (int): The max requests value.
        time_window (int): The time window value. Defaults to 60.

    Attributes:
        max_requests (Any): The max requests value.
        time_window (Any): The time window value.
    """

    def __init__(self, max_requests: int, time_window: int = 60):
        """Initialize the rate limiter.

        Args:
            max_requests (int): The max requests value.
            time_window (int): The time window value. Defaults to 60.
        """
        self.max_requests = max_requests
        self.time_window = time_window
        self.requests: dict[str, list[float]] = defaultdict(list)

    def is_allowed(self, client_id: str) -> bool:
        """Check if client is within rate limits.

        Args:
            client_id (str): The client id value.

        Returns:
            bool: True if allowed, otherwise False.
        """
        now = time.time()
        window_start = now - self.time_window

        # Remove old requests
        self.requests[client_id] = [
            req_time for req_time in self.requests[client_id] if req_time > window_start
        ]

        # Check if under limit
        if len(self.requests[client_id]) < self.max_requests:
            self.requests[client_id].append(now)
            return True

        return False


class RateLimitMiddleware(Middleware):
    """Refuse tool calls beyond the limit, counted per API key.

    The client is the one the transport authenticated, never a name taken
    from the call's arguments, which the caller could change at will.
    """

    def __init__(self, limiter: RateLimiter) -> None:
        """Keep the limiter.

        Args:
            limiter (RateLimiter): Counts the calls.
        """
        self._limiter = limiter

    async def on_call_tool(
        self,
        context: MiddlewareContext[Any],
        call_next: CallNext[Any, ToolResult],
    ) -> ToolResult:
        """Run the tool, or answer with the uniform error payload.

        Args:
            context: The call.
            call_next: The rest of the chain.

        Returns:
            ToolResult: The tool's result, or a ``rate_limited`` error.
        """
        token = get_access_token()
        if self._limiter.is_allowed(token.client_id if token else "anonymous"):
            return await call_next(context)
        message = (
            f"Rate limit reached: more than {self._limiter.max_requests} tool "
            "calls in a minute. The tool did not run."
        )
        return ToolResult(
            structured_content=error_payload(
                message, ErrorClassifier().classify(message), 0.0
            ),
            is_error=True,
        )


def setup_rate_limiting(mcp: Any, config: SolidWorksMCPConfig) -> None:
    """Limit the tool calls each HTTP client makes per minute.

    Args:
        mcp (Any): The mcp value.
        config (SolidWorksMCPConfig): Configuration values for the operation.

    Returns:
        None: None.
    """
    limiter = RateLimiter(max_requests=config.rate_limit_per_minute, time_window=60)
    mcp.add_middleware(RateLimitMiddleware(limiter))
