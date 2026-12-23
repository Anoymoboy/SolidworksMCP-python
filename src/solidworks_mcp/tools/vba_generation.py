"""VBA Code Generation tools for SolidWorks MCP Server.

Provides tools for generating VBA macros for complex SolidWorks operations, especially
useful for operations with 13+ parameters that exceed COM limits.
"""

import math
import re
from collections.abc import Mapping
from typing import Any

from fastmcp import FastMCP
from pydantic import Field

from ..adapters.base import SolidWorksAdapter
from .input_compat import CompatInput
from .tool_boundary import (
    InvalidInputError,
    require_success,
    with_tool_boundary,
)

# Input schemas for VBA generation


class VBAExtrusionInput(CompatInput):
    """Input schema for generating VBA extrusion code.

    Attributes:
        advanced_options (dict[str, Any] | None): The advanced options value.
        assembly_feature_scope (str | None): The assembly feature scope value.
        auto_select (bool): The auto select value.
        both_directions (bool): The both directions value.
        cap_ends (bool): The cap ends value.
        cap_thickness (float): The cap thickness value.
        custom_properties (dict[str, Any] | None): The custom properties value.
        depth (float): The depth value.
        depth2 (float): The depth2 value.
        direction (str | None): The direction value.
        draft_angle (float): The draft angle value.
        draft_outward (bool): The draft outward value.
        end_condition (str | None): The end condition value.
        end_condition_reference (str | None): The end condition reference value.
        feature_scope (str | bool): The feature scope value.
        merge_result (bool): The merge result value.
        offset_parameters (dict[str, Any] | None): The offset parameters value.
        sketch_name (str | None): The sketch name value.
        start_condition (str | None): The start condition value.
        thin_feature (bool): The thin feature value.
        thin_thickness (float): The thin thickness value.
        thin_thickness1 (float | None): The thin thickness1 value.
        thin_thickness2 (float | None): The thin thickness2 value.
        thin_type (str): The thin type value.
    """

    sketch_name: str | None = Field(default=None, description="Sketch name")
    depth: float = Field(description="Extrusion depth in mm")
    direction: str | None = Field(
        default=None, description="Direction: 'forward' (default) or 'reverse'"
    )
    both_directions: bool = Field(
        default=False, description="Extrude in both directions"
    )
    depth2: float = Field(
        default=0.0,
        description=(
            "Second direction depth in mm if both_directions=True; 0 repeats depth"
        ),
    )
    draft_angle: float = Field(
        default=0.0, description="Draft angle in degrees, in each direction used"
    )
    draft_outward: bool = Field(default=True, description="Draft direction")
    thin_feature: bool = Field(default=False, description="Create thin feature")
    thin_thickness: float = Field(
        default=1.0, description="Thin feature thickness in mm"
    )
    thin_thickness1: float | None = Field(default=None, description="Alias thickness 1")
    thin_thickness2: float | None = Field(
        default=None, description="Second wall thickness in mm, for TwoDirection"
    )
    thin_type: str = Field(
        default="OneDirection",
        description=(
            "Thin feature type: OneDirection, OneDirectionReverse, MidPlane or "
            "TwoDirection"
        ),
    )
    cap_ends: bool = Field(default=False, description="Cap thin feature ends")
    cap_thickness: float = Field(default=1.0, description="Cap thickness in mm")
    merge_result: bool = Field(default=True, description="Merge with existing geometry")
    feature_scope: str | bool = Field(
        default=False,
        description="Affect only the selected bodies (true) or all bodies (false)",
    )
    auto_select: bool = Field(default=True, description="Auto select components")
    assembly_feature_scope: str | None = Field(
        default=None, description="Refused: the macro makes a part feature"
    )
    start_condition: str | None = Field(
        default=None, description="Start condition: only SketchPlane"
    )
    end_condition: str | None = Field(
        default=None,
        description="End condition: Blind (default), ThroughAll, MidPlane or UpToNext",
    )
    end_condition_reference: str | None = Field(
        default=None, description="Refused: up-to conditions are not written"
    )
    offset_parameters: dict[str, Any] | None = Field(
        default=None, description="Refused: start offsets are not written"
    )
    custom_properties: dict[str, Any] | None = Field(
        default=None, description="Refused: use set_custom_property"
    )
    advanced_options: dict[str, Any] | None = Field(
        default=None, description="Refused: give the named fields"
    )


class VBARevolveInput(CompatInput):
    """Input schema for generating VBA revolve code.

    Attributes:
        angle (float | None): The angle value.
        angle2 (float): The angle2 value.
        angle_degrees (float | None): The angle degrees value.
        axis_reference (str | None): The axis reference value.
        both_directions (bool): The both directions value.
        merge_result (bool): The merge result value.
        sketch_name (str | None): The sketch name value.
        thin_feature (bool): The thin feature value.
        thin_thickness (float): The thin thickness value.
    """

    angle: float | None = Field(default=None, description="Revolve angle in degrees")
    angle_degrees: float | None = Field(default=None, description="Angle alias")
    sketch_name: str | None = Field(default=None, description="Sketch name")
    axis_reference: str | None = Field(
        default=None,
        description=(
            "Axis to revolve about: a reference axis ('Axis1') or a sketch line "
            "('Line1@Sketch1'); left out, the sketch's centerline"
        ),
    )
    both_directions: bool = Field(
        default=False, description="Revolve in both directions"
    )
    angle2: float = Field(
        default=0.0,
        description=(
            "Second direction angle in degrees if both_directions=True; 0 repeats angle"
        ),
    )
    thin_feature: bool = Field(default=False, description="Create thin feature")
    thin_thickness: float = Field(
        default=1.0, description="Thin feature thickness in mm"
    )
    merge_result: bool = Field(default=True, description="Merge with existing geometry")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the vbarevolve input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.angle is None:
            self.angle = self.angle_degrees if self.angle_degrees is not None else 360.0


class VBAAssemblyInput(CompatInput):
    """Input schema for generating VBA assembly operations.

    Attributes:
        assembly_file (str | None): The assembly file value.
        component_file (str | None): The component file value.
        component_path (str | None): The component path value.
        insertion_point (list[float]): The insertion point value.
        operation_type (str | None): The operation type value.
        rotation (list[float]): The rotation value.
    """

    operation_type: str | None = Field(
        default=None, description="Assembly operation: only 'insert'"
    )
    component_path: str | None = Field(
        default=None, description="Path to component file"
    )
    assembly_file: str | None = Field(
        default=None,
        description="Assembly the macro opens; left out, it uses the active one",
    )
    component_file: str | None = Field(default=None, description="Component file alias")
    insertion_point: list[float] = Field(
        default=[0, 0, 0],
        description=(
            "Insertion coordinates [x,y,z] in mm, for the centre of the "
            "component's bounding box"
        ),
    )
    rotation: list[float] = Field(
        default=[0, 0, 0],
        description="Refused unless zero: insert_component takes a rotation",
    )


