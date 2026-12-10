"""Mark a tool's error payload as an MCP tool error (``isError: true``).

Every tool returns a dict through one error boundary (``tool_boundary``): on
failure it carries ``status: "error"``, ``message``, ``error_type`` and
``hint``. Returned as is, the MCP result said ``isError: false``, so a client
that reads only that flag took a failure for a success (seen in two
robot-arm builds driven through Codex). This middleware keeps the payload and
sets the flag. Tools still return plain dicts, so callers inside the server
and the tests are unchanged.
"""

from __future__ import annotations

from typing import Any

from fastmcp.server.middleware import CallNext, Middleware, MiddlewareContext
from fastmcp.tools.tool import ToolResult


def is_error_payload(payload: Any) -> bool:
    """Whether a tool's structured result is an error payload."""
    return isinstance(payload, dict) and payload.get("status") == "error"


class ErrorFlagMiddleware(Middleware):
    """Set ``isError`` on tool results whose payload has ``status: "error"``."""

    async def on_call_tool(
        self,
        context: MiddlewareContext[Any],
        call_next: CallNext[Any, ToolResult],
    ) -> ToolResult:
        """Run the tool; flag its result when the payload is an error.

        Args:
            context: The call.
            call_next: The rest of the chain.

        Returns:
            ToolResult: The tool's result, flagged as an error when it is one.
        """
        result = await call_next(context)
        if result.is_error or not is_error_payload(result.structured_content):
            return result
        return ToolResult(
            content=result.content,
            structured_content=result.structured_content,
            meta=result.meta,
            is_error=True,
        )
