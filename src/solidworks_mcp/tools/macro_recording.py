"""Macro Recording and Playback tools for SolidWorks MCP Server.

Provides execute_macro, which runs a SolidWorks VBA macro (.swp) file.
"""

from pathlib import Path
from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import SolidWorksAdapter
from .input_compat import CompatInput
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

# Input schemas for macro operations

# ISldWorks::RunMacro2 runs only binary macros; the adapter checks the content.
_RUNNABLE_MACRO_SUFFIXES = frozenset({".swp", ".swb"})


class MacroPlaybackInput(CompatInput):
    """Input schema for macro playback.

    Attributes:
        execution_mode (str | None): The execution mode value.
        execution_parameters (dict[str, Any] | None): The execution parameters value.
        log_execution (bool): The log execution value.
        macro_file (str | None): The macro file value.
        macro_path (str | None): The macro path value.
        parameters (dict[str, Any]): The parameters value.
        pause_between_runs (float): The pause between runs value.
        pause_on_error (bool): The pause on error value.
        proc_name (str): The procedure to call.
        repeat_count (int): The repeat count value.
        target_file (str | None): The target file value.
    """

    macro_path: str | None = Field(
        default=None,
        description=(
            "Path to a binary SolidWorks macro (.swp, or legacy .swb). "
            "VBA source (.vb, .bas, text) cannot be run directly."
        ),
    )
    macro_file: str | None = Field(
        default=None, description="Alternative to macro_path (.swp or .swb)"
    )
    proc_name: str = Field(default="main", description="Procedure to call")
    parameters: dict[str, Any] = Field(
        default_factory=dict, description="Macro parameters"
    )
    target_file: str | None = Field(default=None, description="Target file")
    execution_mode: str | None = Field(default=None, description="Execution mode")
    pause_on_error: bool = Field(default=False, description="Pause on error")
    log_execution: bool = Field(default=False, description="Log execution")
    execution_parameters: dict[str, Any] | None = Field(
        default=None, description="Execution parameters"
    )
    repeat_count: int = Field(default=1, description="Number of times to execute")
    pause_between_runs: float = Field(
        default=0.0, description="Pause between executions in seconds"
    )

    def model_post_init(self, __context: Any) -> None:
        """Reject macro files ``ISldWorks::RunMacro2`` cannot run.

        ``RunMacro2`` only runs binary ``.swp`` (or legacy ``.swb``) macros;
        anything else fails deep inside COM with an opaque error.

        Args:
            __context (Any): The context value.

        Raises:
            ValueError: A macro path is not a ``.swp`` or ``.swb`` file.
        """
        for path in (self.macro_path, self.macro_file):
            if path and Path(path).suffix.lower() not in _RUNNABLE_MACRO_SUFFIXES:
                raise ValueError(
                    f"execute_macro runs only binary SolidWorks macros "
                    f"(.swp or .swb), got {path!r}. VBA source (.vb, .bas or "
                    "text) must be saved as a .swp in the SolidWorks VBA "
                    "editor first."
                )


async def register_macro_recording_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: Any
) -> int:
    """Register macro recording and playback tools with FastMCP.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (Any): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        >>> tool_count = await register_macro_recording_tools(mcp, adapter, config)
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def execute_macro(input_data: MacroPlaybackInput) -> dict[str, Any]:
        """Run a binary SolidWorks macro (.swp, or legacy .swb) in the running SolidWorks, calling its `main` procedure (or `proc_name`) once.

        Use it to run an existing macro file. VBA source (.bas, .vb, plain text, or what
        the `generate_vba_*` tools return) is refused as invalid input before SolidWorks
        sees it. The macro must not wait for the user (no MsgBox or forms), or the call
        hangs. `repeat_count` is not used yet: the macro runs once, although the message
        counts the repeats. Needs: SolidWorks running and the macro file on disk.
        Changes: whatever the macro does; it can't be undone from here. Returns: `data`
        with `macro_path`, `module_name`, `proc_name` and `errors`.

        Args:
            input_data: The macro to run. Give `macro_path` (or `macro_file`);
                `target_file`, `execution_mode` and the logging switches have
                defaults.

        Returns:
            dict[str, Any]: The run's result.
        """
        input_data = normalize_input(input_data, MacroPlaybackInput)
        require_capability(
            adapter,
            "execute_macro",
            "Active adapter does not support execute_macro; "
            f"{input_data.macro_path} was not run, and no features "
            "were created.",
        )
        result = await adapter.execute_macro(input_data.model_dump())
        require_success(result, "Failed to execute macro")
        return {
            "status": "success",
            "message": f"Macro executed {input_data.repeat_count} times successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    tool_count = 1  # Macro recording and management tools
    return tool_count