class VBADrawingInput(CompatInput):
    """Input schema for generating VBA drawing operations.

    Attributes:
        advanced_options (dict[str, Any] | None): The advanced options value.
        drawing_file (str | None): The drawing file value.
        model_path (str | None): The model path value.
        operation_type (str | None): The operation type value.
        scale (float): The scale value.
        sheet_format (str | None): The sheet format value.
        view_layout (str | None): The view layout value.
        view_scale (str | None): The view scale value.
    """

    operation_type: str | None = Field(
        default=None,
        description="Drawing operation: only 'view'",
    )
    model_path: str | None = Field(default=None, description="Path to 3D model")
    drawing_file: str | None = Field(
        default=None,
        description="Drawing the macro opens; left out, it uses the active one",
    )
    view_layout: str | None = Field(
        default=None, description="View layout: only 'standard' (front, top, right)"
    )
    view_scale: str | None = Field(
        default=None, description="View scale as a ratio, e.g. '1:2'; wins over scale"
    )
    advanced_options: dict[str, Any] | None = Field(
        default=None, description="Refused: use create_drawing_view"
    )
    sheet_format: str | None = Field(
        default=None,
        description="Refused: the sheet stays as it is; use update_sheet_format",
    )
    scale: float = Field(default=1.0, description="View scale, e.g. 0.5 for 1:2")


class VBABatchInput(CompatInput):
    """Input schema for generating VBA batch operations.

    Attributes:
        exclude_list (list[str] | None): The exclude list value.
        export_format (str | None): The export format value.
        file_pattern (str | None): The file pattern value.
        operation_type (str | None): The operation type value.
        recursive (bool): The recursive value.
        source_directory (str | None): The source directory value.
        source_folder (str | None): The source folder value.
        target_folder (str | None): The target folder value.
    """

    operation_type: str | None = Field(
        default=None, description="Batch operation type: only 'export'"
    )
    file_pattern: str | None = Field(
        default=None, description="File pattern to process (default '*.sldprt')"
    )
    source_folder: str | None = Field(default=None, description="Source folder path")
    target_folder: str | None = Field(default=None, description="Target folder path")
    source_directory: str | None = Field(
        default=None, description="Source directory alias"
    )
    export_format: str | None = Field(
        default=None,
        description="Export format: step (default), iges, stl, parasolid or sat",
    )
    exclude_list: list[str] | None = Field(
        default=None, description="File names to leave out, e.g. ['old.sldprt']"
    )
    recursive: bool = Field(default=True, description="Process subfolders")


# VBA text helpers

#: Characters that end a VBA line, or that no VBA string literal can hold.
_NOT_ONE_LINE = re.compile(r"[\x00-\x1f\x7f-\x9f\u2028\u2029]")
#: VBA reads at most 1023 characters on a line; the rest is for the code around it.
_MAX_STRING = 900
#: ``swDocumentTypes_e`` for the documents a macro opens or needs.
_PART, _ASSEMBLY, _DRAWING = 1, 2, 3
_DOCUMENT_NAMES = {_PART: "part", _ASSEMBLY: "assembly", _DRAWING: "drawing"}
#: ``swEndConditions_e`` for the end conditions that need no reference selected.
_END_CONDITIONS = {
    "Blind": 0,
    "ThroughAll": 1,
    "MidPlane": 6,
    "UpToNext": 11,
}
#: ``swThinWallType_e``.
_THIN_TYPES = {
    "OneDirection": 0,
    "OneDirectionReverse": 1,
    "MidPlane": 2,
    "TwoDirection": 3,
}
#: ``swMateType_e``, as ``add_mate`` uses them.
_MATE_TYPES = {
    "coincident": 0,
    "concentric": 1,
    "perpendicular": 2,
    "parallel": 3,
    "tangent": 4,
    "distance": 5,
    "angle": 6,
}
#: The ``swDimensionType_e`` values that satisfy each requested dimension.
_DIMENSION_TYPES = {
    "linear": (2, 11, 12),
    "radial": (5,),
    "angular": (3,),
    "diameter": (6,),
}
#: File extension of each model format the batch macro writes.
_EXPORT_EXTENSIONS = {
    "step": ".step",
    "stp": ".step",
    "iges": ".igs",
    "igs": ".igs",
    "stl": ".stl",
    "parasolid": ".x_t",
    "x_t": ".x_t",
    "sat": ".sat",
}


def vba_string(value: Any, field: str) -> str:
    """Caller text as a VBA string literal, quotes included.

    A quote inside the text is doubled, so the text can't end the literal and
    become code. Every caller text goes through here, also in comments.

    Args:
        value: The caller's text.
        field: Its input field, for the error message.

    Returns:
        str: The literal, e.g. ``"3/4"" plate"``.

    Raises:
        InvalidInputError: If the text has a line break or another control
            character, or is too long for one VBA line.
    """
    text = str(value)
    if _NOT_ONE_LINE.search(text):
        raise InvalidInputError(
            f"{field}: a line break or control character can't go into a VBA macro"
        )
    literal = '"' + text.replace('"', '""') + '"'
    if len(literal) > _MAX_STRING:
        raise InvalidInputError(
            f"{field}: {len(text)} characters is too long for one line of VBA"
        )
    return literal


def vba_identifier(text: str) -> str:
    """A valid VBA procedure name made from free text.

    A single word can still be a VBA keyword (``Open``): add a word to it.

    Args:
        text: Any text, e.g. ``"3-hole plate, 10mm"``.

    Returns:
        str: ASCII letters, digits and underscores, starting with a letter,
        e.g. ``"Macro_3_hole_plate_10mm"``.
    """
    name = re.sub(r"[^A-Za-z0-9_]+", "_", text).strip("_")[:200]
    return name if name[:1].isalpha() else f"Macro_{name}"


def _number(value: Any, field: str) -> float:
    """``value`` as a finite number, so no other text reaches the macro."""
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise InvalidInputError(f"{field}: {value!r} is not a number") from None
    if not math.isfinite(number):
        raise InvalidInputError(f"{field}: {value!r} is not a finite number")
    return number


def _choice(value: Any, options: Mapping[str, Any], field: str) -> Any:
    """The option ``value`` names, ignoring case, spaces, ``_`` and ``-``."""

    def key(text: str) -> str:
        return re.sub(r"[\s_-]", "", text).lower()

    for name, option in options.items():
        if key(name) == key(str(value)):
            return option
    raise InvalidInputError(f"{field}: {value!r} is not one of {', '.join(options)}")


def _refuse_unwritten(input_data: Any, advice: Mapping[str, str]) -> None:
    """Refuse a field that was given but that the macro would leave out."""
    for field, instead in advice.items():
        if getattr(input_data, field):
            raise InvalidInputError(f"{field}: not written into this macro; {instead}")


def _vba_call(target: str, arguments: Mapping[str, bool | int | float | str]) -> str:
    """A VBA call with its argument names in comments above it.

    VBA allows no comment after a line continuation, and at most 24
    continuations in a statement, so the values go five to a line.

    Args:
        target: The text before the parenthesis, e.g. ``"Set swMate = swAssy.AddMate5"``.
        arguments: Name to value, in the order the method takes them; a
            ``str`` is VBA text (a variable, or a literal from
            :func:`vba_string`).

    Returns:
        str: The comment lines and the call.
    """
    rows = [list(arguments)[i : i + 5] for i in range(0, len(arguments), 5)]
    names = "\n".join("' " + ", ".join(row) for row in rows)
    values = ", _\n".join(
        "    " + ", ".join(str(arguments[name]) for name in row) for row in rows
    )
    return f"{names}\n{target}( _\n{values})"


