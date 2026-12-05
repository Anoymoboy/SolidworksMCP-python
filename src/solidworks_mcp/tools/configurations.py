"""Configuration tools: add, activate and delete configurations (add-configurations-equations).

A configuration is a variant of the part: its own dimension values (set
them with `set_dimension` and `configurations`). Every reply reads back the
part's `configurations` and the `active` one.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import configurations as _cf
from .input_compat import CompatInput
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)


class AddConfigurationInput(CompatInput):
    """Input schema for adding a configuration.

    Attributes:
        name (str): The new configuration's name.
        copy_from (str | None): The configuration to copy.
        description (str | None): A description.
        activate (bool): Leave the new configuration active.
    """

    name: str = Field(description="The new configuration's name, e.g. 'Long'")
    copy_from: str | None = Field(
        default=None,
        description="The configuration to copy (its dimension values); the active "
        "one when omitted",
    )
    description: str | None = Field(
        default=None, description="A description shown in the ConfigurationManager"
    )
    activate: bool = Field(
        default=True,
        description="Leave the new configuration active; off: the one active "
        "before stays active",
    )

    def model_post_init(self, __context: Any) -> None:
        self.name = _cf.config_name(self.name)
        if self.copy_from is not None:
            self.copy_from = _cf.config_name(self.copy_from, "copy_from")


class ConfigurationNameInput(CompatInput):
    """Input schema naming one configuration.

    Attributes:
        name (str): The configuration's name.
    """

    name: str = Field(description="The configuration's name (list_configurations)")

    def model_post_init(self, __context: Any) -> None:
        self.name = _cf.config_name(self.name)


def _reply(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _listing(data: dict[str, Any]) -> str:
    return f"configurations {', '.join(data.get('configurations') or [])}; active {data.get('active')}"


async def register_configuration_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register the configuration tools with FastMCP.

    Args:
        mcp (FastMCP): The MCP server.
        adapter (SolidWorksAdapter): Adapter used by every tool.
        config (dict[str, Any]): Server configuration (unused).

    Returns:
        int: Number of tools registered.
    """
    mcp = with_tool_boundary(mcp)

    def _supports(method: str) -> None:
        require_capability(
            adapter,
            method,
            f"The active adapter does not support {method}; nothing was done.",
        )

    @mcp.tool()
    async def add_configuration(input_data: AddConfigurationInput) -> dict[str, Any]:
        """Add a configuration (a variant such as a long and a short version) to the active part.

        The new configuration is a copy of the active one (or `copy_from`) with
        the same dimension values; then change a size in it alone with
        `set_dimension` and `configurations`. It is left active unless
        `activate` is off. A name that exists is refused. Needs: an active
        part. Changes: adds a configuration. Returns: `data` with `name`,
        `copied_from`, `description`, `configurations` and `active`, read back.

        Args:
            input_data: `name` is required; `copy_from` (the active one),
                `description` and `activate` (on) are optional.

        Returns:
            dict[str, Any]: The configuration added.
        """
        input_data = normalize_input(input_data, AddConfigurationInput)
        _supports("add_configuration")
        result = await adapter.add_configuration(
            input_data.name,
            input_data.copy_from,
            input_data.description,
            input_data.activate,
        )
        require_success(result, context="Failed to add the configuration")
        data = result.data or {}
        return _reply(
            result,
            f"Added configuration {data.get('name')}, a copy of "
            f"{data.get('copied_from')}: {_listing(data)}",
        )

    @mcp.tool()
    async def activate_configuration(
        input_data: ConfigurationNameInput,
    ) -> dict[str, Any]:
        """Make a configuration of the active part the active one (the part rebuilds with its values).

        Tools that read or change the model work on the active configuration.
        Needs: an active part. Changes: the active configuration. Returns:
        `data` with `name`, `previous`, `configurations` and `active`, read
        back.

        Args:
            input_data: `name` is required.

        Returns:
            dict[str, Any]: The configuration now active.
        """
        input_data = normalize_input(input_data, ConfigurationNameInput)
        _supports("activate_configuration")
        result = await adapter.activate_configuration(input_data.name)
        require_success(result, context="Failed to activate the configuration")
        data = result.data or {}
        return _reply(
            result,
            f"Activated {data.get('name')} (was {data.get('previous')}): "
            f"{_listing(data)}",
        )

    @mcp.tool()
    async def delete_configuration(
        input_data: ConfigurationNameInput,
    ) -> dict[str, Any]:
        """Delete a configuration of the active part (not the active one, never the last).

        Activate another configuration first to delete the active one. Needs:
        an active part. Changes: removes the configuration and its values.
        Returns: `data` with `name`, `configurations` and `active`, read back.

        Args:
            input_data: `name` is required.

        Returns:
            dict[str, Any]: The configurations left.
        """
        input_data = normalize_input(input_data, ConfigurationNameInput)
        _supports("delete_configuration")
        result = await adapter.delete_configuration(input_data.name)
        require_success(result, context="Failed to delete the configuration")
        data = result.data or {}
        return _reply(
            result, f"Deleted configuration {data.get('name')}: {_listing(data)}"
        )

    return 3
