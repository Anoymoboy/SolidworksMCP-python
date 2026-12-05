"""Design table tools (add-design-tables).

A design table is an Excel sheet inside the part: one column per dimension,
one row per configuration. SOLIDWORKS makes a configuration for each row and
drives its dimensions from the sheet. Every reply reads the table back and
each configuration's values (by activating it). Design tables need Microsoft
Excel installed and licensed. Lengths are millimetres.
"""

from __future__ import annotations

from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import design_tables as _dt
from .input_compat import CompatInput
from .tool_boundary import (
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

_ROWS = (
    'Rows, one per configuration: {"configuration": "Short", "values": [10]}, '
    "one value (mm) per parameter, in the order of parameters"
)


class CreateDesignTableInput(CompatInput):
    """Input schema for a new design table.

    Attributes:
        parameters (list[str]): Dimension full names, one per column.
        rows (list[dict[str, Any]]): One per configuration.
    """

    parameters: list[str] = Field(
        description="Dimension full names, e.g. ['D1@Boss-Extrude1'] "
        "(list_model_dimensions gives them)"
    )
    rows: list[dict[str, Any]] = Field(description=_ROWS)

    def model_post_init(self, __context: Any) -> None:
        self.parameters = _dt.parameter_names(self.parameters)
        self.rows = _dt.design_rows(self.rows, len(self.parameters))


class EditDesignTableInput(CompatInput):
    """Input schema for editing a design table.

    Attributes:
        cells (dict[str, dict[str, float]] | None): New values by row.
        add_rows (list[dict[str, Any]] | None): New configurations.
    """

    cells: dict[str, dict[str, float]] | None = Field(
        default=None,
        description='New values by configuration and parameter, e.g. {"Long": '
        '{"D1@Boss-Extrude1": 40}}',
    )
    add_rows: list[dict[str, Any]] | None = Field(
        default=None, description=f"New configurations. {_ROWS}"
    )

    def model_post_init(self, __context: Any) -> None:
        self.cells = _dt.cell_edits(self.cells) or None
        if not self.cells and not self.add_rows:
            raise ValueError("Give cells to change or add_rows: nothing to edit.")


def _reply(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _values_text(data: dict[str, Any]) -> str:
    return "; ".join(
        f"{config}: " + ", ".join(f"{p.split('@')[0]} {v:g} mm" for p, v in row.items())
        for config, row in (data.get("values") or {}).items()
    )


async def register_design_table_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register the design table tools with FastMCP.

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
    async def create_design_table(input_data: CreateDesignTableInput) -> dict[str, Any]:
        """Make a family of configurations from a design table: one row per variant, one column per dimension.

        Give the dimensions (full names from `list_model_dimensions`) and a
        row per configuration with a value (mm) for each; SOLIDWORKS makes
        the configurations and drives their dimensions from the table. Each
        value is read back in its configuration: check volumes with
        `get_body_mass_properties` after `activate_configuration`. Needs: an
        active part without a design table, and Microsoft Excel. Changes:
        adds the table and its configurations. Returns: `data` with `table`
        (`parameters`, `rows`), `values` (each configuration's dimensions read
        back) and `configurations`.

        Args:
            input_data: `parameters` and `rows` are required.

        Returns:
            dict[str, Any]: The table and the values, read back.
        """
        input_data = normalize_input(input_data, CreateDesignTableInput)
        _supports("create_design_table")
        result = await adapter.create_design_table(
            input_data.parameters, input_data.rows
        )
        require_success(result, "Failed to create the design table")
        return _reply(result, f"Design table made: {_values_text(result.data or {})}")

    @mcp.tool()
    async def read_design_table() -> dict[str, Any]:
        """Read the active part's design table: its parameters and a row per configuration.

        Needs: an active part. Changes: nothing. Returns: `data` with
        `exists` (false when there is no table), `parameters` and `rows`
        (each `configuration` and its `values` as the sheet holds them).
        """
        _supports("read_design_table")
        result = await adapter.read_design_table()
        require_success(result, "Failed to read the design table")
        data = result.data or {}
        if not data.get("exists"):
            return _reply(result, "The part has no design table")
        return _reply(
            result,
            f"Design table: {len(data.get('rows') or [])} row(s) of "
            f"{', '.join(data.get('parameters') or [])}",
        )

    @mcp.tool()
    async def edit_design_table(input_data: EditDesignTableInput) -> dict[str, Any]:
        """Change values in the active part's design table, or add rows (new configurations).

        `cells` changes existing rows; `add_rows` adds configurations. Rows
        are never removed here (delete a configuration with
        `delete_configuration`). Each changed value is read back in its
        configuration. Needs: an active part with a design table, and
        Microsoft Excel. Changes: the table and the configurations' values.
        Returns: `data` with `table`, `values` (the changed configurations,
        read back) and `configurations`.

        Args:
            input_data: `cells` and/or `add_rows`.

        Returns:
            dict[str, Any]: The table and the changed values, read back.
        """
        input_data = normalize_input(input_data, EditDesignTableInput)
        _supports("edit_design_table")
        result = await adapter.edit_design_table(input_data.cells, input_data.add_rows)
        require_success(result, "Failed to edit the design table")
        return _reply(
            result, f"Design table changed: {_values_text(result.data or {})}"
        )

    @mcp.tool()
    async def delete_design_table() -> dict[str, Any]:
        """Delete the active part's design table; its configurations stay with their values.

        Needs: an active part with a design table. Changes: removes the table.
        Returns: `data` with `deleted` and `configurations`.
        """
        _supports("delete_design_table")
        result = await adapter.delete_design_table()
        require_success(result, "Failed to delete the design table")
        names = (result.data or {}).get("configurations") or []
        return _reply(
            result, f"Design table deleted; configurations kept: {', '.join(names)}"
        )

    return 4