def _stop_if(condition: str, message: str) -> str:
    """VBA that shows ``message`` (VBA text) and leaves the Sub on ``condition``."""
    return f"""If {condition} Then
    MsgBox {message}
    Exit Sub
End If"""


def _use_document(
    kind: int | None = None, path: str | None = None, field: str = ""
) -> str:
    """VBA that sets ``swApp`` and ``swModel``, and checks the document.

    Args:
        kind: The ``swDocumentTypes_e`` value needed; None for any document.
        path: A file to open instead of using the active document. The macro
            must then declare ``openErrors`` and ``openWarnings``.
        field: The input field ``path`` came from.

    Returns:
        str: The VBA lines.
    """
    source = "swApp.ActiveDoc"
    if path:
        name = vba_string(path, field)
        source = f'swApp.OpenDoc6({name}, {kind}, 1, "", openErrors, openWarnings)'
    lines = [
        "Set swApp = Application.SldWorks",
        f"Set swModel = {source}",
        _stop_if("swModel Is Nothing", '"No document to work on"'),
    ]
    if kind is not None:
        needed = f'"This macro needs a SolidWorks {_DOCUMENT_NAMES[kind]}"'
        lines.append(_stop_if(f"swModel.GetType <> {kind}", needed))
    return "\n".join(lines)


def _load_model(path: str, field: str) -> str:
    """VBA that loads the model file ``path``, then makes ``swModel`` active again.

    A component or a drawing view can only be made from a loaded document.
    The macro must declare the variables used here.
    """
    kind = _ASSEMBLY if path.lower().endswith(".sldasm") else _PART
    name = vba_string(path, field)
    failed = '"Could not open the model file, error " & openErrors'
    return f"""' The model must be loaded first; opening it makes it the active document
documentTitle = swModel.GetTitle
Set swSource = swApp.OpenDoc6({name}, {kind}, 1, "", openErrors, openWarnings)
{_stop_if("swSource Is Nothing", failed)}
swApp.ActivateDoc3 documentTitle, False, 0, activateErrors"""


def _select(name: str | None, field: str, kinds: list[str], mark: int = 0) -> str:
    """VBA that selects a named item, trying each selection type in ``kinds``.

    Args:
        name: The item's name; the macro uses what is selected when it is empty.
        field: The input field ``name`` came from.
        kinds: ``SelectByID2`` type names, e.g. ``["SKETCH"]``.
        mark: The selection mark. A marked item is added to the selection, an
            unmarked one replaces it.

    Returns:
        str: The VBA lines, or "" without a name. The macro must declare
        ``isSelected``.
    """
    if not name:
        return ""
    item = vba_string(name, field)
    lines = [] if mark else ["swModel.ClearSelection2 True"]
    lines.append("isSelected = False")
    lines.extend(
        "If Not isSelected Then isSelected = swModel.Extension.SelectByID2("
        f'{item}, "{kind}", 0, 0, 0, {bool(mark)}, {mark}, Nothing, 0)'
        for kind in kinds
    )
    lines.append(_stop_if("Not isSelected", f'"Could not select " & {item}'))
    return "\n".join(lines) + "\n"


def _extrusion_call(input_data: VBAExtrusionInput) -> tuple[str, int]:
    """The extrusion statement for ``input_data``, and its argument count.

    A thin wall takes ``FeatureExtrusionThin2``, anything else
    ``FeatureExtrusion3``, with the arguments ``create_extrusion`` passes.
    """
    both = input_data.both_directions
    end = _choice(input_data.end_condition or "Blind", _END_CONDITIONS, "end_condition")
    if both and end == _END_CONDITIONS["MidPlane"]:
        raise InvalidInputError(
            "end_condition: MidPlane already goes both ways; leave out "
            "both_directions, or use Blind with depth2"
        )
    depth = _number(input_data.depth, "depth") / 1000.0
    depth2 = _number(input_data.depth2, "depth2") / 1000.0
    angle = math.radians(_number(input_data.draft_angle, "draft_angle"))
    draft = angle != 0
    start: dict[str, bool | int | float | str] = {
        "Sd": not both,
        "Flip": False,
        "Dir": _choice(
            input_data.direction or "forward",
            {"forward": False, "reverse": True},
            "direction",
        ),
        "T1": end,
        "T2": end if both else 0,
        "D1 (m)": depth,
        "D2 (m)": (depth2 or depth) if both else 0.0,
        "Dchk1": draft,
        "Dchk2": draft and both,
        "Ddir1 (inward)": draft and not input_data.draft_outward,
        "Ddir2 (inward)": draft and both and not input_data.draft_outward,
        "Dang1 (rad)": angle,
        "Dang2 (rad)": angle if both else 0.0,
        "OffsetReverse1": False,
        "OffsetReverse2": False,
        "TranslateSurface1": False,
        "TranslateSurface2": False,
        "Merge": input_data.merge_result,
    }
    scope = {
        "UseFeatScope": _choice(
            input_data.feature_scope,
            {
                "false": False,
                "true": True,
                "all bodies": False,
                "selected bodies": True,
            },
            "feature_scope",
        ),
        "UseAutoSelect": input_data.auto_select,
        "T0 (sketch plane)": 0,
        "StartOffset": 0.0,
        "FlipStartOffset": False,
    }
    if not input_data.thin_feature:
        arguments = {**start, **scope}
        call = _vba_call("Set myFeature = swFeatMgr.FeatureExtrusion3", arguments)
        return call, len(arguments)
    wall = input_data.thin_thickness1
    if wall is None:
        wall = input_data.thin_thickness
    wall2 = wall if input_data.thin_thickness2 is None else input_data.thin_thickness2
    arguments = {
        **start,
        "Thk1 (m)": _number(wall, "thin_thickness") / 1000.0,
        "Thk2 (m)": _number(wall2, "thin_thickness2") / 1000.0,
        "EndThk (m)": _number(input_data.cap_thickness, "cap_thickness") / 1000.0
        if input_data.cap_ends
        else 0.0,
        "RevThinDir": _choice(input_data.thin_type, _THIN_TYPES, "thin_type"),
        "CapEnds": int(input_data.cap_ends),
        "AddBends": False,
        "BendRad": 0.0,
        **scope,
    }
    call = _vba_call("Set myFeature = swFeatMgr.FeatureExtrusionThin2", arguments)
    return call, len(arguments)


def _batch_folders(input_data: VBABatchInput) -> tuple[str, str]:
    """The source and target folders as VBA literals.

    Raises:
        InvalidInputError: If either is missing, or the source and its alias
            name different folders.
    """
    given = {f for f in (input_data.source_folder, input_data.source_directory) if f}
    if len(given) != 1:
        raise InvalidInputError(
            "source_folder: give the folder to export from, once"
            + (" (source_directory names another one)" if given else "")
        )
    if not input_data.target_folder:
        raise InvalidInputError("target_folder: give the folder to export to")
    return (
        vba_string(given.pop(), "source_folder"),
        vba_string(input_data.target_folder, "target_folder"),
    )


