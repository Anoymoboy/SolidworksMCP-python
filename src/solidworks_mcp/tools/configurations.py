"""Configuration and equation tools (add-configurations-equations).

A configuration is a variant of the part: its own dimension values (set
them with `set_dimension` and `configurations`). Every reply reads back the
part's `configurations` and the `active` one. Global variables and equations
drive dimensions in every configuration; each change is read back after a
rebuild.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import configurations as _cf
from ..adapters.solidworks import equations as _eq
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


class AddEquationInput(CompatInput):
    """Input schema for adding a global variable or equation.

    Attributes:
        equation (str): The equation in SOLIDWORKS syntax.
    """

    equation: str = Field(
        description="SOLIDWORKS syntax, names in double quotes, lengths in mm: "
        '"Width" = 60 (a global variable) or "D1@Sketch1" = "Width" / 2 (drives '
        "a dimension; list_model_dimensions gives the names)"
    )

    def model_post_init(self, __context: Any) -> None:
        self.equation = _eq.equation_text(self.equation)


class EquationTargetInput(CompatInput):
    """Input schema naming one equation by index or name.

    Attributes:
        index (int | None): The equation's index (list_equations).
        name (str | None): The name it sets, e.g. 'Width' or 'D1@Sketch1'.
    """

    index: int | None = Field(
        default=None, description="The equation's index (list_equations)"
    )
    name: str | None = Field(
        default=None,
        description="The name the equation sets, e.g. 'Width' or 'D1@Sketch1' "
        "(give index or name)",
    )

    def model_post_init(self, __context: Any) -> None:
        self.index, self.name = _eq.check_target(self.index, self.name)


class EditEquationInput(EquationTargetInput):
    """Input schema for replacing an equation's text.

    Attributes:
        equation (str): The new text in SOLIDWORKS syntax.
    """

    equation: str = Field(
        description='The new text, e.g. "Width" = 80 (names in double quotes, mm)'
    )

    def model_post_init(self, __context: Any) -> None:
        super().model_post_init(__context)
        self.equation = _eq.equation_text(self.equation)


def _reply(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _equation_line(data: dict[str, Any]) -> str:
    return f"{data.get('equation')} (value {data.get('value')})"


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

    @mcp.tool()
    async def list_equations() -> dict[str, Any]:
        """List the active part's global variables and equations with their evaluated values.

        Read-only. Needs: an active part. Returns: `data` with `equations` (each
        `index`, `equation` text, `name` it sets, `value` in model units, mm
        for lengths, and `global_variable`) and `count`.
        """
        _supports("list_equations")
        result = await adapter.list_equations()
        require_success(result, context="Failed to list the equations")
        data = result.data or {}
        return _reply(result, f"The part has {data.get('count', 0)} equations")

    @mcp.tool()
    async def add_equation(input_data: AddEquationInput) -> dict[str, Any]:
        """Add a global variable or an equation that drives a dimension, then rebuild.

        Syntax: names in double quotes, lengths in mm, e.g. `"Width" = 60` (a
        global variable) then `"D1@Sketch1" = "Width"` (the sketch dimension
        follows it); `+ - * /` and brackets work. It applies to every
        configuration (a value that differs by configuration: `set_dimension`
        with `configurations`). An unknown name, bad syntax, a circular
        reference or a second equation for the same name is an error and
        adds nothing. Needs: an active part. Changes: adds the equation and
        rebuilds. Returns: `data` with the new entry's `index`, `equation`,
        `name`, `value`, `global_variable`, and every `equations` entry.

        Args:
            input_data: `equation` is required.

        Returns:
            dict[str, Any]: The equation added, read back.
        """
        input_data = normalize_input(input_data, AddEquationInput)
        _supports("add_equation")
        result = await adapter.add_equation(input_data.equation)
        require_success(result, context="Failed to add the equation")
        return _reply(result, f"Added {_equation_line(result.data or {})}")

    @mcp.tool()
    async def edit_equation(input_data: EditEquationInput) -> dict[str, Any]:
        """Replace the text of a global variable or equation (by index or name), then rebuild.

        Use it to change a value that drives the model, e.g. `"Width" = 80`.
        The text is read back: one SOLIDWORKS cannot evaluate is an error and
        the equation stays as it was. Needs: an active part with the
        equation (list_equations). Changes: the equation and every dimension
        it drives. Returns: `data` with the entry read back, `previous` (the
        old text) and every `equations` entry.

        Args:
            input_data: `equation` and one of `index` or `name` are required.

        Returns:
            dict[str, Any]: The equation edited, read back.
        """
        input_data = normalize_input(input_data, EditEquationInput)
        _supports("edit_equation")
        result = await adapter.edit_equation(
            input_data.equation, input_data.index, input_data.name
        )
        require_success(result, context="Failed to edit the equation")
        data = result.data or {}
        return _reply(
            result, f"Changed {data.get('previous')} to {_equation_line(data)}"
        )

    @mcp.tool()
    async def delete_equation(input_data: EquationTargetInput) -> dict[str, Any]:
        """Delete a global variable or equation (by index or name).

        Dimensions it drove keep their last value. A global variable other
        equations use is refused: delete or edit those first. Needs: an active
        part with the equation (list_equations). Changes: removes the
        equation. Returns: `data` with the deleted entry and the `equations`
        left.

        Args:
            input_data: One of `index` or `name` is required.

        Returns:
            dict[str, Any]: The equation deleted and those left.
        """
        input_data = normalize_input(input_data, EquationTargetInput)
        _supports("delete_equation")
        result = await adapter.delete_equation(input_data.index, input_data.name)
        require_success(result, context="Failed to delete the equation")
        data = result.data or {}
        return _reply(
            result,
            f"Deleted {data.get('equation')}; {len(data.get('equations') or [])} "
            "equations left",
        )

    return 7
