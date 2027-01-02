"""Classify tool failures into actionable error categories.

The MCP tool error boundary (``tool_boundary``) asks this module what kind of
failure it is looking at, so the payload can carry an ``error_type`` and a
``hint`` telling the caller what to do next instead of an opaque message.

Adapter errors usually arrive as *strings* - ``_handle_com_operation`` flattens
COM exceptions to ``"COM error in <op>: (<hresult>, '<text>', ...)"`` - so every
rule can match on the message text, and COM rules also on the HRESULT taken
from either a ``com_error`` exception or that text.

Rules are evaluated in order; the first match wins. Add a category by
appending a rule - callers never change.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field

# HRESULTs (signed 32-bit, as pywin32 reports them).
RPC_E_DISCONNECTED = -2147417848  # 0x80010108
RPC_S_SERVER_UNAVAILABLE = -2147023174  # 0x800706BA
RPC_S_CALL_FAILED = -2147023170  # 0x800706BE
DISP_E_MEMBERNOTFOUND = -2147352573  # 0x80020003
DISP_E_TYPEMISMATCH = -2147352571  # 0x80020005

_HRESULT_IN_TEXT = re.compile(r"\((-\d{9,10}),")

OPERATION_FAILED = "operation_failed"
INTERNAL = "internal"
INVALID_INPUT = "invalid_input"
NOT_SUPPORTED = "not_supported"
NOT_SUPPORTED_HINT = (
    "The active adapter cannot perform this operation. Use the real SolidWorks "
    "adapter, another tool, or do this step in SolidWorks directly."
)


@dataclass(frozen=True)
class Classification:
    """The category of a failure and the next step to suggest."""

    error_type: str
    hint: str


@dataclass(frozen=True)
class ErrorRule:
    """Matches a failure by HRESULT and/or a case-insensitive message pattern."""

    error_type: str
    hint: str
    hresults: frozenset[int] = field(default_factory=frozenset)
    patterns: tuple[str, ...] = ()

    def matches(self, message: str, hresult: int | None) -> bool:
        """Return True when the HRESULT or any pattern matches."""
        if hresult is not None and hresult in self.hresults:
            return True
        return any(re.search(p, message, re.IGNORECASE) for p in self.patterns)


DEFAULT_RULES: tuple[ErrorRule, ...] = (
    ErrorRule(
        error_type="document_conflict",
        hint=(
            "Another document was activated, opened or closed in SolidWorks. "
            "Call activate_document with the document you mean, then repeat the "
            "call. list_open_documents shows what is open."
        ),
        patterns=(r"document conflict:",),
    ),
    ErrorRule(
        error_type="session_busy",
        hint=(
            "Another client may be working in the same SolidWorks. Nothing was "
            "done. Wait until it has finished (a solve takes minutes), then "
            "repeat the call; do not restart SolidWorks for this."
        ),
        patterns=(r"solidworks session busy:",),
    ),
    ErrorRule(
        error_type="results_outdated",
        hint=(
            "Solve again (run_study, or run_flow_project for a flow project; a "
            "fatigue study after its static study), then read the results. A "
            "study solved by hand after the change has to be solved again too."
        ),
        patterns=(r"results are out of date: the model's geometry is not the one",),
    ),
    ErrorRule(
        error_type="not_measured",
        hint=(
            "SOLIDWORKS did not answer, so nothing is known: this is neither 0 nor "
            "clear. Rebuild (rebuild_model), check that no component is missing or "
            "lightweight, and repeat the call."
        ),
        patterns=(
            r"no valid interference count",
            r"did not take the interference option",
            r"did not give the assembly's components",
        ),
    ),
    ErrorRule(
        error_type="rate_limited",
        hint=(
            "Wait a minute, then repeat the call. "
            "SOLIDWORKS_MCP_RATE_LIMIT_PER_MINUTE sets the limit and "
            "SOLIDWORKS_MCP_ENABLE_RATE_LIMITING=false turns it off."
        ),
        patterns=(r"^rate limit reached:",),
    ),
    ErrorRule(
        error_type="routing_unavailable",
        patterns=("SOLIDWORKS Routing is not running",),
        hint="In Tools > Add-Ins, tick SOLIDWORKS Routing and Start Up, then restart SolidWorks.",
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        patterns=("Unknown top-level end_component",),
        hint="Use list_components to find the exact connector name in the active top assembly.",
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        patterns=(
            "connector_path (must|does not exist)",
            "points_mm must contain at least one finite",
        ),
        hint="Use an existing connector part or assembly and one or more [x, y, z] points in mm.",
    ),
    ErrorRule(
        error_type="routing_not_electrical",
        patterns=("create_route builds electrical harnesses only",),
        hint="Use an electrical connector, such as one from design library/routing/electrical. Delete the route sub-assembly the call created.",
    ),
    ErrorRule(
        error_type="routing_failed",
        patterns=(
            "Cable routing (requires|could not|failed)",
            "To create a route, save the assembly first",
        ),
        hint="Activate a saved assembly. Check the connector configuration and route sketch before retrying.",
    ),
    ErrorRule(
        INVALID_INPUT,
        "The file at that path was left as it was. Give a path with the right "
        "extension that no other program has open.",
        patterns=(
            r"must end in \..*nothing was written",
            r"was not replaced: (close it|give another path)",
        ),
    ),
    ErrorRule(
        INVALID_INPUT,
        "The active document is the one pictured or copied; check it with "
        "get_model_info, then open or activate the one you mean.",
        patterns=(r"model_path .* is not the active document",),
    ),
    ErrorRule(
        error_type="save_failed",
        hint=(
            "Nothing was written and the document is still open with its changes. "
            "For a read-only, locked or never-saved file give save_as a new path; "
            "for a document open with unsaved changes at that path, save or close "
            "it first."
        ),
        patterns=(
            r"SolidWorks did not write .* \(Save3 ",
            r"has never been saved, so it has no file",
            r"is open in SolidWorks (with unsaved changes|and whether it has)",
        ),
    ),
    ErrorRule(
        "option_failed",
        "Read get_solidworks_options before retrying. Earlier changes remain set.",
        patterns=(r"SolidWorks option \w+ (?:failed|returned)",),
    ),
    ErrorRule(
        "addin_failed",
        "Check list_addins, the installed DLL and whether the add-in is in use. Recheck both states.",
        patterns=(r"Add-in \{[\da-f-]+\}",),
    ),
    ErrorRule(
        error_type="solidworks_unavailable",
        hint=(
            "SolidWorks is not reachable - it was closed or crashed. Restart "
            "SolidWorks (and the MCP server if it still fails), then retry."
        ),
        hresults=frozenset(
            {RPC_E_DISCONNECTED, RPC_S_SERVER_UNAVAILABLE, RPC_S_CALL_FAILED}
        ),
        patterns=(
            r"rpc server is unavailable",
            r"object invoked has disconnected",
            r"not connected to solidworks",
            r"solidworks (application )?(is )?not connected",
            r"solidworks is not running",
        ),
    ),
    ErrorRule(
        error_type="dialog_waited",
        hint=(
            "SolidWorks showed a dialog and the step waited until a person "
            "answered it. Check the model (rebuild_model, list_features), since "
            "the answer may have cancelled the step; avoid the option that "
            "brings up the dialog or do that step in SolidWorks."
        ),
        patterns=(r"waited for a person to answer a solidworks dialog",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Omit strength_mpa or choose a static study with solid bodies.",
        patterns=(r"strength_mpa requires a static study",),
    ),
    # Before not_supported: its "not available" pattern would also match.
    ErrorRule(
        error_type="flow_simulation_unavailable",
        hint=(
            "SOLIDWORKS Flow Simulation is not available. Install it and enable "
            "it under Tools > Add-ins (it needs a Flow Simulation licence, e.g. "
            "the Student Edition), then retry."
        ),
        patterns=(r"solidworks flow simulation is not available",),
    ),
    ErrorRule(
        error_type="simulation_unavailable",
        hint=(
            "SOLIDWORKS Simulation is not available. Enable it under Tools > "
            "Add-ins > SOLIDWORKS Simulation (it needs a licence that includes "
            "Simulation, e.g. Premium, Simulation Standard or the Student "
            "Edition), then retry."
        ),
        patterns=(r"solidworks simulation is not available",),
    ),
    ErrorRule(
        error_type="com_wrong_thread",
        hint=(
            "A SolidWorks call ran off the thread that connected - a server "
            "bug. Report the tool name; restart the MCP server to recover."
        ),
        patterns=(r"belong to the thread that called connect",),
    ),
    ErrorRule(
        error_type="circuit_open",
        hint=(
            "Calls to this operation are paused after repeated failures. Fix "
            "the underlying error, then call `reset_circuit_breaker` (or wait "
            "for the breaker timeout, SOLIDWORKS_MCP_CIRCUIT_BREAKER_TIMEOUT "
            "seconds) and retry."
        ),
        patterns=(r"circuit breaker is (open|half[_-]open)",),
    ),
    ErrorRule(
        error_type="com_member_not_found",
        hint=(
            "SolidWorks could not resolve this API member. Usually a server "
            "bug: a method called without being flagged as one (report the "
            "tool name). After a SolidWorks upgrade it can be a stale type "
            "cache: delete %TEMP%\\gen_py and restart the MCP server."
        ),
        hresults=frozenset({DISP_E_MEMBERNOTFOUND}),
        patterns=(r"member not found",),
    ),
    ErrorRule(
        error_type="com_type_mismatch",
        hint=(
            "SolidWorks rejected an argument's COM type. This is a server bug; "
            "report the tool name and arguments."
        ),
        hresults=frozenset({DISP_E_TYPEMISMATCH}),
        patterns=(r"type mismatch",),
    ),
    ErrorRule(
        error_type=NOT_SUPPORTED,
        hint=NOT_SUPPORTED_HINT,
        patterns=(
            r"does not support",
            r"no adapter capability",
            r"only available on windows",
            r"not available",
        ),
    ),
    ErrorRule(
        error_type="wrong_document_type",
        hint=(
            "The active document is the wrong kind for this tool. Create or "
            "activate the right one (create_part, create_assembly, "
            "create_drawing or activate_document), then retry."
        ),
        patterns=(
            r"(requires|needs) an? (active )?(part|assembly|drawing)"
            r"( or (part|assembly|drawing))? document",
        ),
    ),
    ErrorRule(
        error_type="sketch_over_defined",
        hint="Remove conflicting relations or dimensions before trying again.",
        patterns=(r"sketch .* is over-defined",),
    ),
    ErrorRule(
        error_type="sketch_definition_failed",
        hint="Check the sketch name, close any other sketch and use the origin as datum.",
        patterns=(
            r"FullyDefineSketch",
            r"Sketch not found:",
            r"A different sketch is open",
            r"Sketch datum must be origin",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Use distinct focus and apex points and two different endpoints.",
        patterns=(r"Focus and apex must differ", r"Start and end points must differ"),
    ),
    ErrorRule(
        error_type="parabola_creation_failed",
        hint="Check that both endpoints lie on the parabola in the active 2D sketch.",
        patterns=(r"CreateParabola returned no sketch segment",),
    ),
    ErrorRule(
        error_type="no_active_sketch",
        hint="Create or open a sketch first (create_sketch), then retry.",
        patterns=(r"no active sketch",),
    ),
    ErrorRule(
        error_type="no_active_document",
        hint=(
            "Open or create a document first (open_model / create_part), or "
            "activate one with activate_document, then retry."
        ),
        patterns=(r"no active (model|document)",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Give at least two boundary curves. Build a solid first for a cut.",
        patterns=(
            r"boundary cut needs an existing solid body",
            r"boundary feature needs at least two curves",
            r"direction[12] (needs at least one curve|has an empty curve name|curves are names)",
        ),
    ),
    ErrorRule(
        error_type="feature_not_built",
        hint="Check for closed profiles in order. A cut must intersect the solid.",
        patterns=(r"built no boundary (boss|cut)",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the part and its mass properties before retrying.",
        patterns=(r"could not measure boundary feature solid volume",),
    ),
    ErrorRule(
        error_type="feature_not_built",
        hint=(
            "SolidWorks accepted the call but the geometry gave it nothing to "
            "build. For a cut: the profile must be a closed loop that overlaps "
            "the solid within the depth; one-direction cuts already try both "
            "directions, so change the sketch, its plane, the depth or use "
            "end_condition 'ThroughAll' rather than retrying as is."
        ),
        patterns=(r"built no feature",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Give a .swp saved by the SolidWorks VBA editor (Tools > Macro > "
            "New or Edit), or do the steps with this server's tools instead."
        ),
        patterns=(r"is not a binary SolidWorks macro",),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Use a configuration the part has: list_configurations lists them "
            "(names match ignoring case)."
        ),
        patterns=(r"No configuration named",),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Name a sketch the part has: the message lists them, earliest "
            "first (names match ignoring case); leave sketch_name out to use "
            "the sketch exit_sketch closed last."
        ),
        patterns=(r"No sketch named .* in the part",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Configurations: give a new name for add_configuration; to delete "
            "the active configuration, activate another first; the last one "
            "cannot be deleted. configurations is 'this', 'all' or a list of "
            "names."
        ),
        patterns=(
            r"Configuration '.*' already exists",
            r"is active and cannot be deleted",
            r"only configuration and cannot be deleted",
            r"must be a configuration name",
            r"configurations must be 'this', 'all'",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Read the dimension's state: a driven (reference) dimension cannot be "
            "set, and one an equation drives keeps the equation's value "
            "(list_equations). Check list_configurations and retry."
        ),
        patterns=(
            r"SOLIDWORKS refused the value for",
            r"reads back .* \((an equation may drive|equation \d+ drives) it",
            r"SOLIDWORKS did not (add|activate|delete) configuration",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="This dimension counts instances (a pattern): give a whole number.",
        patterns=(r"is a count: give a whole number",),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Name a view the sheet has: analyze_drawing_views lists each view's "
            "name, type and parent (names match ignoring case)."
        ),
        patterns=(r"No view named .* on the sheet",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Drawing views: points are model points [x, y, z] in mm on the part "
            "the parent view shows (list_faces, list_edges); positions are sheet "
            "[x, y] in mm; direction is vertical or horizontal, side left, right, "
            'above or below, scale a ratio such as "2:1".'
        ),
        patterns=(
            r"must be a drawing view's name",
            r"must be a model point \[x, y, z\]",
            r"position_mm must be a sheet position",
            r"(direction|side) must be one of",
            r"scale must be (a ratio|positive)",
            r"radius_mm must be a positive",
            r"maps to .* on the sheet, outside view",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the parent view with analyze_drawing_views (a view must show "
            "the model), give a point on the part it shows, and retry; nothing "
            "was left on the sheet."
        ),
        patterns=(
            r"SOLIDWORKS did not add the (section|detail|projected) view",
            r"SOLIDWORKS did not sketch the (section line|detail circle)",
            r"SOLIDWORKS did not activate view",
            r"SOLIDWORKS gave no (model transform|outline)",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Drawing dimensions: points are model points [x, y, z] in mm on edges "
            "or vertices the view shows (list_edges): two for a distance or an "
            "angle, one on the circle or arc for a diameter, radius or hole "
            "callout. kind is horizontal, vertical, aligned, diameter, radius or "
            "angle; scheme baseline, chain or ordinate."
        ),
        patterns=(
            r"dimension needs (one point|two points) in points_mm",
            r"offset_mm must be a positive",
            r"(kind|scheme) must be one of",
            r"is on no edge in view",
            r"can't be added in a detail view",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the points with list_edges (a hole callout needs a point on the "
            "hole's edge as the view shows it) and the view with "
            "analyze_drawing_views; nothing was added."
        ),
        patterns=(
            r"SOLIDWORKS made no dimension from",
            r"SOLIDWORKS added no dimensions to view",
            r"SOLIDWORKS made no hole callout",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Auxiliary views: edge_point_mm is a model point [x, y, z] in mm on a "
            "straight edge the parent view shows as a line (list_edges); take it "
            "from a model, projected or section view, not a detail view."
        ),
        patterns=(
            r"auxiliary view needs a straight edge",
            r"auxiliary view can't be taken from a detail view",
            r"edge is seen end on in this view",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Balloons: layout is square, circular, top, bottom, left or right.",
        patterns=(r"layout must be one of",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Balloon a model view of an assembly or part; a view whose components "
            "are all ballooned gets no more (analyze_drawing_annotations lists "
            "them). For the auxiliary view, check the edge with list_edges."
        ),
        patterns=(
            r"SOLIDWORKS added no balloons to view",
            r"SOLIDWORKS gave no balloon options",
            r"SOLIDWORKS did not select the edge for the auxiliary view",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Use an entity ID of the open sketch: add_line and the other drawing "
            "tools return them, and every sketch edit lists the sketch's segments."
        ),
        patterns=(r"No sketch entity .* in the open sketch",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Sketch edits: entity IDs such as 'Line_1'; point_mm a sketch point "
            "[x, y] in mm; mode closest or corner (corner needs other); convert "
            "takes face_point_mm or edge_points_mm (model points); a fillet takes "
            "radius_mm, a chamfer distance_mm and angle_deg (0-90) or "
            "distance2_mm, not both."
        ),
        patterns=(
            r"Give angle_deg or distance2_mm, not both",
            r"angle_deg must be between 0 and 90",
            r"(radius_mm|distance_mm|distance2_mm) must be a positive number",
            r"must be a sketch entity ID",
            r"must be a sketch point \[x, y\]",
            r"mode must be 'closest' or 'corner'",
            r"other goes with mode 'corner' only",
            r"Give face_point_mm \(one face\) or edge_points_mm",
            r"edge_points_mm must be a list of model points",
            r"selects no (face|edge): give a model point",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the entities with the segments the last sketch edit listed: a "
            "trim needs a crossing or a corner, an extend another entity in the way, "
            "a fillet or chamfer two entities meeting at a corner with room for the "
            "size, a split a point on an open entity."
        ),
        patterns=(
            r"The (trim|extend|fillet|chamfer|split) changed nothing in the sketch",
            r"Convert entities added nothing new",
            r"SOLIDWORKS has no active sketch",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Give the full path of an existing .slddrt sheet format file.",
        patterns=(r"Sheet format file not found",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Sheet: paper_size A4-A0, A-E ('A4 portrait') or custom with width_mm "
            'and height_mm; scale a ratio such as "1:2"; projection first or '
            "third; format_file a .slddrt (its own size). Title block fields: "
            "title, drawing_number, drawn_by, date, checked_by, approved_by, "
            "revision, company (text)."
        ),
        patterns=(
            r"paper_size must be one of",
            r"A custom paper_size needs width_mm",
            r"width_mm and height_mm go with paper_size",
            r"projection must be one of",
            r"format_file must be a sheet format",
            r"A format_file sets its own size",
            r"Give at least one of paper_size",
            r"Unknown title block field",
            r"Give at least one title block field",
            r"title is the model's Description, but the sheet has no view",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Read the sheet back with analyze_drawing_views and retry; a property "
            "that does not read back may be linked or locked in the template."
        ),
        patterns=(
            r"SOLIDWORKS did not set the sheet as asked",
            r"reads back .*, not .* \(property",
            r"SOLIDWORKS gave no (current sheet|properties for the sheet)",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Name an equation the part has: list_equations gives each index and "
            "the name it sets (names match ignoring case)."
        ),
        patterns=(r"No equation (named|at index)",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            'Equations read "Name" = expression with names in double quotes, '
            'e.g. "Width" = 60 or "D1@Sketch1" = "Width" / 2. Give index or name; '
            "change an existing equation with edit_equation, and delete the "
            "equations that use a variable before the variable."
        ),
        patterns=(
            r'equation must read "Name" = expression',
            r"Give the equation's index or its name",
            r"index must be (a whole number|0 or more)",
            r"name must be an equation's name",
            r"already has an equation for",
            r"is used by .*; delete or edit those first",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "An equation file is a .txt file with one equation per line, e.g. "
            '"Depth"= 30; give its full path to link, or link: false to unlink.'
        ),
        patterns=(
            r"file_path is required to link",
            r"The equation file must be a \.txt file",
            r"No equation file at ",
            r" has no equations: write one per line",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the file opens and the part is not read-only, then link again.",
        patterns=(
            r"SOLIDWORKS did not link the equations to ",
            r"SOLIDWORKS kept the equations linked",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Save the open files, or find the missing ones with list_references, "
        "then pack again.",
        patterns=(
            r"Save these first; Pack and Go copies files as saved",
            r"file\(s\) the assembly uses are not on disk",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the folder is writable and the copies are not open, then "
        "pack into a new folder.",
        patterns=(
            r"SOLIDWORKS did not repoint ",
            r"still uses files outside ",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Give reference alone, or through_mm with one of reference, "
        "direction or to_mm.",
        patterns=(
            r"need through_mm: the point the axis passes",
            r"With through_mm give exactly one of reference",
            r"Give reference \('x', 'y' or 'z'\) for an axis",
            r"(through_mm|to_mm|direction) must be \[x, y, z\]",
            r"must not be zero length",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the part is open and not in a sketch, then create the axis "
        "again; list_features shows what was made.",
        patterns=(
            r"SOLIDWORKS did not select \S+ for the axis",
            r"SOLIDWORKS made no axis from the sketch line",
            r"SOLIDWORKS put the axis through ",
            r"SOLIDWORKS made the axis but its position can't be read",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check each quoted name with list_equations (global variables) and "
            "list_model_dimensions (dimensions such as 'D1@Sketch1'), and that no "
            "equation refers back to itself; the part is unchanged."
        ),
        patterns=(
            r"SOLIDWORKS refused the equation",
            r"SOLIDWORKS kept .* and did not apply",
            r"SOLIDWORKS did not delete equation",
            r"SOLIDWORKS returned no equation manager",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Surface finish: roughness (and roughness_min) as Ra in micrometres; "
            "machining required, prohibited or any; texts for method, allowance "
            "and sampling_length."
        ),
        patterns=(
            r"(roughness|roughness_min) must be a positive roughness",
            r"roughness_min must not be above roughness",
            r"machining must be one of: required, prohibited, any",
            r"(method|allowance|sampling_length) must be text",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Thermal loads: load_type temperature (degC), heat_power (W), "
            "heat_flux (W/m^2) or convection (W/m^2.K with ambient_c degC), on a "
            "thermal study (create_study study_type 'thermal'). Transient: "
            "set_thermal_transient with time_step_s above 0, total_time_s at "
            "least one step and at most 1000 steps, and initial_temperature_c, "
            "on a part."
        ),
        patterns=(
            r"load_type must be one of: temperature, heat_power",
            r"value must be (a number|a temperature above absolute zero|a "
            r"convection coefficient above 0)",
            r"convection needs ambient_c",
            r"ambient_c (applies to convection only|must be above absolute zero|"
            r"must be a number)",
            r"is not a thermal study; create one with",
            r"needs a temperature or convection \(add_thermal_load\)",
            r"needs .*a starting temperature \(set_thermal_transient",
            r"(total_time_s|time_step_s) must be a number of seconds above 0",
            r"total_time_s must be at least time_step_s",
            r"total_time_s / time_step_s is \d+ steps",
            r"initial_temperature_c must be (a number|a temperature above)",
            r"set_thermal_transient works on a part",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Fatigue: create_study study_type 'fatigue', then add_fatigue_event "
            "with a solved static study, whole cycles, loading fully_reversed, "
            "zero_based or ratio (loading_ratio -1 to below 1), scale above 0 and "
            "strength_reduction_factor above 0 to 1. The material needs an S-N "
            "curve: 7075-T6 (SN), Ductile Iron (SN) or Gray Cast Iron (SN)."
        ),
        patterns=(
            r"static_study must name the solved static study",
            r"cycles must be (a number|a whole number from 1)",
            r"loading must be one of: fully_reversed, zero_based, ratio",
            r"loading 'ratio' needs loading_ratio",
            r"loading_ratio (must be|applies to loading 'ratio' only)",
            r"scale must be (a number|above 0)",
            r"strength_reduction_factor must be",
            r"is not a fatigue study; create one with",
            r"is not a static study: a fatigue event cycles",
            r"needs a fatigue event \(add_fatigue_event\)",
            r"its material has no S-N curve \(NoSNCurve\)",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the motion timeline and component placement, then run the study again.",
        patterns=(
            r"SOLIDWORKS could not (set|restore) motion time",
            r"SOLIDWORKS did not place .* at .* s",
            r"The component's placement could not be read",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Give a component name, local point_mm and optional assembly reference_mm as finite XYZ triples in mm. Omit samples or give an integer from 2 to 1000.",
        patterns=(
            r"component must name the component to trace",
            r"Motion trace coordinates must be finite",
            r"\b(point_mm|reference_mm) must be a model point",
            r"\bsamples must be a whole number from 2 to 1000",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Motion: create_motion_study on an assembly (duration_s above 0 to "
            "600, gravity -x..+z or null), add_motion_motor with a free "
            "component and a point on its face (cylindrical for rotary, flat "
            "for linear), plus its motion's fields: constant speed_rpm / "
            "speed_mm_s, distance distance_deg / distance_mm and duration_s, "
            "oscillating amplitude_deg / amplitude_mm and frequency_hz; "
            "add_motion_spring between faces of two components "
            "(stiffness_n_mm above 0, free_length_mm 0 or more), "
            "add_motion_force on a flat face (non-zero force_n), "
            "add_motion_torque on a cylindrical face (non-zero torque_n_m), "
            "add_motion_damper (damping_n_s_mm above 0), "
            "run_motion_study, then get_motion_results with component names."
        ),
        patterns=(
            r"name must name the motion study",
            r"duration_s must be a number above 0",
            r"gravity must be one of: -x, \+x",
            r"component must name the component the motor drives",
            r"motor_type must be 'rotary' or 'linear'",
            r"motion must be 'constant', 'distance' or 'oscillating'",
            r"relative_to must name another component",
            r"A (constant|distance|oscillating) (rotary|linear) motor takes",
            r"(speed_rpm|speed_mm_s) must be a non-zero speed",
            r"distance_(deg|mm) must be a non-zero distance",
            r"start_s must be 0 to",
            r"duration_s must be above 0 and at most",
            r"amplitude_(deg|mm) must be above 0",
            r"frequency_hz must be above 0",
            r"is not flat: a linear motor moves",
            r"face_point_mm must be",
            r"is not cylindrical: a rotary motor goes on a cylindrical face",
            r"is fixed, so a motor cannot move it",
            r"is not a Motion Analysis study",
            r"components must name one or more components",
            r"max_samples must be a whole number from 2",
            r"component_[ab] must name a component the spring joins",
            r"component_a and component_b must be two components",
            r"stiffness_n_mm must be a number above 0",
            r"free_length_mm must be a length from 0",
            r"face_point_[ab]_mm must be",
            r"component must name the component the force pushes",
            r"force_n must be a non-zero number",
            r"is not flat: a force acts along a flat face",
            r"component must name the component the torque turns",
            r"torque_n_m must be a non-zero number",
            r"not cylindrical: a torque turns about",
            r"component_[ab] must name a component the damper joins",
            r"damping_n_s_mm must be a number above 0",
            r"(create_motion_study|add_motion_motor|add_motion_spring|"
            r"add_motion_force|add_motion_torque|add_motion_damper|"
            r"run_motion_study|get_motion_results|trace_motion_point) works on an assembly",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Break views take two model points apart along the view (vertical "
            "lines: its width; horizontal: its height) and a style straight, "
            "zigzag, curve, small_zigzag or jagged; crop_view a model point and "
            "a radius, once per view; add_centerlines needs shafts or holes seen "
            "side-on (end-on ones take auto_center_marks). Weld symbols: a "
            "model point on an edge, a known symbol, side arrow, other or both; "
            "datum targets like 'A1'; layers need a new name and colour [r, g, b]."
        ),
        patterns=(
            r"from_mm and to_mm land on the same",
            r"(from_mm|to_mm) must be a model point",
            r"style must be one of",
            r"is already cropped",
            r"added no centerline to view",
            r"edge_point_mm must be a model point",
            r"symbol must be one of",
            r"side must be one of: arrow, other, both",
            r"(size|length) must be (text or a number|a finite number)",
            r"(field_weld|all_around|visible|current) must be true or false",
            r"label must be a datum letter and target number",
            r"color must be \[r, g, b\]",
            r"name must be 1 to 64 characters",
            r"The drawing already has a layer",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "scale_body takes a factor 0.001 to 1000 (or three) about the origin "
            "or centroid; rename_sheet a new, unused name; reorder_sheets every "
            "sheet once; add_general_table rows of equal length and a sheet point."
        ),
        patterns=(
            r"factor(\[\d\])? must be (a number from 0\.001|one number or three)",
            r"about must be 'origin' or 'centroid'",
            r"scale_body works on a part",
            r"order must (list the drawing|name every sheet once)",
            r"new_name must be a sheet",
            r"rows(\[\d+\](\[\d+\])?)? must be (a list|text or a number)",
            r"Every row must have the same number of cells",
            r"A table holds at most",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Motion studies: make one with create_motion_study; name one the "
            "assembly has; run_motion_study before reading results."
        ),
        patterns=(
            r"No motion study named",
            r"Motion study .* has no results; call run_motion_study",
        ),
    ),
    ErrorRule(
        error_type="motion_unavailable",
        hint=(
            "Motion Analysis needs SOLIDWORKS Motion (Premium or Simulation) "
            "with the SOLIDWORKS Motion add-in on under Tools > Add-ins."
        ),
        patterns=(r"did not make the study Motion Analysis",),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Flow projects: create one with create_flow_project; name one the "
            "part has; run_flow_project before reading results."
        ),
        patterns=(
            r"The part has no flow project",
            r"No flow project named",
            r"The flow project has no results",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Flow Simulation: save the part first; condition inlet_/outlet_ "
            "velocity, volume_flow or mass_flow, or environment_, static_ or "
            "total_pressure, value above 0 in SI; goal parameter and calculate "
            "(none for flows); a run needs a pressure opening and a goal."
        ),
        patterns=(
            r"Save the part first .*Flow Simulation keeps",
            r"name must be the new flow project's name",
            r"template must be a \.fwp path",
            r"No Flow Simulation template at",
            r"already has a flow project named",
            r"condition must be one of: inlet_mass_flow",
            r"value must be a number above 0 \((kg/s|m\^3/s|m/s|Pa)\)",
            r"parameter must be one of: static_pressure",
            r"calculate must be one of: minimum",
            r"is a total over the faces: leave calculate out",
            r"The flow project needs",
            r"works on a part or an assembly",
            r"The active SOLIDWORKS document is not",
            r"quantities must be a list of: pressure",
            r"points_mm\[\d+\] must be a model point",
            r"points_mm takes at most",
            r"temperature_k (must be a fluid temperature|applies to inlets)",
            r"solid_material must name a solid",
            r"Flow Simulation has no solid material",
            r"Conduction in solids needs a solid_material",
            r"kind must be one of: power",
            r"value must be a non-zero number",
            r"conduction must be true or false",
            r"Give velocity_mps, pressure_pa and/or temperature_k",
            r"velocity_mps must be \[vx, vy, vz\]",
            r"pressure_pa must be an absolute pressure",
            r"temperature_k must be from 1 to 5000 K",
            r"level must be a whole number from 1 to 7",
            r"plane must be one of: xy, yz, xz",
            r"offset_mm must be the plane's position",
            r"bounds_mm must be \[u_min, u_max, v_min, v_max\]",
            r"pixels must be a whole number from 8",
            r"output_path must be (a \.png file path|an absolute path)",
            r"The plane does not cut the fluid",
            r"face_points_mm must be one or more model points",
            r"thickness_mm must be from",
            r"is not flat: a lid goes on the flat face",
            r"has no opening to close",
            r"add_flow_lids works on a part",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the faces (list_faces: inner faces of the lids) and the "
            "project; a failed solve names Flow Simulation's reason."
        ),
        patterns=(
            r"Flow Simulation (refused|did not|set |could not)",
            r"Reading the flow results took over",
            r"The lid on the face at .* is wrong",
            r"SOLIDWORKS did not copy the outline",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the faces (list_faces) and the study (list_studies), then retry.",
        patterns=(
            r"SOLIDWORKS did not (add|set) the (temperature|heat power|heat flux|"
            r"convection)",
            r"SOLIDWORKS set the (temperature|heat power|heat flux|convection) to",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "3-point arc: start_mm, end_mm and through_mm, three different sketch "
            "points [x, y] in mm not on one line; an open sketch."
        ),
        patterns=(
            r"(start_mm|end_mm|through_mm) must be a sketch point \[x, y\] in mm",
            r"must be three different points not on one line",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Close and reopen the sketch, then draw the arc again.",
        patterns=(
            r"SOLIDWORKS did not add the arc",
            r"SOLIDWORKS added an arc .* mm long, not the",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Use distinct mold and core names from list_components in an active assembly. Scale must exceed -100 percent.",
        patterns=(
            r"mold_component (must|cannot)",
            r"Mold component .* must be a resolved part",
            r"scale_percent must be finite",
            r"scale_about must be centroid",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the mold part for changes and confirm that the cores intersect it.",
        patterns=(
            r"Cannot edit mold component",
            r"No new Cavity feature appeared",
            r"Cannot measure the mold part volume",
            r"Cavity .* did not reduce the mold volume",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Component patterns: components as list_components names them; a "
            "point on a component edge (assembly mm); count 2+; spacing and angle "
            "above 0; an open assembly."
        ),
        patterns=(
            r"(edge_point_mm|axis_edge_point_mm) must be a point \[x, y, z\] in mm on an edge",
            r"count must be a whole number from 2",
            r"(spacing_mm|angle_deg) must be above 0",
            r"plane must be a plane's name",
            r"(pattern_components_linear|pattern_components_circular|mirror_components) "
            r"needs an active assembly",
            r"is on no edge: give a point on an edge of a component",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="list_components gives the names; planes are 'Front Plane', 'Top Plane', 'Right Plane' or a reference plane.",
        patterns=(r"No plane named .*; use 'Front Plane'",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the edge and components (list_components) and try again.",
        patterns=(
            r"SOLIDWORKS did not (make the (linear|circular) component pattern|mirror "
            r"the components|select component)",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Intersection curve: face_points_mm, a model point [x, y, z] in mm on "
            "each face (list_faces); the open sketch's plane must cut them."
        ),
        patterns=(
            r"face_points_mm must be one or more model points",
            r"The sketch plane does not cut those faces",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Close and reopen the sketch, then try again.",
        patterns=(r"SOLIDWORKS did not select the face at",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Model notes: text, position_mm a model point [x, y, z] in mm, "
            "face_point_mm on a face (list_faces); an open part or assembly."
        ),
        patterns=(
            r"text must be the note's words",
            r"(position_mm|face_point_mm) must be a model point \[x, y, z\] in mm\.",
            r"name must be an annotation's name",
            r"needs an active part or assembly; on a drawing use add_note",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="list_model_annotations gives the annotations' names.",
        patterns=(r"No annotation named .*; the model has",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Use feature or sketch names. For linear dimensions use center, min or max on arc ends.",
        patterns=(
            r"features must be a nonempty list of feature",
            r"arc_condition needs",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Inspect the drawing before retrying. The operation may have added dimensions.",
        patterns=(
            r"Arc condition failed",
            r"Cannot verify (existing|imported) dimensions",
            r"Cannot remove imported dimension",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="analyze_drawing_annotations lists each annotation's name and view.",
        patterns=(r"No annotation named .*; the drawing has",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "edit_drawing_annotation: name (and view when names repeat) plus a "
            "note's text, a dimension's prefix, suffix, callout_above or "
            "callout_below, or position_mm [x, y] on the sheet. A dimension's "
            "value follows the model (set_dimension). set_drawing_view_exploded "
            "needs an exploded view in the assembly (add_explode_step, saved)."
        ),
        patterns=(
            r"Give x_mm and y_mm together",
            r"name must name it, as analyze_drawing_annotations lists it",
            r"view must name it, as analyze_drawing_annotations lists it",
            r"text must be the note's new words",
            r"position_mm must be \[x, y\] in mm from the sheet",
            r"is not a dimension text part",
            r"(prefix|suffix|callout_above|callout_below) must be text",
            r"Nothing to change: give text \(a note\), position_mm",
            r"Several views have an annotation named",
            r"is a .*: text edits a note",
            r"is a .*: prefix, suffix and callouts are a dimension's",
            r"did not explode: its model has no exploded view",
            r"exploded must be true \(explode\) or false",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Rebuild the model (rebuild_model) and try again.",
        patterns=(
            r"SOLIDWORKS did not (select the face for the note|add the note|"
            r"delete annotation)",
            r"added the note but (it does not read back|did not attach it)",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Printing: sheets 'all', 'current' or [first, last]; copies 1-99; an "
            "installed printer; output_file (a full path in an existing folder) "
            "for a printer that prints to a file."
        ),
        patterns=(
            r"sheets must be \"all\", \"current\" or \[first, last\]",
            r"copies must be a whole number from 1 to 99",
            r"printer must be a printer's name",
            r"output_file must be a full file path",
            r"output_file's folder .* does not exist",
            r"prints to a file: give output_file",
            r"sheets applies to drawings",
            r"asks for more sheets than the drawing's",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Give one of the installed printers the error lists.",
        patterns=(r"No (printer named .*|default printer); installed:",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the printer is ready; Microsoft Print to PDF writes files.",
        patterns=(
            r"SOLIDWORKS gave no print specification",
            r"did not write .*; check the printer prints to a file",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "References: full paths of .sldprt, .sldasm or .slddrw files that "
            "exist; old and new of the same type; list_references gives the "
            "current paths."
        ),
        patterns=(
            r"(document_path|old_reference|new_reference) must be (the full path|an "
            r"absolute path|a \.sldprt)",
            r"(document_path|new_reference) .* does not exist",
            r"old_reference and new_reference must be the same file type",
            r"Invalid reference batch|save_references requires",
            r"new_reference must be a different file",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="list_references gives the paths the document references.",
        patterns=(r"does not reference .*; it references",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check list_references before retrying. Close same-named files to see stored paths.",
        patterns=(r"Reference batch failed",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check write access to the assembly and its modified parts. Inspect any remaining unsaved documents.",
        patterns=(r"Assembly save failed",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Close the document (close_model), then replace the reference.",
        patterns=(
            r"is open in SOLIDWORKS; close it",
            r"SOLIDWORKS did not replace .* with .* in",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            'Colours: color "#RRGGBB" or [r, g, b] 0-255 ("none" removes a body\'s '
            "or face's); scope part, body or face with point_mm on it; "
            "transparency 0 to 1; an open part."
        ),
        patterns=(
            r"color must be \"#RRGGBB\"",
            r"transparency must be from 0",
            r"scope must be one of: part, body, face",
            r"point_mm must be a point \[x, y, z\] in mm on the (body|face)",
            r"A part always has a colour",
            r"set_appearance needs an active part",
            r"is not a face of the active part \(use a face_id",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Rebuild the part (rebuild_model) and try again.",
        patterns=(r"SOLIDWORKS did not (set|remove) the (part|body|face)'s colour",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Open an assembly first; give component names as list_components "
            "lists them."
        ),
        patterns=(
            r"components must be a list of component names",
            r"get_component_mass_properties needs an active assembly",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Use list_components for the assembly's component names.",
        patterns=(r"No component named .*; the assembly has",),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Use one of the configurations the error lists (list_configurations on the part).",
        patterns=(r"has no configuration named .*; it has:",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Component configuration: component from list_components, "
            "configuration from the part's list_configurations; an open assembly "
            "with the component resolved."
        ),
        patterns=(
            r"configuration must name one of the file's configurations",
            r"configuration is required",
            r"set_component_configuration needs an active assembly",
            r"file is not loaded \(suppressed or lightweight\)",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Rebuild the assembly and try set_component_configuration again.",
        patterns=(
            r"SOLIDWORKS did not switch .* to '",
            r"was inserted showing .*, not '",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Saved poses: save the assembly once (save_file) before "
            "verify_configuration_poses; tolerance_mm is a positive number."
        ),
        patterns=(
            r"The assembly has never been saved: save it first",
            r"tolerance_mm must be a positive number",
            r"verify_configuration_poses needs an active assembly",
            r"flip turns the mate over in every configuration",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the assembly saves and opens by hand (save_file, close_model, "
            "open_model), then try verify_configuration_poses again."
        ),
        patterns=(r"Could not (save|close|reopen) .* to check its poses",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Another mate or an equation may hold the value; list_mates and "
            "list_equations show what drives it."
        ),
        patterns=(r"was set to \S+ but reads back .*:",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Rebuild the assembly (rebuild_model) and check its components load.",
        patterns=(
            r"SOLIDWORKS gave no mass properties for the assembly",
            r"The assembly has no components to measure",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Open a part or assembly; give mass_kg (> 0) and/or "
            "center_of_mass_mm [x, y, z], or clear=true on its own."
        ),
        patterns=(
            r"clear removes both overrides",
            r"Give mass_kg, center_of_mass_mm or both",
            r"mass_kg must be a positive number of kilograms",
            r"center_of_mass_mm must be \[x, y, z\] in millimetres",
            r"mass overrides belong to parts and assemblies",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "A part has one bounding box: delete the one named with "
            "delete_feature, or leave out plane for the best fit."
        ),
        patterns=(
            r"The part already has a bounding box",
            r"The bounding box plane is a plane's name",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Use list_features for the part's plane names, e.g. 'Top Plane'.",
        patterns=(r"No reference plane named '",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Build a solid body first; to fit to a plane, give a plane's name "
            "('Top Plane') or leave it out for the best fit."
        ),
        patterns=(
            r"SOLIDWORKS did not add the bounding box",
            r"SOLIDWORKS added .* but its size did not read back",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Open a part or assembly; give the plane's name ('Front Plane') "
            "and offset_mm as a number."
        ),
        patterns=(
            r"The section plane is a plane's name",
            r"The section offset_mm must be a number",
            r"a section cut shows a part or an assembly",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Rebuild the model (rebuild_model) and show the section again.",
        patterns=(
            r"SOLIDWORKS gave no section view settings",
            r"SOLIDWORKS did not (show|keep|take) the section",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Open a part or assembly; orientation is a standard view (front ... "
            "trimetric), display_mode one of wireframe, hidden_lines_removed, "
            "hidden_lines_visible, shaded, shaded_with_edges."
        ),
        patterns=(
            r"orientation must be one of: front",
            r"display_mode must be one of: wireframe",
            r"the view turns a part or an assembly",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Click in the SOLIDWORKS window so the model has a view, then try again.",
        patterns=(
            r"SOLIDWORKS did not set the view",
            r"SOLIDWORKS gave no active view for the model",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Name a library appearance (find_appearances lists them), with its "
            "folder when several share the name; give point_mm on the body or face "
            "for those scopes and none for the part."
        ),
        patterns=(
            r"point_mm picks a body or face; leave it out",
            r"point_mm \(three numbers, mm\) picks the",
            r"names \d+ appearances \(",
            r"appearance is a name; leave it out",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "find_appearances lists the library; list_appearances what the part "
            "carries."
        ),
        patterns=(
            r"No appearance '.*' in the library",
            r"There is no appearance file",
            r"The part carries no appearance",
            r"appearance library has no \.p2m files",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the point is on the body or face (list_faces), then apply again; "
            "list_appearances shows what the part carries."
        ),
        patterns=(
            r"SOLIDWORKS would not take the (part|body|face) for the appearance",
            r"SOLIDWORKS did not apply .* to the (part|body|face)",
            r"SOLIDWORKS did not remove the appearance",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Parts and assemblies convert to step, iges, stl, parasolid, sat, 3mf, "
            "amf, ifc, vda, glb or jpg; drawings to pdf, dwg or jpg. A target_file "
            "must carry the format's extension."
        ),
        patterns=(
            r"target_format must be one of: ",
            r"is not a SolidWorks part, assembly or drawing \(",
            r"A drawing exports to .*, not ",
            r"is for drawings; a (part|assembly) cannot export it",
            r"target_file must end in ",
            r"files match; at most \d+ per batch_export",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Give the full path of an existing file or folder; file_patterns "
            "decides which files a folder offers (*.sldprt, *.sldasm, *.slddrw)."
        ),
        patterns=(
            r"^There is no (file|folder) ",
            r"No SolidWorks files match ",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Open the file with open_model to see why SolidWorks refuses it (a "
            "missing reference, a newer version, a PDM file not checked out), "
            "then export it with an export_* tool."
        ),
        patterns=(
            r"SOLIDWORKS wrote nothing to ",
            r"Could not (open|export) .*\.sld(prt|asm|drw)",
            r"No file was exported to ",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Give 1 to 100 rays, each with origin_mm and direction as three "
            "numbers (mm), the direction not zero."
        ),
        patterns=(
            r"ray \d+ (origin_mm|direction) must",
            r"rays needs at least one ray",
            r"rays takes at most \d+ rays",
            r"ray \d+ needs origin_mm and direction",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "analysis_type is draft or thickness. A draft needs pull_direction "
            "(three numbers, not zero) and min_draft_deg between 0 and 90; "
            "min_thickness_mm must be positive; limit is 1 to 500."
        ),
        patterns=(
            r"analysis_type must be one of",
            r"A draft analysis needs pull_direction",
            r"pull_direction must (be three numbers|not be zero)",
            r"min_draft_deg must be between",
            r"min_thickness_mm must be greater than",
            r"^limit must be between 1 and [0-9]+",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Give density_kg_m3 (or based_on a library material), positive values, "
            "a Poisson's ratio below 0.5 and a library name, not a path. A library "
            "SOLIDWORKS or the user wrote is never changed: name another one, or "
            "set replace to overwrite a material of the same name."
        ),
        patterns=(
            r"density_kg_m3 is required unless based_on",
            r"has no density; give density_kg_m3",
            r"Unknown material propert",
            r"poisson_ratio must be between 0 and 0\.5",
            r"(density_kg_m3|elastic_modulus_mpa|shear_modulus_mpa|yield_strength_mpa"
            r"|tensile_strength_mpa|thermal_conductivity_w_mk|specific_heat_j_kgk"
            r"|thermal_expansion_per_k) must be",
            r"library is a library name, not a path",
            r"was not written by this server, so it is left alone",
            r"already holds a material .*; set replace",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Use list_available_materials for the exact material and library names; "
            "delete_material only reaches libraries create_material wrote."
        ),
        patterns=(
            r"based_on material .* is not in any configured library",
            r"There is no library '",
            r"The library '.*' has no material",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Assign a material with set_material (list_available_materials gives "
            "the names), then read its properties again. A material whose library "
            "was moved or deleted needs that library back in a configured folder."
        ),
        patterns=(
            r"The part has no material assigned",
            r"is not in any configured material library",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Set a custom material folder in SOLIDWORKS (Options > File Locations > "
            "Material Databases). If the material was written but not assigned, "
            "call set_material with its name and library."
        ),
        patterns=(
            r"No custom material folder is configured",
            r"to the library .* but could not assign it",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Rebuild the part (rebuild_model), then remove the material again.",
        patterns=(r"SOLIDWORKS did not remove the material",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Rebuild the model (rebuild_model) and set the override again.",
        patterns=(
            r"SOLIDWORKS (did not keep|refused) the mass override",
            r"SOLIDWORKS gave no mass (properties for the model|override options)",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "View layout: position_mm a sheet point [x, y] in mm; direction "
            "horizontal, vertical or none; to_view another view; scale '2:1', a "
            "number or 'sheet'."
        ),
        patterns=(
            r"position_mm must be a sheet point",
            r"to_view must be another view",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Read the views with analyze_drawing_views; a projected view stays in "
            "line with its parent (break_alignment or direction 'none' frees it)."
        ),
        patterns=(
            r"SOLIDWORKS did not move view",
            r"SOLIDWORKS did not align view",
            r"SOLIDWORKS did not remove the alignment of view",
            r"SOLIDWORKS did not (put view .* back on the sheet scale|set view .* to)",
            r"SOLIDWORKS gave no position for view",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Sketch text: one line of characters, x and y as numbers in sketch mm, "
            "height above 0 mm, a font name, bold and italic true or false."
        ),
        patterns=(
            r"text must be (some characters to write|one line of at most)",
            r"height must be above 0 and at most",
            r"font must be a font name",
            r"(bold|italic) must be true or false",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Open a sketch with create_sketch, then add the text; try a common "
            "font such as Arial."
        ),
        patterns=(
            r"SOLIDWORKS did not add the sketch text",
            r"did not give its format, so its height and font were not set",
            r"has no outline edges to extrude",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Give a model point on an edge the view shows (list_edges); the symbol "
            "attaches to it."
        ),
        patterns=(
            r"SOLIDWORKS did not add the surface finish symbol",
            r"did not attach it to the edge",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Revisions: a description of what changed; revision a short label "
            "not yet in the table (or leave it out for the next one); date as "
            "YYYY-MM-DD."
        ),
        patterns=(
            r"description must say what changed",
            r"revision must be a short label",
            r"date must be YYYY-MM-DD",
            r"approved must be text",
            r"Revision .* is already in the table",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the drawing with list_revisions; the revision table template "
            "comes with SOLIDWORKS (lang\\english\\standard revision block.sldrevtbt)."
        ),
        patterns=(
            r"SOLIDWORKS did not (insert the revision table|add the revision)",
            r"revision table template .* was not found",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="export_parasolid writes .x_t or .x_b; export_3mf .3mf; export_sat .sat; "
        "export_amf .amf; export_ifc .ifc; export_vda .vda.",
        patterns=(
            r"file_path must (be a path ending|end) in \.(x_t|3mf|sat|amf|ifc|vda)",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the folder can be written and a part or assembly is active "
            "(get_model_info), then export again."
        ),
        patterns=(
            r"SOLIDWORKS did not write",
            r"does not read as a Parasolid text file",
            r"is not a 3MF package|holds no 3D model|3MF file holds no mesh",
            r"[Tt]he 3MF (file|transform)|A 3MF (mesh|triangle)|3MF object|3MF model",
            r"STL export failed for|STL preference",
            r"does not read as (ACIS text|IFC|VDA-FS)",
            r"is not an AMF file|AMF file holds no mesh",
        ),
    ),
    ErrorRule(
        error_type="excel_unavailable",
        hint=(
            "Design tables are Excel sheets inside the part: install and license "
            "Microsoft Excel, or set each configuration's values with "
            "add_configuration and set_dimension (configurations) instead."
        ),
        patterns=(r"design tables need Microsoft Excel",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Design tables: parameters are dimension full names "
            "(list_model_dimensions); each row a configuration and one value (mm) "
            "per parameter; cells change existing rows, add_rows adds new ones; "
            "read_design_table shows the table."
        ),
        patterns=(
            r"parameters must list dimension full names",
            r"Each parameter (must be a dimension full name|may be listed once)",
            r"(rows|add_rows) must list rows such as",
            r"Each of (rows|add_rows) must be an object",
            r"Row .* needs \d+ value\(s\)",
            r"Each configuration may have one row",
            r"cells must map configurations to values",
            r"must be a number in mm",
            r"Give cells to change or add_rows",
            r"No (row|parameter) .* in the design table",
            r"already has a row",
            r"The part (has no|already has a) design table",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Read the table back with read_design_table and the values with "
            "get_dimension (configuration); a value the part can't take does not "
            "read back."
        ),
        patterns=(
            r"SOLIDWORKS did not make configuration",
            r"in .* reads .* mm, not .* mm",
            r"SOLIDWORKS did not (select|delete) the design table",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Give the full path of an existing STEP, IGES or Parasolid file.",
        patterns=(r"No file to import at",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "import_model reads .step, .stp, .igs, .iges, .x_t and .x_b files "
            "(open_model opens SOLIDWORKS files); save_as is a .sldprt for a part "
            "or .sldasm for an assembly."
        ),
        patterns=(
            r"Invalid import body",
            r"is not a file import_model reads",
            r"file_path must be the path of a STEP",
            r"save_as must be a \.sldprt or \.sldasm path",
            r"imported as an? \w+, so save_as needs",
            r"is not a DXF or DWG file",
            r"file_path must be the path of a \.dxf",
            r"unit must be one of: mm, cm, m, in, ft",
            r"save_as must be a \.sldprt path",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Open the file in SOLIDWORKS by hand to see the translator's message; "
            "a file of surfaces only imports with no solid bodies."
        ),
        patterns=(
            r"Export check |Import body removal |Invalid STL ",
            r"SOLIDWORKS could not import",
            r"opened the file but not as a part or assembly",
            r"imported with no solid bodies",
            r"imported with no sketch",
            r"did not take the import settings",
            r"gave no import settings for",
            r"did not import the file into a part",
            r"SOLIDWORKS did not save the import",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Use a sheet name list_sheets reports, e.g. 'Sheet1'.",
        patterns=(r"No sheet named .* in the drawing",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Sheets: a name from list_sheets; a new sheet's name must be free; "
            "add_sheet takes a standard paper_size (set a custom one with "
            "update_sheet_format); a drawing keeps at least one sheet."
        ),
        patterns=(
            r"must be a sheet's name",
            r"already has a sheet named",
            r"add_sheet takes a standard paper_size",
            r"A drawing keeps at least one sheet",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the sheets with list_sheets and try again.",
        patterns=(
            r"SOLIDWORKS did not add the sheet",
            r"SOLIDWORKS did not (activate|select|delete) sheet",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Use component names list_components reports, and step and view "
            "names list_explode_steps reports."
        ),
        patterns=(
            r"No (component|explode step|exploded view) named .*; the assembly has",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Explode steps: components by instance name, axis x, y, z, -x, -y or "
            "-z, distance_mm positive; set_exploded needs a step first."
        ),
        patterns=(
            r"components must list instance names",
            r"Each component must be an instance name",
            r"axis must be one of: x, y, z, -x, -y, -z",
            r"name must be an explode step's name",
            r"exploded must be true \(explode\) or false",
            r"view must be an exploded view's name",
            r"has no exploded view yet",
            r"already has explode steps; delete them",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Check the assembly's planes (Right, Top and Front Plane give the "
            "axes) and the components with list_components, then try again."
        ),
        patterns=(
            r"SOLIDWORKS did not (add the explode step|select component|delete explode step)",
            r"The assembly has no .* to explode along",
            r"The explode step did not move",
            r"SOLIDWORKS did not (explode|collapse) the view",
            r"SOLIDWORKS did not explode the assembly",
            r"SOLIDWORKS did not add an exploded view",
            r"but it is not the current, empty view",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Use a display state name list_display_states reports.",
        patterns=(r"No display state named .*; the configuration has",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Display states: give a non-empty name that the active "
            "configuration does not have yet; they work on parts and assemblies."
        ),
        patterns=(
            r"must be a display state name",
            r"Display state '.*' already exists",
            r"display states belong to parts and assemblies",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the display states with list_display_states and try again.",
        patterns=(r"SOLIDWORKS did not (add|rename|apply) display state",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "The configuration was added but not as a child; delete it with "
            "delete_configuration and try again."
        ),
        patterns=(r"but not as a child of",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the retained names with list_components before retrying the remaining items.",
        patterns=(r"Component batch stopped",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the subassembly path, active configuration and write access. Inspect the mate list before retrying.",
        patterns=(r"Subassembly operation failed",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Use a saved subassembly instance from list_components or give 1 to 100 batch items.",
        patterns=(
            r"Expected a saved subassembly",
            r"Expected 1 to 100 component items",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Use distinct names from list_components and a distance or angle from list_mates. Give 2 to 100 steps.",
        patterns=(r"Invalid clearance or sweep",),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint="Check the mate value and flip with list_mates before moving anything else. Resolve components and rebuild the assembly.",
        patterns=(
            r"Clearance unavailable",
            r"Mate sweep failed",
            r"Mate restoration failed",
        ),
    ),
    ErrorRule(
        error_type="not_found",
        hint="Use a mate name list_mates reports, e.g. 'Distance1'.",
        patterns=(r"No mate named .* in the assembly",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Mates: name from list_mates; distance_mm (zero or more) for a "
            "distance mate, angle_deg (up to 180) for an angle mate, or flip; "
            "at least one, and not a distance and an angle together."
        ),
        patterns=(
            r"name must be a mate's name",
            r"Give distance_mm, angle_deg or flip: nothing to change",
            r"A mate is a distance or an angle: give one, not both",
            r"distance_mm must be zero or more",
            r"angle_deg must be at most 180 degrees",
            r"is an? \w+ mate: only an? (distance|angle) mate takes",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "The other mates fix the component where this change would move it: "
            "check them with list_mates, delete or change the one in the way, "
            "then try again."
        ),
        patterns=(
            r"could not be rebuilt with mate .* changed",
            r"SOLIDWORKS (did not select|did not delete) mate",
            r"SOLIDWORKS gave no dimension for mate",
        ),
    ),
    ErrorRule(
        error_type="feature_not_built",
        hint=(
            "The cut removed nothing (or was not built), so nothing was kept. A "
            "revolved cut needs a closed profile overlapping the part and a "
            "centreline in the same sketch; a swept cut's profile must be closed "
            "and sit at the path's start; a lofted cut's profiles must each be "
            "closed, on their own planes, listed in order, and pass through the "
            "part."
        ),
        patterns=(
            r"built Cut-(Revolve|Sweep|Loft)\d* but it changed neither",
            r"did not build the feature\. (The sketch needs a closed profile|"
            r"The profile must be closed|Each profile must be a closed)",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Cuts: angle_deg more than 0 and up to 360; sketches by name as the "
            "tree shows them (close each first); a swept cut takes a path and a "
            "profile or circular_diameter_mm, not both; a lofted cut takes two "
            "or more profiles in order."
        ),
        patterns=(
            r"angle_deg must be more than 0 and at most 360",
            r"must be a sketch's name",
            r"Give profile or circular_diameter_mm, not both",
            r"profile and the path must be different sketches",
            r"profiles must list two or more closed profile sketches",
            r"Each profile sketch may be listed once",
            r"No sketch .* for the (revolved|swept|lofted) cut",
            r"There is no (sketch to revolve|profile sketch for the swept cut)",
            r"The sketch .* could not be selected",
        ),
    ),
    ErrorRule(
        error_type=OPERATION_FAILED,
        hint=(
            "Wrap: draw closed contours on a plane facing the face so they "
            "project onto it (Top Plane over a cylinder lying along z), give a "
            "point on that face, and try reverse."
        ),
        patterns=(
            r"built Wrap\d* but it (changed neither|split no face)",
            r"SOLIDWORKS did not build the wrap",
            r"changed the volume by .* the wrong way",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Wrap: kind 'emboss', 'deboss' or 'scribe', a positive thickness_mm, "
            "a face as a face_id or [x, y, z] point in mm, and a closed sketch "
            "(close it first)."
        ),
        patterns=(
            r"kind must be 'emboss', 'deboss' or 'scribe'",
            r"in face is neither a face_id",
            r"no sketch to wrap|No sketch .* to wrap",
        ),
    ),
    ErrorRule(
        error_type="feature_not_built",
        hint=(
            "SolidWorks built the feature but it changed nothing, so it was "
            "deleted. A shell needs faces of the part and a wall thinner than "
            "half its thinnest size; a draft needs the faces next to its "
            "neutral face or plane; a rib needs an open line that reaches the "
            "walls at both ends (try reverse_material or direction 'normal'). "
            "A linear pattern whose instances fall off the part changes nothing: "
            "give reverse to run it the other way."
        ),
        patterns=(
            r"changed neither the volume nor the body count",
            r"SOLIDWORKS did not build the feature",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Shell: thickness_mm thinner than half the part's thinnest size. "
            "Draft: faces and a neutral planar face or plane name, angle_deg "
            "between 0 and 90. Rib: thickness_mm and a sketch holding an open "
            "line (close the sketch first). Linear pattern: feature names as the "
            "tree shows them, a point on a straight edge or an axis or plane "
            "name, count of 2 or more. Holes: ISO sizes (M3, M6...), centres on "
            "one flat face; simple holes through or blind, counterbores and "
            "countersinks through, tapped holes blind. A cosmetic thread goes on "
            "a circular edge (a shaft's end or a hole's rim). Combine: one point "
            "per body (two or more for add and common; main_body and the bodies "
            "to take away for subtract). Split: a plane through a body. Faces are face_ids "
            "from list_faces "
            "or [x, y, z] points on them, in mm."
        ),
        patterns=(
            r"leaves no hollow",
            r"neutral face cannot also be a face to draft",
            r"neutral must be a planar face",
            r"angle_deg must be below 90",
            r"direction must be 'parallel' or 'normal'",
            r"no sketch for the rib|No sketch .* for the rib",
            r"in (faces|faces_to_remove) is neither a face_id",
            r"(faces|faces_to_remove) must be a non-empty list",
            r"features must be a non-empty list of feature names",
            r"count2? must be (a whole number|at most)",
            r"direction2? must be a point \[x, y, z\]",
            r"second direction needs direction2, count2 and spacing2_mm",
            r"not straight; a linear pattern runs along",
            r"No feature named .* to pattern",
            r"No reference axis or plane named .* to pattern along",
            r"hole_type must be one of",
            r"size must be an ISO metric size",
            r"hole takes end",
            r"hole takes (diameter_mm|size)",
            r"thread_depth_mm (applies to a tapped hole|.* must be shallower than the hole)",
            r"points (must be a non-empty list of \[x, y, z\] hole centres|takes at most)",
            r"hole centre must be an \[x, y, z\] point",
            r"centres must all lie on one planar face",
            r"Holes go on a planar face",
            r"Hole centre .* is not on a face",
            r"a cosmetic thread goes on a circular edge",
            r"edge must be an \[x, y, z\] point",
            r"operation must be one of add",
            r"bodies must be a list of \[x, y, z\] points",
            r"subtract needs (main_body|at least one body)",
            r"main_body (applies to subtract|.* is also in bodies)",
            r"(add|common) needs at least two bodies",
            r"Two body points name the same body",
            r"Body point .* is not on a face",
            r"The part has \d+ solid body",
            r"plane must be a reference plane's name",
            r"does not cut any solid body",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "study_type is 'static', 'frequency' or 'buckling'. modes (1 to 50) "
            "is for frequency and buckling studies only (default 5 and 1); "
            "adaptive 'h' is for static studies only."
        ),
        patterns=(
            r"modes applies to frequency and buckling studies",
            r"modes must be a whole number",
            r"adaptive applies to static studies only",
            r"study_type must be one of",
        ),
    ),
    # Before not_found: "is not in the study" would match its patterns.
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            'On an assembly, name each face as {"component": <instance name>, '
            '"point_mm": [x, y, z]} with the point in that part\'s own '
            "coordinates (list_faces with component lists them); on a part, give "
            "a face_id or an [x, y, z] point. component applies to assemblies "
            "only."
        ),
        patterns=(
            r"has no component\. On an assembly",
            r"names a component, but the active document is a part",
            r"needs a component: the instance name",
            r"needs point_mm",
            r"component applies to an assembly",
            r"On an assembly, give component",
            r"component must be a component instance name",
            r": no face of .+ \(its own part coordinates\)",
            r"is not in the study \(it holds",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Contact sets join two components of an assembly: give faces_a and "
            "faces_b on different components, and contact_type 'no_penetration', "
            "'bonded' or 'free'. Frequency and buckling studies take 'bonded' "
            "only; use a static study for other contact."
        ),
        patterns=(
            r"contacts and connectors join components of an assembly",
            r"contact_type must be one of",
            r"a contact set joins two components",
            r"takes bonded contact sets only",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "A bolt takes a point on the circular rim of each hole (head_edge, "
            "nut_edge) on two components, a positive shank diameter and preload, "
            "and a contact set between the two components first (add_contact_set "
            "'no_penetration'). A pin takes the coaxial hole cylinders of two "
            "components, of equal radius."
        ),
        patterns=(
            r"(shank_diameter_mm|head_diameter_mm|preload_n)\b.*must be a "
            r"positive number",
            r"must be larger than shank_diameter_mm",
            r"(head_edge|nut_edge) must be \{",
            r"a (bolt|pin) joins two components",
            r"stops the solve of a bolt without one",
            r"SOLIDWORKS refused the (bolt|pin)",
            r"on none of its edges; give a point on the rim",
            r"not a hole's circular rim",
            r"did not apply the bolt material",
            r"material must be a library material name",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "A torque (N·m) takes the cylindrical faces of one shaft or hole and "
            "turns about their common axis (a reference axis is created there), "
            "or about axis, a reference axis's name (create_axis); on an assembly "
            "axis is required. It takes no direction or per_length; reverse turns "
            "it the other way. A symmetry fixture takes the planar cut faces of a "
            "half or quarter model (list_faces)."
        ),
        patterns=(
            r"a torque needs cylindrical faces or axis",
            r"torque's faces are not coaxial",
            r"a torque turns about an axis",
            r"axis applies to a torque",
            r"axis must be a reference axis's name",
            r"on an assembly a torque needs axis",
            r"no reference axis named",
            r"the axis of cylinder .* could not be read",
            r"did not create a reference axis through",
            r"torque's cylindrical face could not be selected",
            r"a symmetry fixture needs plane faces",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Name the item exactly as list_study_setup lists it (e.g. "
            "'Force-2', 'Fixed-1', 'Local Interaction-1'); the error lists the "
            "study's items. Nothing was removed."
        ),
        patterns=(
            r"has no item named",
            r"name must be a study item's name",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Give 1 to 50 points on the model, in mm: [x, y, z] on a part, or "
            "{component, point_mm} in that part's coordinates on an assembly; "
            "each on the model (within 1 mm, or one element, of a mesh node). "
            "Probe a solved static study "
            "(run_study first)."
        ),
        patterns=(
            r"is not on the model \(",
            r"points takes at most",
            r"points must be a non-empty list",
            r"\bPoint .* is not an \[x, y, z\] point in mm",
            r"probe_study_results reads a static study",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "A mesh control takes faces or edges (points on them, mm) and an "
            "element_size_mm below the study's global element size, with ratio "
            "1.1 to 3. A control only refines; mesh_study's reply gives the "
            "global size."
        ),
        patterns=(
            r"add_mesh_control needs faces or edges",
            r"is not below the study's global element size",
            r"ratio must be from",
            r"element_size_mm must be a positive number",
            r"edges must be a non-empty list",
            r"is not an \[x, y, z\] point in mm",
            r"on none of (its|the model's) edges",
            r"is on no face of the model",
            r"did not add the mesh control",
            r"refused the mesh control settings",
        ),
    ),
    # Before not_found: a body name such as 'no such body' would match it.
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Name the bodies as set_study_beams lists them (e.g. "
            "'pipe 1.5 sch 40(1)[2]') or give a point on a body's face (mm); "
            "element is 'beam', 'truss' or 'solid', and section values apply "
            "to beams and trusses only. Beam studies need a static, frequency or "
            "buckling study."
        ),
        patterns=(
            r"is not a body of the study",
            r"is on no body of the study",
            r"element must be 'beam', 'truss' or 'solid'",
            r"applies to beams and trusses, not to element 'solid'",
            r"set_study_beams needs a static",
            r"the study has no bodies to treat as beams",
        ),
    ),
    # Before not_found: "has no beams" would match its "has no" patterns.
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Beam ends cannot take a fixture or a face load: support and "
            "point-load a frame through a solid block its beams touch. For a "
            "force along beams give `beams` (not `faces`), load_type 'force' "
            "and direction a plane's name; per_length makes value N/m. Call "
            "set_study_beams first if the study has no beams. Gravity needs a "
            "plane's name and a positive acceleration."
        ),
        patterns=(
            r"which the study treats as a beam",
            r"has no beams; call set_study_beams",
            r"is not a beam in study",
            r"per_length applies to a force along beams",
            r"add_load needs faces .* or beams",
            r"give faces or beams, not both",
            r"a load on beams must be a force",
            r"a force on beams acts along a reference plane's normal",
            r"beams must be 'all' or a list",
            r"acceleration_m_s2 must be a positive number",
            r"gravity acts along its normal",
        ),
    ),
    # Before not_found: its "has no ... body" pattern would also match.
    ErrorRule(
        error_type="no_solid_body",
        hint=(
            "The part has no solid body. Usually its feature tree is rolled "
            "back (an interrupted feature edit leaves the rollback bar up): "
            'roll it to the end with FeatureManager.EditRollback(1, "") or by '
            "dragging the rollback bar down, then call rebuild_model to name "
            "any feature that fails to build, fix it, and retry."
        ),
        patterns=(r"has no solid body to weigh",),
    ),
    ErrorRule(
        error_type="not_found",
        hint=(
            "Check the name or path - list what exists first (list_features, "
            "list_open_documents, list_drawing_views) and use an exact name."
        ),
        patterns=(
            r"\bnot found\b",
            r"does not exist",
            r"\bno such\b",
            r"\bno [\w.-]+( \w+)? found\b",
            r"\bhas no (\w+ )?(edges|faces)\b",
            r"\bhas no [\w-]+ body\b",
            r"\bno view named\b",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Name the faces and bends of the sheet metal part: a point on a "
            "flat face that stays put, points on the bends' curved faces (or "
            "the bend names add_unfold returned), then retry. Flanges and hems "
            "need straight edges; a flange along a curved edge cannot be built "
            "through the API."
        ),
        patterns=(
            r"fixed_face_point_mm must be",
            r"bend_points_mm needs",
            r"bend_names needs",
            r"is not a bend of the part",
            r"is not a bend; give a point",
            r"belongs to no bend",
            r"the fixed face must be flat",
            r"has no unfold to fold back",
            r"has no bends to unfold",
            r"give a point on a bend",
            r"give a point on a flat face that stays put",
            r"edge flanges and hems need a straight edge",
            r"thickness_mm must be more than 0",
            r"bend_radius_mm must be more than 0",
            r"bend_edge_points_mm needs",
            r"rip_gap_mm must be",
            r"corner_type must be one of",
            r"give a point on an edge of the fixed face",
            r"is already sheet metal; convert_to_sheet_metal",
            r"built no sheet metal from the selection",
            r"tool needs a forming tool name",
            r"face_point_mm must be",
            r"is not a forming tool; give a",
            r"no forming tool (named|file)",
            r"could not pick the face at",
            r"no face passes through",
            r"placed no forming tool",
            r"feature_name needs the form tool",
            r"direction must be a non-zero",
            r"spacing_mm must be more than 0",
            r"count must be 2 or more",
            r"no form tool feature named",
            r"no straight edge of the part runs along",
            r"built no pattern of",
            r"inset_(start|end)_mm must be 0 or more",
            r"miter_gap_mm must be 0 or more",
            r"must be less than the edge's length",
            r"did not split the hem edge at its insets",
            r"start_offset_mm and end_offset_mm apply to separate flanges",
            r"(start|end)_offset_mm must be 0 or more",
            r"profile_mm (needs|sets|'s)",
            r"nothing to change: give offsets",
            r"relief_(type|width_mm|depth_mm)",
            r"radius_mm must be more than 0",
            r"no edge flange named",
            r"runs along \d+ edges; profile edits need",
            r"profile has curves",
            r"could not rebuild .* (with that|at r)",
            r"gauge_table_path needs",
            r"gauge needs a gauge name",
            r"bend_radius_mm must be more than 0",
            r"has no 'gauge no\.' rows",
            r"gives no thickness for",
            r"lists no bend radius for",
            r"no gauge table file at",
            r"has no base-flange to take a gauge table",
            r"needs the 'xlrd' package",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "The value is not one the sheet metal gauge table offers. Use a "
            "gauge (or radius) the message lists, or another gauge table, "
            "then retry."
        ),
        patterns=(
            r"is not in the gauge table",
            r"has no [\d.]+ mm bend radius; the table lists",
            r"read no gauges from",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "A weldment name or point does not match the part. Use a standard, "
            "profile type or size from list_weldment_profiles, a segment name "
            "the message lists (add_3d_line returns them), or a point on a "
            "member face (list_faces), then retry."
        ),
        patterns=(
            r"is not in the weldment profile library",
            r"is not a size of",
            r"give a size of",
            r"is not a segment of",
            r"no member face passes through",
            r"no body face passes through",
            r"is not a structural member",
            r"no feature named .* add_structural_member",
            r"is out of range; the member has",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Trim/Extend's end trim changes nothing through the API. Cut "
            "members flat with trim_members_to_plane (a member face or a point "
            "and normal), or join a corner with end_miter / end_butt1 / "
            "end_butt2, or miter_corner for three or more members."
        ),
        patterns=(r"end_trim and face boundaries are not supported",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "The arc, alignment, plane or corner inputs do not fit. For an arc "
            "give three distinct points not on one line (through_mm on the arc "
            "between the ends); for alignment give align_with_segment with "
            "align_axis; for a plane trim give face_point_mm or point_mm with "
            "normal, crossing every member; for miter_corner give straight "
            "segments that share one end point. Then retry."
        ),
        patterns=(
            r"an arc needs three distinct points",
            r"lie on one line; give through_mm",
            r"align_axis .* is not one of",
            r"align_axis needs align_with_segment",
            r"align_with_segment .* is not a segment",
            r"give the plane either as face_point_mm",
            r"point_mm and normal must both be",
            r"normal must not be \[0, 0, 0\]",
            r"the face at face_point_mm is curved",
            r"the plane does not cross the member",
            r"do not all share one end point",
            r"is not a straight segment; miter_corner",
            r"run the same way from the corner",
            r"needs two or more segment names",
            r"segments lists a name more than once",
            r"member_points_mm needs a point",
            r"no flat end face square to its segment",
            r"no flat face to square off",
            r"gap_mm must be zero or more",
            r"runs along the plane or away from it",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "pierce_point is 'center', a named point of the profile outline "
            "(top_mid, bottom_mid, left_mid, right_mid or a corner such as "
            "bottom_left), or [u, v] in mm inside the profile; get_structural_"
            "member reads the current one back as pierce_point_mm."
        ),
        patterns=(
            r"pierce_point must be one of",
            r"pierce_point \[.*\] is outside the profile",
            r"has no profile sketch to pierce",
            r"profile sketch has no points",
        ),
    ),
    ErrorRule(
        error_type="wrong_document_type",
        hint=(
            "The part is not a weldment yet. Build its members first: "
            "create_3d_sketch, add_3d_line, exit_sketch, add_structural_member."
        ),
        patterns=(r"is not a weldment",),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Split the segments into groups: each group a chain of connected "
            "segments without branches, or a set of parallel segments. Put "
            "segments that meet at a T or a cross in different groups."
        ),
        patterns=(r"group \d+ branches", r"did not build the structural member"),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "The weldment inputs do not fit together. Change them as the "
            "message says (a gap only at butt or miter corners, one member on "
            "each side of a corner, a polygon edge shorter than both legs), "
            "then retry."
        ),
        patterns=(
            r"ignores a gap on an end trim",
            r"joins two members: give one point",
            r"trims one member against another",
            r"a face boundary takes one point",
            r"polygon_edge_mm",
            r"nothing to change: give a size",
            r"a new profile needs both standard and profile_type",
            r"is changed more than once",
            r"already exists; give overwrite true",
            r"already holds profile type",
            r"may not contain any of",
            r"must be a name without leading or trailing spaces",
            r"is not a 2d sketch",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint=(
            "Name a cut list folder manage_cut_list lists (call it with no "
            "input), give a new name no other folder has, and for the table "
            "a view of a weldment part and a .sldwldtbt template, then retry."
        ),
        patterns=(
            r"no cut list folder named",
            r"a cut list folder named .* already exists",
            r"need the folder to change",
            r"rename_to must not be empty",
            r"property names must not be empty",
            r"must be a \.sldwldtbt",
            r"the view must show a weldment part",
        ),
    ),
    ErrorRule(
        error_type="wrong_document_type",
        hint=(
            "Open or build a weldment (add_structural_member) or sheet metal "
            "part first; other parts have no cut list."
        ),
        patterns=(r"has no cut list; cut lists belong to",),
    ),
    ErrorRule(
        error_type="stl_volume_check",
        hint="Check the solid model and try a finer mesh. The STL file was written.",
        patterns=(r"STL written to",),
    ),
    ErrorRule(
        error_type="stl_export_failed",
        hint="Check the STL export preferences and the output file before retrying.",
        patterns=(r"STL preference", r"STL readback failed"),
    ),
    ErrorRule(
        error_type="unsaved_documents",
        hint="Save each listed document (save_file) or close it (close_model), then restart.",
        patterns=(r"Restart refused: \d+ document\(s\) have unsaved",),
    ),
    ErrorRule(
        error_type="unsaved_documents",
        hint="Nothing was closed. Check list_unsaved_documents and the SolidWorks window, save what is open, then restart.",
        patterns=(r"Restart refused: .* so unsaved work could be missed",),
    ),
    ErrorRule(
        error_type="document_still_open",
        hint="Look in the SolidWorks window and answer any question there, then repeat the call. list_open_documents shows what is still open.",
        patterns=(r"is still open after CloseDoc", r"could not be confirmed as closed"),
    ),
    ErrorRule(
        error_type="solidworks_unavailable",
        hint="Close the other SolidWorks windows (Task Manager lists SLDWORKS.exe), then restart.",
        patterns=(r"Restart refused: \d+ other SolidWorks process",),
    ),
    ErrorRule(
        error_type="solidworks_unavailable",
        hint="Check SolidWorks in Task Manager; start it by hand if it is not running. The next call reconnects.",
        patterns=(
            r"did not close within",
            r"did not start again within",
            r"reported its program as",
        ),
    ),
    ErrorRule(
        error_type=INVALID_INPUT,
        hint="Select an entity or omit selected_only to export the whole model.",
        patterns=(r"selected_only requires at least one selected entity",),
    ),
    ErrorRule(
        error_type="selection_not_cleared",
        hint="Finish the active command in SolidWorks and retry clear_selection before exporting.",
        patterns=(r"selection did not clear",),
    ),
)

_FALLBACK_HINTS = {
    OPERATION_FAILED: (
        "The SolidWorks operation failed. Read the message for the cause, "
        "adjust the inputs, and retry."
    ),
    INTERNAL: (
        "Unexpected server error - this is a bug, not a modelling problem. "
        "Report the tool name, arguments and this message."
    ),
}


def extract_hresult(message: str, exc: BaseException | None = None) -> int | None:
    """Return the COM HRESULT from a ``com_error`` or from flattened text."""
    if exc is not None:
        args = getattr(exc, "args", ())
        if args and isinstance(args[0], int):
            return args[0]
    match = _HRESULT_IN_TEXT.search(message)
    return int(match.group(1)) if match else None


class ErrorClassifier:
    """Map a failure to a :class:`Classification` using ordered rules."""

    def __init__(self, rules: tuple[ErrorRule, ...] = DEFAULT_RULES) -> None:
        self._rules = rules

    def classify(
        self,
        message: str,
        exc: BaseException | None = None,
        *,
        fallback: str = OPERATION_FAILED,
    ) -> Classification:
        """Classify ``message`` (and ``exc`` when there is one).

        Args:
            message: The error text the caller will see.
            exc: The exception, when the failure was raised rather than returned.
            fallback: Category for an unrecognised failure: ``operation_failed``
                for adapter errors, ``internal`` for unexpected exceptions.

        Returns:
            Classification: The first matching rule, else the fallback.
        """
        hresult = extract_hresult(message, exc)
        for rule in self._rules:
            if rule.matches(message, hresult):
                return Classification(rule.error_type, rule.hint)
        return Classification(fallback, _FALLBACK_HINTS[fallback])