def _view_ratio(input_data: VBADrawingInput) -> tuple[float, float]:
    """The view scale as (paper, model), from ``view_scale`` ("1:2") or ``scale``."""
    if not input_data.view_scale:
        ratio = (_number(input_data.scale, "scale"), 1.0)
    else:
        paper, _, model = input_data.view_scale.partition(":")
        ratio = (_number(paper, "view_scale"), _number(model or 1, "view_scale"))
    if min(ratio) <= 0:
        raise InvalidInputError("scale: must be greater than zero, e.g. 0.5 or '1:2'")
    return ratio


async def register_vba_generation_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: Any
) -> int:
    """Register VBA generation tools with FastMCP.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (Any): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        >>> tool_count = await register_vba_generation_tools(mcp, adapter, config)
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def generate_vba_extrusion(input_data: VBAExtrusionInput) -> dict[str, Any]:
        """Write a VBA macro that makes a boss extrusion: one or two depths, draft, end conditions, and a thin wall that can be capped or two-sided.

        Use it when `create_extrusion` doesn't cover an option you need, or to hand the
        step to someone as a macro. The macro comes back as text for the SolidWorks VBA
        editor (Alt+F11); `execute_macro` runs only binary .swp files, so it can't run
        this directly. Read-only. Nothing runs in SolidWorks. Returns: `vba_code`, the
        `parameters` used and `usage_instructions`.

        Args:
            input_data: The extrusion. `depth` (mm) is required; everything else
                (`sketch_name`, draft, thin-wall and end-condition options) has a
                default. A field the macro can't write is refused, not ignored.

        Returns:
            dict[str, Any]: The macro text.
        """
        if hasattr(adapter, "generate_vba_extrusion"):
            result = await adapter.generate_vba_extrusion(input_data.model_dump())
            require_success(result, "Failed to generate VBA code")
            return {
                "status": "success",
                "message": "Generated VBA code for advanced extrusion",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        _refuse_unwritten(
            input_data,
            {
                "end_condition_reference": "it takes no up-to or offset conditions",
                "offset_parameters": "it starts at the sketch plane",
                "assembly_feature_scope": "it makes a part feature",
                "custom_properties": "use `set_custom_property`",
                "advanced_options": "give the named fields instead",
            },
        )
        _choice(
            input_data.start_condition or "SketchPlane",
            {"SketchPlane": 0},
            "start_condition",
        )
        call, argument_count = _extrusion_call(input_data)
        vba_code = f"""Sub CreateAdvancedExtrusion()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swFeatMgr As SldWorks.FeatureManager
Dim myFeature As Object
Dim isSelected As Boolean

{_use_document(_PART)}

' The sketch to extrude: the one named, else the one selected
{_select(input_data.sketch_name, "sketch_name", ["SKETCH"])}
Set swFeatMgr = swModel.FeatureManager
{call}

If myFeature Is Nothing Then
    MsgBox "Failed to create extrusion"
Else
    MsgBox "Created " & myFeature.Name
End If

End Sub"""

        return {
            "status": "success",
            "message": "Generated VBA code for advanced extrusion",
            "vba_code": vba_code,
            "parameters": {
                "depth": input_data.depth,
                "both_directions": input_data.both_directions,
                "thin_feature": input_data.thin_feature,
                "parameter_count": argument_count,
                "complexity": "complex",
            },
            "usage_instructions": [
                "1. Open SolidWorks VBA editor (Tools > Macro > Edit)",
                "2. Create new module and paste the generated code",
                "3. Select the sketch in the tree, unless sketch_name was given",
                "4. Run the macro (F5)",
            ],
        }

    @mcp.tool()
    async def generate_vba_revolve(input_data: VBARevolveInput) -> dict[str, Any]:
        """Write a VBA macro that revolves a sketch, with both-direction and thin-wall options.

        Use it when `create_revolve` doesn't cover an option you need. The macro comes
        back as text for the SolidWorks VBA editor (Alt+F11); `execute_macro` runs only
        binary .swp files, so it can't run this directly. Read-only. Nothing runs in
        SolidWorks. Returns: `vba_code`, the `parameters` used and `usage_instructions`.

        Args:
            input_data: The revolve. `angle` is in degrees (default 360);
                `sketch_name`, `axis_reference`, both-direction and thin-wall
                options have defaults.

        Returns:
            dict[str, Any]: The macro text.
        """
        if hasattr(adapter, "generate_vba_revolve"):
            result = await adapter.generate_vba_revolve(input_data.model_dump())
            require_success(result, "Failed to generate VBA code")
            return {
                "status": "success",
                "message": "Generated VBA code for advanced revolve",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        both = input_data.both_directions
        thin = input_data.thin_feature
        angle = math.radians(_number(input_data.angle, "angle"))
        angle2 = math.radians(_number(input_data.angle2, "angle2"))
        thickness = _number(input_data.thin_thickness, "thin_thickness") / 1000.0
        arguments: dict[str, bool | int | float | str] = {
            "SingleDir": not both,
            "IsSolid": True,
            "IsThin": thin,
            "IsCut": False,
            "ReverseDir": False,
            "BothDirectionUpToSameEntity": False,
            "Dir1Type (blind)": 0,
            "Dir2Type (blind)": 0,
            "Dir1Angle (rad)": angle,
            "Dir2Angle (rad)": (angle2 or angle) if both else 0.0,
            "OffsetReverse1": False,
            "OffsetReverse2": False,
            "OffsetDistance1": 0.0,
            "OffsetDistance2": 0.0,
            "ThinType": 0,
            "ThinThickness1 (m)": thickness if thin else 0.0,
            "ThinThickness2 (m)": 0.0,
            "Merge": input_data.merge_result,
            "UseFeatScope": False,
            "UseAutoSelect": True,
        }
        axis_kinds = ["AXIS", "EXTSKETCHSEGMENT"]
        vba_code = f"""Sub CreateAdvancedRevolve()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swFeatMgr As SldWorks.FeatureManager
Dim myFeature As Object
Dim isSelected As Boolean

{_use_document(_PART)}

' The sketch to revolve and its axis (mark 16): those named, else those selected.
' Without an axis SolidWorks uses the sketch's own centerline.
{_select(input_data.sketch_name, "sketch_name", ["SKETCH"])}
{_select(input_data.axis_reference, "axis_reference", axis_kinds, mark=16)}
Set swFeatMgr = swModel.FeatureManager
{_vba_call("Set myFeature = swFeatMgr.FeatureRevolve2", arguments)}

If myFeature Is Nothing Then
    MsgBox "SolidWorks returned no revolve: check the feature tree"
Else
    MsgBox "Created " & myFeature.Name
End If

