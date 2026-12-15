"""Configuration and equation tools (add-configurations-equations).

A configuration is a variant of the part or assembly: its own dimension values (set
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
from ..adapters.solidworks import display_states as _ds
from ..adapters.solidworks import equations as _eq
from ..adapters.solidworks import poses as _ps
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
        derived (bool): Make it a child of the configuration copied.
        comment (str | None): A comment stored on the configuration.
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
    derived: bool = Field(
        default=False,
        description="Make it a derived configuration: a child of the one copied, "
        "shown under it in the ConfigurationManager",
    )
    comment: str | None = Field(
        default=None, description="A comment stored on the configuration"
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


class DisplayStateNameInput(CompatInput):
    """Input schema naming one display state.

    Attributes:
        name (str): The display state's name.
    """

    name: str = Field(description="The display state's name (list_display_states)")

    def model_post_init(self, __context: Any) -> None:
        self.name = _ds.state_name(self.name)


class RenameDisplayStateInput(DisplayStateNameInput):
    """Input schema for renaming a display state.

    Attributes:
        new_name (str): The new name.
    """

    new_name: str = Field(description="The display state's new name")

    def model_post_init(self, __context: Any) -> None:
        super().model_post_init(__context)
        self.new_name = _ds.state_name(self.new_name, "new_name")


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


class LinkEquationFileInput(CompatInput):
    """Input schema for linking equations to an external file.

    Attributes:
        file_path (str | None): The ``.txt`` file of equations.
        link (bool): Link (and read the file), or unlink.
    """

    file_path: str | None = Field(
        default=None,
        description='A .txt file of equations, one per line ("Depth"= 30); '
        "required to link",
    )
    link: bool = Field(
        default=True,
        description="Link and read the file; false unlinks (the equations stay)",
    )

    def model_post_init(self, __context: Any) -> None:
        self.file_path = _eq.equation_file_request(self.file_path, self.link)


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


class VerifyPosesInput(CompatInput):
    """Input schema for checking an assembly's saved poses.

    Attributes:
        tolerance_mm (float | None): How far an origin may move and match.
    """

    tolerance_mm: float | None = Field(
        default=None,
        description="How far (mm) a component may sit from its saved place and "
        "still match; default 0.01",
    )

    def model_post_init(self, __context: Any) -> None:
        self.tolerance_mm = _ps.tolerance_request(self.tolerance_mm)


def _reply(result: AdapterResult[Any], message: str) -> dict[str, Any]:
    return {
        "status": "success",
        "message": message,
        "data": result.data,
        "execution_time": result.execution_time,
    }


def _states(data: dict[str, Any]) -> str:
    return (
        f"display states of {data.get('configuration')}: "
        f"{', '.join(data.get('display_states') or [])}; active {data.get('active')}"
    )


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
        """Add a configuration (a variant such as a long and a short version) to the active part or assembly.

        The new configuration is a copy of the active one (or `copy_from`) with
        the same dimension values; then change a size in it alone with
        `set_dimension` and `configurations` (parts). An assembly's
        configurations each keep their own exploded views. `derived` makes it
        a child of that configuration. It is left active unless `activate` is
        off. A name that exists is refused. Needs: an active part or
        assembly. Changes: adds a
        configuration. Returns: `data` with `name`, `copied_from`,
        `description`, `parent`, `comment`, `configurations` and `active`,
        read back.

        Args:
            input_data: `name` is required; `copy_from` (the active one),
                `description`, `activate` (on), `derived` (off) and
                `comment` are optional.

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
            input_data.derived,
            input_data.comment,
        )
        require_success(result, context="Failed to add the configuration")
        data = result.data or {}
        kind = "a child" if data.get("parent") else "a copy"
        return _reply(
            result,
            f"Added configuration {data.get('name')}, {kind} of "
            f"{data.get('copied_from')}: {_listing(data)}",
        )

    @mcp.tool()
    async def activate_configuration(
        input_data: ConfigurationNameInput,
    ) -> dict[str, Any]:
        """Make a configuration of the active part or assembly the active one (the model rebuilds with its values).

        Tools that read or change the model work on the active configuration.
        Needs: an active part or assembly. Changes: the active configuration. Returns:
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
    async def verify_configuration_poses(
        input_data: VerifyPosesInput | None = None,
    ) -> dict[str, Any]:
        """Save, close and reopen the active assembly, then check every configuration comes back in the pose it was saved in.

        Use it after giving configurations their own poses (`edit_mate` with
        `configurations`, or `set_component_transform` while a configuration
        is active): a pose that only looked right before saving is not proof.
        Each configuration's component placements are read before saving and
        after reopening and compared. Needs: an assembly saved at least once.
        Changes: saves the assembly; it is reopened, with the configuration
        that was active active again. Returns: `data` with `file`,
        `configurations`, `reopened_in`, `poses` (each configuration's
        component `origin_mm` and `rotation_deg` after reopening), `changed`
        (per configuration, the components that moved, saved against
        reopened) and `all_match`.

        Args:
            input_data: optional `tolerance_mm` (default 0.01).

        Returns:
            dict[str, Any]: Each configuration's pose after reopening.
        """
        input_data = normalize_input(input_data or {}, VerifyPosesInput)
        _supports("verify_configuration_poses")
        result = await adapter.verify_configuration_poses(input_data.tolerance_mm)
        require_success(result, context="Failed to check the saved poses")
        return _reply(result, _ps.summary(result.data or {}))

    @mcp.tool()
    async def delete_configuration(
        input_data: ConfigurationNameInput,
    ) -> dict[str, Any]:
        """Delete a configuration of the active part or assembly (not the active one, never the last).

        Activate another configuration first to delete the active one. Needs:
        an active part or assembly. Changes: removes the configuration and its values.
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

    @mcp.tool()
    async def link_equation_file(input_data: LinkEquationFileInput) -> dict[str, Any]:
        """Link the active part's equations to an external .txt file (one equation per line), or unlink them.

        Linking brings in the file's equations and takes its values, so several
        parts can share one set of sizes; call it again after the file changes
        to read it again. A linked part also reads the file when it opens
        (rebuild_model then moves the dimensions). An equation added with
        add_equation while linked is not written to the file. Needs: an active
        part. Changes: the part's equations and the dimensions they drive.
        Returns: `data` with `file`, `linked`, `from_file` (the names the file
        sets), `not_taken` (names the part did not take: unknown dimension or
        bad syntax), `equations` and `count`.

        Args:
            input_data: `file_path` to link; `link: false` to unlink.

        Returns:
            dict[str, Any]: The equations after linking.
        """
        input_data = normalize_input(input_data, LinkEquationFileInput)
        _supports("link_equation_file")
        result = await adapter.link_equation_file(input_data.file_path, input_data.link)
        require_success(result, context="Failed to link the equation file")
        data = result.data or {}
        if not data.get("linked"):
            message = f"Unlinked the equations from {data.get('file') or 'no file'}"
        else:
            message = (
                f"Linked the equations to {data.get('file')}: "
                f"{len(data.get('from_file') or [])} from the file, "
                f"{data.get('count')} in the part"
            )
            if data.get("not_taken"):
                message += f"; not taken: {', '.join(data['not_taken'])}"
        return _reply(result, message)

    @mcp.tool()
    async def list_display_states() -> dict[str, Any]:
        """List the display states of the active configuration (colours, hidden parts and display modes kept by name).

        A display state remembers how the model looks (appearance, hidden or
        shown components, display mode) apart from its geometry; several
        can share one configuration. The active one is listed first. Needs:
        an active part or assembly. Read-only. Returns: `data` with
        `configuration`, `display_states` and `active`.
        """
        _supports("list_display_states")
        result = await adapter.list_display_states()
        require_success(result, context="Failed to list the display states")
        return _reply(result, f"The {_states(result.data or {})}")

    @mcp.tool()
    async def add_display_state(input_data: DisplayStateNameInput) -> dict[str, Any]:
        """Add a display state to the active configuration; it becomes the active one.

        Change colours or hide components after adding it, and switch back
        with `apply_display_state`. A name that exists is refused. Needs: an
        active part or assembly. Changes: adds a display state. Returns:
        `data` with `name`, `configuration`, `display_states` and `active`,
        read back.

        Args:
            input_data: `name` is required.

        Returns:
            dict[str, Any]: The display states now.
        """
        input_data = normalize_input(input_data, DisplayStateNameInput)
        _supports("add_display_state")
        result = await adapter.add_display_state(input_data.name)
        require_success(result, context="Failed to add the display state")
        data = result.data or {}
        return _reply(result, f"Added {data.get('name')}: {_states(data)}")

    @mcp.tool()
    async def rename_display_state(
        input_data: RenameDisplayStateInput,
    ) -> dict[str, Any]:
        """Rename a display state of the active configuration.

        A new name another display state has is refused. Needs: an active
        part or assembly. Changes: the display state's name. Returns: `data`
        with `name`, `previous_name`, `configuration`, `display_states` and
        `active`, read back.

        Args:
            input_data: `name` and `new_name` are required.

        Returns:
            dict[str, Any]: The display states now.
        """
        input_data = normalize_input(input_data, RenameDisplayStateInput)
        _supports("rename_display_state")
        result = await adapter.rename_display_state(
            input_data.name, input_data.new_name
        )
        require_success(result, context="Failed to rename the display state")
        data = result.data or {}
        return _reply(
            result,
            f"Renamed {data.get('previous_name')} to {data.get('name')}: "
            f"{_states(data)}",
        )

    @mcp.tool()
    async def apply_display_state(
        input_data: DisplayStateNameInput,
    ) -> dict[str, Any]:
        """Make a display state of the active configuration the active one (the model shows its colours and visibility).

        Needs: an active part or assembly. Changes: the active display
        state, not the geometry. Returns: `data` with `name`, `previous`,
        `configuration`, `display_states` and `active`, read back.

        Args:
            input_data: `name` is required.

        Returns:
            dict[str, Any]: The display states now.
        """
        input_data = normalize_input(input_data, DisplayStateNameInput)
        _supports("apply_display_state")
        result = await adapter.apply_display_state(input_data.name)
        require_success(result, context="Failed to apply the display state")
        data = result.data or {}
        return _reply(
            result,
            f"Applied {data.get('name')} (was {data.get('previous')}): {_states(data)}",
        )

    return 13