End Sub"""

        return {
            "status": "success",
            "message": "Generated VBA code for advanced revolve",
            "vba_code": vba_code,
            "parameters": {
                "angle": input_data.angle,
                "both_directions": input_data.both_directions,
                "thin_feature": input_data.thin_feature,
                "parameter_count": len(arguments),
                "complexity": "complex",
            },
            "usage_instructions": [
                "1. Create a sketch profile and axis of revolution",
                "2. Select the sketch, unless sketch_name was given",
                "3. Run the generated VBA macro",
                "4. Check the revolve feature in the feature tree",
            ],
        }

    @mcp.tool()
    async def generate_vba_assembly_insert(
        input_data: VBAAssemblyInput,
    ) -> dict[str, Any]:
        """Write a VBA macro that inserts a component into an assembly at a point.

        To insert a component directly, or rotated, use `insert_component`. The macro comes back as
        text for the SolidWorks VBA editor (Alt+F11); `execute_macro` runs only binary
        .swp files, so it can't run this directly. Read-only. Nothing runs in
        SolidWorks. Returns: `vba_code`, the `parameters` used and `usage_instructions`.

        Args:
            input_data: The component. Give `component_path` (the .sldprt or
                .sldasm); `insertion_point` (mm) defaults to the origin and
                `assembly_file` to the active assembly.

        Returns:
            dict[str, Any]: The macro text.
        """
        if hasattr(adapter, "generate_vba_assembly_insert"):
            result = await adapter.generate_vba_assembly_insert(input_data.model_dump())
            require_success(result, "Failed to generate VBA code")
            return {
                "status": "success",
                "message": "Generated VBA code for component insertion",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        component = input_data.component_path or input_data.component_file
        if not component:
            raise InvalidInputError("component_path: the file to insert is required")
        if len(input_data.insertion_point) != 3:
            raise InvalidInputError("insertion_point: give [x, y, z] in mm")
        if any(input_data.rotation):
            raise InvalidInputError(
                "rotation: not written into this macro; use `insert_component`, "
                "which takes a rotation"
            )
        _choice(input_data.operation_type or "insert", {"insert": 0}, "operation_type")
        x, y, z = (
            _number(value, "insertion_point") / 1000.0
            for value in input_data.insertion_point
        )
        call = _vba_call(
            "Set swComp = swAssy.AddComponent5",
            {
                "CompName": vba_string(component, "component_path"),
                "ConfigOption": 0,
                "NewConfigName": '""',
                "UseConfigForPartReferences": False,
                "ExistingConfigName": '""',
                "X (m)": x,
                "Y (m)": y,
                "Z (m)": z,
            },
        )
        vba_code = f"""Sub InsertComponent()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swSource As SldWorks.ModelDoc2
Dim swAssy As SldWorks.AssemblyDoc
Dim swComp As SldWorks.Component2
Dim documentTitle As String
Dim openErrors As Long
Dim openWarnings As Long
Dim activateErrors As Long

{_use_document(_ASSEMBLY, input_data.assembly_file, "assembly_file")}
Set swAssy = swModel

{_load_model(component, "component_path")}

' Insert component at specified location
{call}

If swComp Is Nothing Then
    MsgBox "Failed to insert component"
Else
    MsgBox "Component inserted successfully: " & swComp.Name2
End If

End Sub"""

        return {
            "status": "success",
            "message": "Generated VBA code for component insertion",
            "vba_code": vba_code,
            "parameters": {
                "component_path": component,
                "insertion_point": input_data.insertion_point,
                "operation_type": input_data.operation_type,
            },
            "usage_instructions": [
                "1. Open the target assembly document, unless assembly_file was given",
                "2. Ensure the component file path exists",
                "3. Run the macro to insert the component",
                "4. Add mates as needed for positioning",
            ],
        }

    @mcp.tool()
    async def generate_vba_drawing_views(input_data: VBADrawingInput) -> dict[str, Any]:
        """Write a VBA macro that places a model's standard views (front, top, right) on an open drawing.

        To make a drawing directly, use `generate_drawing_package` or
        `create_drawing_view`. The macro comes back as text for the SolidWorks VBA
        editor (Alt+F11); `execute_macro` runs only binary .swp files, so it can't run
        this directly. Read-only. Nothing runs in SolidWorks. Returns: `vba_code`, the
        `parameters` used and `usage_instructions`.

        Args:
            input_data: The views. Give `model_path` (the model to draw);
                `scale` (or `view_scale`, "1:2") defaults to 1:1. The macro draws
                on the active drawing, or opens `drawing_file`.

        Returns:
            dict[str, Any]: The macro text.
        """
        if hasattr(adapter, "generate_vba_drawing_views"):
            result = await adapter.generate_vba_drawing_views(input_data.model_dump())
            require_success(result, "Failed to generate VBA code")
            return {
                "status": "success",
                "message": "Generated VBA code for drawing views",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        if not input_data.model_path:
            raise InvalidInputError("model_path: the model to draw is required")
        _refuse_unwritten(
            input_data,
            {
                "sheet_format": "set the sheet with `update_sheet_format`",
                "advanced_options": "use `create_drawing_view`",
            },
        )
        _choice(input_data.operation_type or "view", {"view": 0}, "operation_type")
        _choice(
            input_data.view_layout or "standard",
            {"standard": 0, "standard 3 view": 0},
            "view_layout",
        )
        paper, model = _view_ratio(input_data)
        model_name = vba_string(input_data.model_path, "model_path")
        views = "\n\n".join(
            f"""' {name} view
{
                _vba_call(
                    "Set swView = swDraw.CreateDrawViewFromModelView3",
                    {
                        "ModelName": model_name,
                        "ViewName": f'"*{name}"',
                        "LocX (m)": x,
                        "LocY (m)": y,
                        "LocZ (m)": 0,
                    },
                )
            }
{_stop_if("swView Is Nothing", f'"SolidWorks made no {name} view"')}
swView.UseSheetScale = False
swView.ScaleRatio = viewScale"""
            for name, x, y in (
                ("Front", 0.1, 0.15),
                ("Top", 0.1, 0.25),
                ("Right", 0.25, 0.15),
            )
        )
        vba_code = f"""Sub CreateDrawingViews()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swSource As SldWorks.ModelDoc2
Dim swDraw As SldWorks.DrawingDoc
Dim swView As SldWorks.View
Dim viewScale(1) As Double
Dim documentTitle As String
Dim openErrors As Long
Dim openWarnings As Long
Dim activateErrors As Long

{_use_document(_DRAWING, input_data.drawing_file, "drawing_file")}
Set swDraw = swModel

{_load_model(input_data.model_path, "model_path")}

viewScale(0) = {paper}
viewScale(1) = {model}

{views}

MsgBox "Drawing views created successfully"

End Sub"""

        return {
            "status": "success",
            "message": "Generated VBA code for drawing views",
            "vba_code": vba_code,
            "parameters": {
                "model_path": input_data.model_path,
                "scale": paper / model,
                "sheet_format": input_data.sheet_format,
            },
            "usage_instructions": [
                "1. Open the drawing to add the views to, unless drawing_file was given",
                "2. Verify the 3D model path is correct",
                "3. Run the macro to create standard views",
                "4. Adjust view positions as needed",
            ],
        }

    @mcp.tool()
    async def generate_vba_batch_export(input_data: VBABatchInput) -> dict[str, Any]:
        """Write a VBA macro that opens every matching part and assembly in a folder and exports each to another folder.

        To export a folder directly, use `batch_export`. The macro never replaces an
        existing file; it counts it as skipped. The macro comes back as text for
        the SolidWorks VBA editor (Alt+F11); `execute_macro` runs only binary .swp
        files, so it can't run this directly. Read-only. Nothing runs in SolidWorks.
        Returns: `vba_code`, the `parameters` used and `usage_instructions`.

        Args:
            input_data: The batch. Give `source_folder` and `target_folder`;
                `file_pattern` defaults to "*.sldprt", `export_format` to "step"
                and `recursive` to on.

        Returns:
            dict[str, Any]: The macro text.
        """
        if hasattr(adapter, "generate_vba_batch_export"):
            result = await adapter.generate_vba_batch_export(input_data.model_dump())
            require_success(result, "Failed to generate VBA code")
            return {
                "status": "success",
                "message": f"Generated VBA code for batch {input_data.operation_type}",
                "data": result.data,
                "execution_time": result.execution_time,
            }

        _choice(input_data.operation_type or "export", {"export": 0}, "operation_type")
        source, target = _batch_folders(input_data)
        pattern = input_data.file_pattern or "*.sldprt"
        extension = _choice(
            input_data.export_format or "step", _EXPORT_EXTENSIONS, "export_format"
        )
        excluded = "\n".join(
            f"If LCase(fileName) = LCase({vba_string(name, 'exclude_list')}) "
            "Then IsWanted = False"
            for name in input_data.exclude_list or []
        )
        subfolders = """
For Each subFolder In folder.SubFolders
    ExportFolder subFolder
Next subFolder
"""
        vba_code = f"""Dim swApp As SldWorks.SldWorks
Dim fso As Object
Dim exportedCount As Long
Dim skippedCount As Long
Dim failedCount As Long

Sub BatchExport()
Set swApp = Application.SldWorks
Set fso = CreateObject("Scripting.FileSystemObject")
exportedCount = 0
skippedCount = 0
failedCount = 0

{_stop_if(f"Not fso.FolderExists({source})", '"The source folder does not exist"')}
{_stop_if(f"Not fso.FolderExists({target})", '"The target folder does not exist"')}

ExportFolder fso.GetFolder({source})

MsgBox "Exported " & exportedCount & ", skipped " & skippedCount & ", failed " & failedCount
End Sub

Private Sub ExportFolder(ByVal folder As Object)
Dim file As Object
Dim subFolder As Object

For Each file In folder.Files
    If IsWanted(file.Name) Then ExportFile file.Path
Next file
{subfolders if input_data.recursive else ""}
End Sub

' SolidWorks keeps a "~$" lock file beside each open document; leave those out
Private Function IsWanted(ByVal fileName As String) As Boolean
IsWanted = LCase(fileName) Like LCase({vba_string(pattern, "file_pattern")})
If Left(fileName, 2) = "~$" Then IsWanted = False
{excluded}
End Function

Private Sub ExportFile(ByVal filePath As String)
Dim swModel As SldWorks.ModelDoc2
Dim exportPath As String
Dim docType As Long
Dim wasOpen As Boolean
Dim openErrors As Long
Dim openWarnings As Long
Dim saveError As Long

docType = 0
If LCase(fso.GetExtensionName(filePath)) = "sldprt" Then docType = {_PART}
If LCase(fso.GetExtensionName(filePath)) = "sldasm" Then docType = {_ASSEMBLY}
exportPath = fso.BuildPath({target}, fso.GetBaseName(filePath) & "{extension}")

' Only parts and assemblies have a model to export; an existing file is kept
If docType = 0 Or fso.FileExists(exportPath) Then
    skippedCount = skippedCount + 1
    Exit Sub
End If

wasOpen = Not (swApp.GetOpenDocumentByName(filePath) Is Nothing)
Set swModel = swApp.OpenDoc6(filePath, docType, 1, "", openErrors, openWarnings)
If swModel Is Nothing Then
    failedCount = failedCount + 1
    Exit Sub
End If

' Options 3: silent, save as a copy
saveError = swModel.SaveAs3(exportPath, 0, 3)
If saveError = 0 And fso.FileExists(exportPath) Then
    exportedCount = exportedCount + 1
Else
    failedCount = failedCount + 1
End If

' A document that was open before stays open
If Not wasOpen Then swApp.CloseDoc swModel.GetTitle
End Sub"""

        return {
            "status": "success",
            "message": "Generated VBA code for batch export",
            "vba_code": vba_code,
            "parameters": {
                "operation_type": input_data.operation_type,
                "file_pattern": pattern,
                "source_folder": input_data.source_folder
                or input_data.source_directory,
                "target_folder": input_data.target_folder,
                "export_format": extension,
                "recursive": input_data.recursive,
            },
            "usage_instructions": [
                "1. Verify source and target folder paths exist",
                "2. Paste the code into a new, empty module",
                "3. Run BatchExport - it will process all matching files",
                "4. Check the counts it shows and the target folder",
            ],
        }

    @mcp.tool()
    async def generate_vba_part_modeling(input_data: dict[str, Any]) -> dict[str, Any]:
        """Write a VBA macro for a shell or a fillet on the active part.

        To make one directly, use `add_shell` or `add_fillet`. The faces or edges must
        be selected in SolidWorks before the macro runs. The macro comes back as text for the SolidWorks VBA editor
        (Alt+F11); `execute_macro` runs only binary .swp files, so it can't run this
        directly. Read-only. Nothing runs in SolidWorks. Returns: `vba_code`, the
        `parameters` used and `usage_instructions`.

        Args:
            input_data: A mapping with `operation`, "shell" (the default, with
                `thickness` in mm, default 2) or "fillet" (with `radius` in mm,
                default 5). Any other operation is refused.

        Returns:
            dict[str, Any]: The macro text.
        """
        operation = input_data.get("operation", "shell")

        if operation == "shell":
            thickness = _number(input_data.get("thickness", 2.0), "thickness")
            name = "CreateShell"
            step = f"""' The shell removes the selected faces, which need mark 1
Set swSelMgr = swModel.SelectionManager
For i = 1 To swSelMgr.GetSelectedObjectCount2(-1)
    swSelMgr.SetSelectedObjectMark i, 1, 0
Next i

' Thickness (m), Outward
swModel.InsertFeatureShell {thickness / 1000.0}, False"""
            made = f"Shell created, {thickness} mm thick"
        elif operation == "fillet":
            radius = _number(input_data.get("radius", 5.0), "radius")
            name = "CreateFillet"
            step = _vba_call(
                "fillets = swModel.FeatureFillet3",
                {
                    "R1 (m)": radius / 1000.0,
                    "Propagate": True,
                    "Ftyp": 0,
                    "VarRadTyp": False,
                    "OverflowType": 0,
                    "NRadii": 0,
                    "Radii": "Empty",
                    "UseHelpPoint": False,
                    "UseTangentHoldLine": False,
                },
            )
            made = f"Fillet created, radius {radius} mm"
        else:
            raise InvalidInputError(f"Unsupported operation: {operation}")

        variables = (
            "Dim swSelMgr As SldWorks.SelectionMgr\nDim i As Long"
            if operation == "shell"
            else "Dim fillets As Long"
        )
        vba_code = f"""Sub {name}()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim featuresBefore As Long
{variables}

{_use_document(_PART)}
featuresBefore = swModel.FeatureManager.GetFeatureCount(True)

{step}

' The call can report success and build nothing, so count the features
If swModel.FeatureManager.GetFeatureCount(True) > featuresBefore Then
    MsgBox "{made}"
Else
    MsgBox "No {operation} was created: check the selection and the size"
End If
swModel.ClearSelection2 True

End Sub"""

        return {
            "status": "success",
            "message": f"Generated VBA code for {operation} operation",
            "vba_code": vba_code,
            "parameters": input_data,
            "usage_instructions": [
                "1. Select the faces to remove (shell) or the edges to round (fillet)",
                "2. Run the generated VBA macro",
                "3. Verify the feature was created correctly",
            ],
        }

    @mcp.tool()
    async def generate_vba_assembly_mates(input_data: dict[str, Any]) -> dict[str, Any]:
        """Write a VBA macro that adds a coincident, concentric, perpendicular, parallel, tangent, distance or angle mate between two selected faces or edges.

        To add a mate directly, use `add_mate`. The macro comes back as text for the
        SolidWorks VBA editor (Alt+F11); `execute_macro` runs only binary .swp files, so
        it can't run this directly. The faces must be selected in SolidWorks before the
        macro runs. Read-only. Nothing runs in SolidWorks. Returns: `vba_code`, the
        `parameters` used and `usage_instructions`.

        Args:
            input_data: A mapping with `mate_type` (default "concentric"; an
                unknown one is refused), `component1` and `component2` (names,
                for the comments), `distance` in mm for a distance mate and
                `angle` in degrees for an angle mate.

        Returns:
            dict[str, Any]: The macro text.
        """
        mate_type = input_data.get("mate_type", "concentric")
        component1 = input_data.get("component1", "Part1")
        component2 = input_data.get("component2", "Part2")
        distance = _number(input_data.get("distance", 0.0), "distance")
        angle = _number(input_data.get("angle", 0.0), "angle")
        mate_code = _choice(mate_type, _MATE_TYPES, "mate_type")
        for field, value in (("distance", distance), ("angle", angle)):
            if value and mate_code != _MATE_TYPES[field]:
                raise InvalidInputError(f"{field}: needs mate_type {field!r}")
        meters, radians = distance / 1000.0, math.radians(angle)
        call = _vba_call(
            "Set swMate = swAssy.AddMate5",
            {
                "MateTypeFromEnum": mate_code,
                "AlignFromEnum (aligned)": 0,
                "Flip": False,
                "Distance (m)": meters,
                "DistanceAbsUpperLimit": meters,
                "DistanceAbsLowerLimit": meters,
                "GearRatioNumerator": 0.0,
                "GearRatioDenominator": 0.0,
                "Angle (rad)": radians,
                "AngleAbsUpperLimit": radians,
                "AngleAbsLowerLimit": radians,
                "ForPositioningOnly": False,
                "LockRotation": False,
                "WidthMateOption": 0,
                "ErrorStatus": "mateError",
            },
        )

        vba_code = f"""Sub CreateAssemblyMate()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swAssy As SldWorks.AssemblyDoc
Dim swSelMgr As SldWorks.SelectionMgr
Dim swMate As Object
Dim mateError As Long
Dim i As Long

{_use_document(_ASSEMBLY)}
Set swAssy = swModel

' Select one face or edge on each of these before running the macro:
' {vba_string(component1, "component1")}
' {vba_string(component2, "component2")}
Set swSelMgr = swModel.SelectionManager
{_stop_if("swSelMgr.GetSelectedObjectCount2(-1) <> 2", '"Select the two faces or edges to mate, then run this again"')}
For i = 1 To 2
    swSelMgr.SetSelectedObjectMark i, 1, 0
Next i

{call}

' swAddMateError_e: 1 is no error
If swMate Is Nothing Or mateError <> 1 Then
    MsgBox "Failed to create mate, error " & mateError
Else
    swModel.ClearSelection2 True
    swModel.EditRebuild3
    MsgBox "Mate created"
End If

End Sub"""

        return {
            "status": "success",
            "message": f"Generated VBA code for {mate_type} mate",
            "vba_code": vba_code,
            "parameters": {
                "mate_type": mate_type,
                "component1": component1,
                "component2": component2,
                "distance": distance,
                "angle": angle,
            },
            "usage_instructions": [
                "1. Open the assembly document",
                "2. Select the two faces/edges to mate",
                "3. Run the generated macro",
                "4. Verify the mate was created in the feature tree",
            ],
        }

    @mcp.tool()
    async def generate_vba_drawing_dimensions(
        input_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Write a VBA macro that adds a dimension to the selected drawing entities and sets its precision.

        To bring the model's dimensions into a drawing directly, use
        `insert_model_dimensions`. The macro comes back as text for the SolidWorks VBA
        editor (Alt+F11); `execute_macro` runs only binary .swp files, so it can't run
        this directly. The entities must be selected before the macro runs. Read-only.
        Nothing runs in SolidWorks. Returns: `vba_code`, the `parameters` used and
        `usage_instructions`.

        Args:
            input_data: A mapping with `dimension_type` ("linear", the default,
                "radial", "angular" or "diameter") and `precision` (0 to 8 decimal
                places, default 2).

        Returns:
            dict[str, Any]: The macro text.
        """
        dimension_type = input_data.get("dimension_type", "linear")
        wanted = _choice(dimension_type, _DIMENSION_TYPES, "dimension_type")
        precision = _number(input_data.get("precision", 2), "precision")
        if precision not in range(9):
            raise InvalidInputError("precision: give 0 to 8 decimal places")
        precision = int(precision)
        is_wanted = " Or ".join(f"swDisp.Type2 = {code}" for code in wanted)

        vba_code = f"""Sub CreateDrawingDimensions()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swSelMgr As SldWorks.SelectionMgr
Dim swDisp As SldWorks.DisplayDimension

{_use_document(_DRAWING)}

' Select the entities in a drawing view before running the macro:
' For linear dimensions: select two edges or points
' For radial: select an arc; for diameter: a circle
' For angular: select two lines
Set swSelMgr = swModel.SelectionManager
{_stop_if("swSelMgr.GetSelectedObjectCount2(-1) = 0", '"Select the entities to dimension, then run this again"')}

' SolidWorks picks the kind of dimension from the selection
Set swDisp = swModel.AddDimension2(0.05, 0.05, 0)
{_stop_if("swDisp Is Nothing", '"Failed to create dimension. Check entity selection."')}

' Primary, Dual, PrimaryTol, DualTol; -1 keeps the current setting
swDisp.SetPrecision3 {precision}, -1, -1, -1
swModel.GraphicsRedraw2

If {is_wanted} Then
    MsgBox "Dimension created with {precision} decimal places"
Else
    MsgBox "Dimension created, but it is not {dimension_type}: check the selection"
End If

End Sub"""

        return {
            "status": "success",
            "message": f"Generated VBA code for {dimension_type} dimension",
            "vba_code": vba_code,
            "parameters": {
                "dimension_type": dimension_type,
                "precision": precision,
            },
            "usage_instructions": [
                "1. Open a drawing with views",
                "2. Select two edges, points, or appropriate entities",
                "3. Run the macro to create dimension",
                "4. Adjust dimension position as needed",
            ],
        }

    @mcp.tool()
    async def generate_vba_file_operations(
        input_data: dict[str, Any],
    ) -> dict[str, Any]:
        """Write a VBA macro that sets a custom property in every configuration, or runs Pack and Go on the active document.

        To set a property directly, use `set_custom_property`. For an assembly use
        `pack_and_go_assembly`: SolidWorks' own Pack and Go call can leave the parts
        out. The macro comes back as text for the SolidWorks VBA
        editor (Alt+F11); `execute_macro` runs only binary .swp files, so it can't run
        this directly. Read-only. Nothing runs in SolidWorks. Returns: `vba_code`, the
        `parameters` used and `usage_instructions`.

        Args:
            input_data: A mapping with `operation`: "custom_properties" (the
                default, with `property_name` and `property_value`) or
                "pack_and_go" (with `target_folder`). Any other operation is
                refused.

        Returns:
            dict[str, Any]: The macro text.
        """
        operation = input_data.get("operation", "custom_properties")

        if operation == "custom_properties":
            property_name = input_data.get("property_name", "Material")
            property_value = input_data.get("property_value", "Steel")

            vba_code = f"""Sub SetCustomProperties()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swCustPropMgr As SldWorks.CustomPropertyManager
Dim propertyName As String
Dim propertyValue As String
Dim configNames As Variant
Dim failures As Long
Dim i As Long

{_use_document()}

propertyName = {vba_string(property_name, "property_name")}
propertyValue = {vba_string(property_value, "property_value")}

' Add3 takes the name, 30 (text), the value and 2 (replace an existing value)
' Set property for all configurations; a drawing has none
configNames = swModel.GetConfigurationNames
If IsArray(configNames) Then
    For i = 0 To UBound(configNames)
        Set swCustPropMgr = swModel.Extension.CustomPropertyManager(configNames(i))
        If swCustPropMgr.Add3(propertyName, 30, propertyValue, 2) <> 0 Then failures = failures + 1
    Next i
End If

' Also set at file level
Set swCustPropMgr = swModel.Extension.CustomPropertyManager("")
If swCustPropMgr.Add3(propertyName, 30, propertyValue, 2) <> 0 Then failures = failures + 1

If failures = 0 Then
    MsgBox "Custom property set: " & propertyName & " = " & propertyValue
Else
    MsgBox "Custom property not set in " & failures & " place(s)"
End If

End Sub"""

        elif operation == "pack_and_go":
            target_folder = input_data.get("target_folder", "C:\\PackAndGo")

            target = vba_string(target_folder, "target_folder")

            vba_code = f"""Sub PackAndGo()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
Dim swPackAndGo As SldWorks.PackAndGo
Dim saveStatuses As Variant
Dim failures As Long
Dim i As Long

{_use_document()}

Set swPackAndGo = swModel.Extension.GetPackAndGo

' Set Pack and Go settings
swPackAndGo.IncludeDrawings = True
swPackAndGo.IncludeSimulationResults = False
swPackAndGo.IncludeToolboxComponents = False

' Set destination folder
{_stop_if(f"Not swPackAndGo.SetSaveToName(True, {target})", '"SolidWorks refused the target folder"')}
swPackAndGo.FlattenToSingleFolder = True

' Execute Pack and Go; it gives one status per file, 0 for a saved one
saveStatuses = swModel.Extension.SavePackAndGo(swPackAndGo)
{_stop_if("Not IsArray(saveStatuses)", '"Pack and Go saved nothing"')}
For i = 0 To UBound(saveStatuses)
    If saveStatuses(i) <> 0 Then failures = failures + 1
Next i

MsgBox "Pack and Go: " & (UBound(saveStatuses) + 1) & " file(s), " & failures & " failed. An assembly needs its parts in the count too."

End Sub"""
        else:
            raise InvalidInputError(f"Unsupported operation: {operation}")

        return {
            "status": "success",
            "message": f"Generated VBA code for {operation}",
            "vba_code": vba_code,
            "parameters": input_data,
            "usage_instructions": [
                "1. Open the target document",
                "2. Run the generated macro",
                "3. Check results in properties or file system",
            ],
        }

    @mcp.tool()
    async def generate_vba_macro_recorder(input_data: dict[str, Any]) -> dict[str, Any]:
        """Write a VBA starting point: a macro skeleton to fill in, or a reminder of how to start and stop SolidWorks' macro recorder.

        Use "create_template" for an empty macro with the usual SolidWorks setup.
        Recording itself is done in SolidWorks (Tools > Macro > Record). The macro comes
        back as text for the SolidWorks VBA editor (Alt+F11); `execute_macro` runs only
        binary .swp files, so it can't run this directly. Read-only. Nothing runs in
        SolidWorks. Returns: `vba_code`, the `parameters` used and `usage_instructions`.

        Args:
            input_data: A mapping with `operation`: "start_recording" (the
                default), "stop_recording" or "create_template" (with
                `macro_name`). Any other operation is refused.

        Returns:
            dict[str, Any]: The macro text.
        """
        operation = input_data.get("operation", "start_recording")

        if operation == "start_recording":
            vba_code = """Sub StartMacroRecording()
' SolidWorks starts its macro recorder from the menu only; this is a reminder
MsgBox "Use Tools > Macro > Record to start recording."

End Sub"""

        elif operation == "stop_recording":
            vba_code = """Sub StopMacroRecording()
' SolidWorks stops its macro recorder from the menu only; this is a reminder
MsgBox "Stop recording using Tools > Macro > Stop Record"

End Sub"""

        elif operation == "create_template":
            macro_name = input_data.get("macro_name", "CustomMacro")
            vba_code = f"""Sub {vba_identifier(f"{macro_name}Template")}()
Dim swApp As SldWorks.SldWorks
Dim swModel As SldWorks.ModelDoc2
' Add more variables as needed

Set swApp = Application.SldWorks
Set swModel = swApp.ActiveDoc

' TODO: Add your custom automation code here
' This template provides the basic SolidWorks API structure

' Error handling
If swModel Is Nothing Then
    MsgBox "No active document"
    Exit Sub
End If

' Your automation logic goes here...

MsgBox "Custom macro template ready for customization"

End Sub"""
        else:
            raise InvalidInputError(f"Unsupported operation: {operation}")

        return {
            "status": "success",
            "message": f"Generated VBA code for macro {operation}",
            "vba_code": vba_code,
            "parameters": input_data,
            "usage_instructions": [
                "1. Open SolidWorks VBA editor (Alt+F11)",
                "2. Create new module and paste code",
                "3. Customize as needed for your workflow",
            ],
        }

    # Core VBA generation tools
    tool_count = 10
    return tool_count
