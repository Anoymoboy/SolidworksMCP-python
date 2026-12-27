"""MCP behaviour hints for every registered tool, in one reviewable table.

An MCP client reads a tool's ``title`` and its ``readOnlyHint``,
``destructiveHint`` and ``idempotentHint`` annotations to decide, for
example, whether to ask the user before calling it. ``ToolRegistrar``
applies the entry for each tool at registration, and refuses a tool that has
no entry, so this table always matches the registered tools.

The hints describe what a tool is for, read from its adapter calls:

- **read-only**: changes neither the model, SolidWorks' state nor any file;
- **destructive**: may delete, overwrite or discard something the user
  can't get back from the feature tree (a file on disk, a deleted feature,
  unsaved work, a run macro);
- **idempotent**: calling it again with the same input changes nothing
  more.

A tool SolidWorks can't yet carry out (it reports ``unsupported``) still
gets the hints of what it is meant to do.
"""

from __future__ import annotations

from dataclasses import dataclass

from mcp.types import ToolAnnotations


@dataclass(frozen=True)
class ToolHints:
    """One tool's title and behaviour hints.

    Attributes:
        title: A short human-readable name for the tool.
        read_only: The tool changes nothing.
        destructive: The tool may delete, overwrite or discard work.
        idempotent: Repeating a call with the same input has no further effect.
    """

    title: str
    read_only: bool
    destructive: bool
    idempotent: bool

    def __post_init__(self) -> None:
        """Reject combinations that contradict each other.

        Raises:
            ValueError: If a read-only tool is marked destructive or not
                idempotent.
        """
        if self.read_only and (self.destructive or not self.idempotent):
            raise ValueError(
                f"{self.title!r}: a read-only tool is never destructive "
                "and always idempotent"
            )

    def annotations(self) -> ToolAnnotations:
        """The hints as MCP tool annotations.

        Returns:
            ToolAnnotations: ``title`` plus the three hints.
        """
        return ToolAnnotations(
            title=self.title,
            read_only_hint=self.read_only,
            destructive_hint=self.destructive,
            idempotent_hint=self.idempotent,
        )


def _reads(title: str) -> ToolHints:
    """A tool that only reads."""
    return ToolHints(title, read_only=True, destructive=False, idempotent=True)


def _adds(title: str) -> ToolHints:
    """A tool that adds something; each call adds another."""
    return ToolHints(title, read_only=False, destructive=False, idempotent=False)


def _sets(title: str) -> ToolHints:
    """A tool that sets a state; repeating the call changes nothing more."""
    return ToolHints(title, read_only=False, destructive=False, idempotent=True)


def _overwrites(title: str) -> ToolHints:
    """A tool that writes or replaces a file or value, the same each time."""
    return ToolHints(title, read_only=False, destructive=True, idempotent=True)


def _discards(title: str) -> ToolHints:
    """A tool that deletes, discards or runs something; each call acts again."""
    return ToolHints(title, read_only=False, destructive=True, idempotent=False)


#: Every registered tool's hints, grouped by the module that defines it.
TOOL_HINTS: dict[str, ToolHints] = {
    # analysis
    "calculate_mass_properties": _reads("Calculate Mass Properties"),
    "get_mass_properties": _reads("Get Mass Properties"),
    "check_interference": _reads("Check Assembly Interference"),
    "analyze_geometry": _reads("Analyze Geometry"),
    "get_material_properties": _reads("Get Material Properties"),
    "verify_model": _reads("Verify Model Against Expectations"),
    # automation
    "generate_vba_code": _reads("Generate VBA Code"),
    "batch_process_files": _discards("Batch Process Files"),
    "create_template": _overwrites("Create Template File"),
    # docs_discovery
    "discover_solidworks_docs": _sets("Rebuild SolidWorks API Index"),
    "search_solidworks_api_help": _reads("Search SolidWorks API"),
    # server_admin
    "reset_circuit_breaker": _sets("Reset Circuit Breaker"),
    "lookup_api_method": _reads("Look Up API Method"),
    "lookup_api_interface": _reads("Look Up API Interface"),
    "find_related_api_members": _reads("Find Related API Members"),
    # drawing
    "create_drawing_view": _adds("Create Drawing View"),
    "add_dimension": _adds("Add Drawing Dimension"),
    "add_hole_callout": _adds("Add Hole Callout"),
    "add_note": _adds("Add Drawing Note"),
    "create_section_view": _adds("Create Section View"),
    "create_detail_view": _adds("Create Detail View"),
    "create_break_view": _sets("Create Break View"),
    "crop_view": _sets("Crop View"),
    "add_centerlines": _adds("Add Centerlines"),
    "add_weld_symbol": _adds("Add Weld Symbol"),
    "add_datum_target": _adds("Add Datum Target"),
    "add_drawing_layer": _adds("Add Drawing Layer"),
    "list_drawing_layers": _reads("List Drawing Layers"),
    "create_auxiliary_view": _adds("Create Auxiliary View"),
    "add_balloons": _adds("Add Balloons"),
    "create_projected_view": _adds("Create Projected View"),
    "update_sheet_format": _sets("Update Sheet Format"),
    "list_revisions": _reads("List Revisions"),
    "add_surface_finish": _adds("Add Surface Finish"),
    "move_drawing_view": _sets("Move View"),
    "align_drawing_view": _sets("Align View"),
    "set_view_scale": _sets("Set View Scale"),
    "add_revision": _adds("Add Revision"),
    "edit_drawing_annotation": _sets("Edit Drawing Annotation"),
    "delete_drawing_annotation": _discards("Delete Drawing Annotation"),
    "set_drawing_view_exploded": _sets("Explode Drawing View"),
    "list_sheets": _reads("List Sheets"),
    "add_sheet": _adds("Add Sheet"),
    "activate_sheet": _sets("Activate Sheet"),
    "delete_sheet": _discards("Delete Sheet"),
    "rename_sheet": _sets("Rename Sheet"),
    "reorder_sheets": _sets("Reorder Sheets"),
    "add_general_table": _adds("Add General Table"),
    "auto_dimension_view": _adds("Auto-Dimension Drawing View"),
    "check_drawing_standards": _reads("Check Drawing Standards"),
    "create_technical_drawing": _adds("Create Technical Drawing"),
    "add_drawing_view": _adds("Add Drawing View"),
    "add_annotation": _adds("Add Drawing Annotation"),
    "update_title_block": _sets("Update Title Block"),
    "list_drawing_views": _reads("List Drawing Views"),
    "auto_center_marks": _adds("Add Centre Marks"),
    # drawing_analysis
    "analyze_drawing_comprehensive": _reads("Analyze Drawing (All Checks)"),
    "analyze_drawing_dimensions": _reads("Analyze Drawing Dimensions"),
    "analyze_drawing_annotations": _reads("Analyze Drawing Annotations"),
    "check_drawing_compliance": _reads("Check Drawing Compliance"),
    "analyze_drawing_views": _reads("Analyze Drawing Views"),
    "generate_drawing_report": _reads("Generate Drawing Report"),
    "compare_drawing_versions": _reads("Compare Drawing Files"),
    "validate_drawing_completeness": _reads("Validate Drawing Completeness"),
    # drawing_automation
    "insert_model_dimensions": _adds("Insert Model Dimensions"),
    "arrange_dimensions": _sets("Arrange Drawing Dimensions"),
    "insert_bom_table": _adds("Insert BOM Table"),
    "add_gtol": _adds("Add GD&T Frame"),
    "add_datum_tag": _adds("Add Datum Tag"),
    "set_sheet_scale": _sets("Set Sheet Scale"),
    "generate_drawing_package": _overwrites("Generate Drawing Package"),
    # engineering_data
    "list_model_dimensions": _reads("List Model Dimensions"),
    "measure_entities": _reads("Measure Entities"),
    "get_material": _reads("Get Material"),
    "set_material": _sets("Set Material"),
    "remove_material": _sets("Remove Material"),
    "create_material": _adds("Create Material"),
    "cast_rays": _reads("Cast Rays"),
    "find_appearances": _reads("Find Appearances"),
    "apply_appearance": _sets("Apply Appearance"),
    "list_appearances": _reads("List Appearances"),
    "remove_appearance": _discards("Remove Appearance"),
    "delete_material": _discards("Delete Material"),
    "list_available_materials": _reads("List Available Materials"),
    "get_custom_properties": _reads("Get Custom Properties"),
    "get_cut_list_properties": _reads("Get Cut List Properties"),
    "set_custom_property": _overwrites("Set Custom Property"),
    "export_flat_pattern": _overwrites("Export Flat Pattern"),
    # sheet_metal
    "create_base_flange": _adds("Create Base Flange"),
    "get_sheet_metal_parameters": _reads("Get Sheet Metal Parameters"),
    "set_sheet_metal_flat": _sets("Flatten or Fold Sheet Metal"),
    "set_sheet_metal_bend_parameters": _sets("Set Sheet Metal Bend Calculation"),
    "add_edge_flange": _adds("Add Edge Flange"),
    "add_hem": _adds("Add Hem"),
    "add_miter_flange": _adds("Add Miter Flange"),
    "add_closed_corner": _adds("Add Closed Corner"),
    "add_sketched_bend": _adds("Add Sketched Bend"),
    "add_jog": _adds("Add Jog"),
    "add_unfold": _adds("Add Unfold"),
    "add_fold": _adds("Add Fold"),
    "convert_to_sheet_metal": _adds("Convert to Sheet Metal"),
    "insert_forming_tool": _adds("Insert Forming Tool"),
    "pattern_forming_tool": _adds("Pattern Forming Tool"),
    "edit_flange_profile": _sets("Edit Flange Profile"),
    "set_bend_radius": _sets("Set Bend Radius"),
    "apply_gauge_table": _adds("Apply Gauge Table"),
    "check_flat_pattern": _adds("Check Flat Pattern"),
    # weldments
    "create_3d_sketch": _adds("Create 3D Sketch"),
    "add_3d_line": _adds("Add 3D Line"),
    "list_weldment_profiles": _reads("List Weldment Profiles"),
    "add_structural_member": _adds("Add Structural Member"),
    "trim_extend_members": _adds("Trim or Extend Weldment Members"),
    "add_end_cap": _adds("Add End Cap"),
    "add_gusset": _adds("Add Gusset"),
    "get_structural_member": _reads("Get Structural Member"),
    "edit_structural_member": _sets("Edit Structural Member"),
    "create_weldment_profile": _overwrites("Create Weldment Profile"),
    "manage_cut_list": _sets("Manage Cut List"),
    "insert_weldment_cut_list": _adds("Insert Weldment Cut List"),
    "add_3d_arc": _adds("Add 3D Arc"),
    "get_sketch_lengths": _reads("Get Sketch Lengths"),
    "trim_members_to_plane": _adds("Trim Members to Plane"),
    "miter_corner": _adds("Miter Corner"),
    "get_body_mass_properties": _reads("Get Body Mass Properties"),
    # surfacing
    "create_extruded_surface": _adds("Create Extruded Surface"),
    "create_revolved_surface": _adds("Create Revolved Surface"),
    "create_planar_surface": _adds("Create Planar Surface"),
    "create_swept_surface": _adds("Create Swept Surface"),
    "create_lofted_surface": _adds("Create Lofted Surface"),
    "create_boundary_boss": _adds("Create Boundary Boss"),
    "create_boundary_cut": _adds("Create Boundary Cut"),
    "create_boundary_surface": _adds("Create Boundary Surface"),
    "create_curve_through_points": _adds("Create Curve Through XYZ Points"),
    "create_projected_curve": _adds("Create Projected Curve"),
    "create_composite_curve": _adds("Create Composite Curve"),
    "create_helix": _adds("Create Helix"),
    "list_surface_bodies": _reads("List Surface Bodies"),
    "knit_surfaces": _adds("Knit Surfaces"),
    "create_filled_surface": _adds("Create Filled Surface"),
    "thicken_surface": _adds("Thicken Surface"),
    "trim_surface": _adds("Trim Surface"),
    "untrim_surface": _adds("Untrim Surface"),
    "extend_surface": _adds("Extend Surface"),
    "offset_surface": _adds("Offset Surface"),
    "move_face": _adds("Move Face"),
    "delete_face": _adds("Delete Face"),
    "add_surface_fillet": _adds("Add Surface Fillet"),
    "cut_with_surface": _adds("Cut With Surface"),
    "list_edges": _reads("List Edges"),
    "mirror_surface": _adds("Mirror Surface"),
    "trace_sketch_picture": _reads("Trace Sketch Picture"),
    "get_sketch_geometry": _reads("Get Sketch Geometry"),
    "create_ruled_surface": _adds("Create Ruled Surface"),
    "delete_hole": _adds("Delete Hole"),
    "measure_cavity_volume": _reads("Measure Cavity Volume"),
    # export
    "validate_export": _reads("Validate Export"),
    "export_step": _overwrites("Export STEP"),
    "export_iges": _overwrites("Export IGES"),
    "export_stl": _overwrites("Export STL"),
    "export_parasolid": _overwrites("Export Parasolid"),
    "export_3mf": _overwrites("Export 3MF"),
    "export_sat": _overwrites("Export ACIS"),
    "export_amf": _overwrites("Export AMF"),
    "export_ifc": _overwrites("Export IFC"),
    "export_vda": _overwrites("Export VDA-FS"),
    "export_pdf": _overwrites("Export PDF"),
    "export_dwg": _overwrites("Export DWG"),
    "export_image": _overwrites("Export Image"),
    "batch_export": _overwrites("Batch Export"),
    # file_management
    "save_file": _overwrites("Save File"),
    "save_as": _overwrites("Save As"),
    "get_file_properties": _reads("Get File Properties"),
    "get_model_info": _reads("Get Model Info"),
    "list_features": _reads("List Features"),
    "get_selected_entities": _reads("Get Selected Entities"),
    "classify_feature_tree": _reads("Classify Feature Tree"),
    "list_configurations": _reads("List Configurations"),
    "manage_file_properties": _discards("Manage File Properties"),
    "convert_file_format": _overwrites("Convert File Format"),
    "batch_file_operations": _discards("Batch File Operations"),
    "load_part": _sets("Load Part"),
    "import_model": _discards("Import Model"),
    "import_dxf": _discards("Import DXF"),
    "load_assembly": _sets("Load Assembly"),
    "save_part": _overwrites("Save Part"),
    "save_assembly": _overwrites("Save Assembly"),
    "pack_and_go_assembly": _overwrites("Pack and Go Assembly"),
    "get_solidworks_options": _reads("Get SolidWorks Options"),
    "set_solidworks_options": _sets("Set SolidWorks Options"),
    "list_addins": _reads("List Add-Ins"),
    "set_addin": _sets("Set Add-In"),
    "list_open_documents": _reads("List Open Documents"),
    "clear_selection": _sets("Clear Selection"),
    "list_unsaved_documents": _reads("List Unsaved Documents"),
    "get_solidworks_health": _reads("Get SolidWorks Health"),
    "restart_solidworks": _discards("Restart SolidWorks"),
    "activate_document": _sets("Activate Document"),
    "save_body_as_part": _overwrites("Save Body as Part"),
    # macro_recording
    "execute_macro": _discards("Run Macro"),
    # modeling
    "open_model": _sets("Open Model"),
    "create_part": _adds("Create Part"),
    "create_assembly": _adds("Create Assembly"),
    "create_drawing": _adds("Create Drawing"),
    "close_model": _discards("Close Model"),
    "create_extrusion": _adds("Create Extrusion"),
    "create_revolve": _adds("Create Revolve"),
    "get_dimension": _reads("Get Dimension"),
    "set_dimension": _sets("Set Dimension"),
    "set_units": _sets("Set Units"),
    "create_cut_extrude": _adds("Create Extruded Cut"),
    "add_fillet": _adds("Add Fillet"),
    "add_chamfer": _adds("Add Chamfer"),
    "create_sweep": _adds("Create Sweep"),
    "create_loft": _adds("Create Loft"),
    "insert_components": _adds("Insert Components"),
    "insert_component": _adds("Insert Component"),
    "get_component_transform": _reads("Get Component Transform"),
    "set_component_transform": _sets("Set Component Transform"),
    "set_component_configuration": _sets("Set Component Configuration"),
    "verify_configuration_poses": _overwrites("Verify Configuration Poses"),
    # A scoped mate also writes the child file, including pending edits.
    "add_mate": _discards("Add Mate"),
    "add_explode_step": _adds("Add Explode Step"),
    "list_explode_steps": _reads("List Explode Steps"),
    "delete_explode_step": _discards("Delete Explode Step"),
    "set_exploded": _sets("Set Exploded"),
    "auto_explode": _adds("Auto Explode"),
    "add_exploded_view": _adds("Add Exploded View"),
    "measure_clearance": _reads("Measure Clearance"),
    "sweep_mate": _discards("Sweep Mate"),
    "list_mates": _reads("List Mates"),
    # A flip toggles, so a repeated edit acts again.
    "edit_mate": _discards("Edit Mate"),
    "delete_mate": _discards("Delete Mate"),
    "set_component_state": _sets("Set Component State"),
    "create_route": _adds("Create Route"),
    "list_routes": _reads("List Routes"),
    "list_components": _reads("List Components"),
    "delete_feature": _discards("Delete Feature"),
    "suppress_feature": _sets("Suppress or Unsuppress Feature"),
    "rename_feature": _sets("Rename Feature"),
    "select_feature": _sets("Select Feature"),
    "select_face_edges": _sets("Select Face Edges"),
    "list_faces": _reads("List Faces"),
    # simulation
    "create_study": _adds("Create Simulation Study"),
    "set_study_material": _sets("Set Study Material"),
    "add_bolt_connector": _adds("Add Simulation Bolt Connector"),
    "add_contact_set": _adds("Add Simulation Contact Set"),
    "add_pin_connector": _adds("Add Simulation Pin Connector"),
    "add_fixture": _adds("Add Simulation Fixture"),
    "add_load": _adds("Add Simulation Load"),
    "add_remote_load": _adds("Add Simulation Remote Load"),
    "create_solid_copy": _overwrites("Create Solid Copy of Part"),
    "mesh_study": _sets("Mesh Simulation Study"),
    "run_study": _sets("Run Simulation Study"),
    "get_study_results": _reads("Get Simulation Results and Check Strength"),
    "list_studies": _reads("List Simulation Studies"),
    "list_study_setup": _reads("List Simulation Study Setup"),
    "remove_study_item": _discards("Remove Simulation Study Item"),
    "add_mesh_control": _adds("Add Simulation Mesh Control"),
    "probe_study_results": _reads("Probe Simulation Results at Points"),
    "set_study_beams": _sets("Set Simulation Beams"),
    "add_gravity": _adds("Add Simulation Gravity"),
    "rebuild_model": _sets("Rebuild Model"),
    "undo": _discards("Undo"),
    "create_reference_plane": _adds("Create Reference Plane"),
    "create_axis": _adds("Create Reference Axis"),
    "create_reference_point": _adds("Create Reference Point"),
    "mirror_feature": _adds("Mirror Feature"),
    "add_shell": _adds("Add Shell"),
    "add_draft": _adds("Add Draft"),
    "add_rib": _adds("Add Rib"),
    "create_cut_revolve": _adds("Create Revolved Cut"),
    "create_cut_sweep": _adds("Create Swept Cut"),
    "create_cut_loft": _adds("Create Lofted Cut"),
    "add_configuration": _adds("Add Configuration"),
    "list_display_states": _reads("List Display States"),
    "add_display_state": _adds("Add Display State"),
    "rename_display_state": _sets("Rename Display State"),
    "apply_display_state": _sets("Apply Display State"),
    "create_design_table": _adds("Create Design Table"),
    "read_design_table": _reads("Read Design Table"),
    # Each edit writes the given values; added rows only once.
    "edit_design_table": _overwrites("Edit Design Table"),
    "delete_design_table": _discards("Delete Design Table"),
    "activate_configuration": _sets("Activate Configuration"),
    "delete_configuration": _discards("Delete Configuration"),
    "list_equations": _reads("List Equations"),
    "add_equation": _adds("Add Equation"),
    "edit_equation": _sets("Edit Equation"),
    "delete_equation": _discards("Delete Equation"),
    "link_equation_file": _sets("Link Equation File"),
    "pattern_linear": _adds("Linear Pattern"),
    "add_hole": _adds("Add Hole Wizard Holes"),
    "add_cosmetic_thread": _adds("Add Cosmetic Thread"),
    "combine_bodies": _adds("Combine Bodies"),
    "scale_body": _adds("Scale Body"),
    "add_wrap": _adds("Add Wrap"),
    "split_body": _adds("Split Bodies"),
    "pattern_circular": _adds("Circular Pattern"),
    # sketching
    "create_sketch": _adds("Create Sketch"),
    "add_line": _adds("Add Sketch Line"),
    "add_circle": _adds("Add Sketch Circle"),
    "add_rectangle": _adds("Add Sketch Rectangle"),
    "exit_sketch": _sets("Exit Sketch"),
    "fully_define_sketch": _adds("Fully Define Sketch"),
    "check_sketch_fully_defined": _reads("Check Sketch Fully Defined"),
    "add_arc": _adds("Add Sketch Arc"),
    "add_spline": _adds("Add Sketch Spline"),
    "add_centerline": _adds("Add Sketch Centerline"),
    "add_polygon": _adds("Add Sketch Polygon"),
    "add_parabola": _adds("Add Sketch Parabola"),
    "add_ellipse": _adds("Add Sketch Ellipse"),
    "add_sketch_constraint": _adds("Add Sketch Relation"),
    "add_sketch_dimension": _adds("Add Sketch Dimension"),
    "sketch_linear_pattern": _adds("Sketch Linear Pattern"),
    "sketch_circular_pattern": _adds("Sketch Circular Pattern"),
    "sketch_mirror": _adds("Mirror Sketch Entities"),
    "sketch_offset": _adds("Offset Sketch Entities"),
    "sketch_trim": _sets("Trim Sketch Entities"),
    "sketch_extend": _sets("Extend Sketch Entity"),
    "sketch_convert_entities": _adds("Convert Entities"),
    "sketch_fillet": _adds("Sketch Fillet"),
    "sketch_chamfer": _adds("Sketch Chamfer"),
    "sketch_split": _adds("Split Entities"),
    "add_sketch_text": _adds("Sketch Text"),
    "get_component_mass_properties": _reads("Component Mass Properties"),
    "override_mass_properties": _sets("Override Mass Properties"),
    "add_bounding_box": _adds("Add Bounding Box"),
    "set_model_section": _sets("Set Model Section"),
    "clear_model_section": _sets("Clear Model Section"),
    "set_view": _sets("Set View"),
    "get_view": _reads("Get View"),
    "set_appearance": _sets("Set Appearance"),
    "list_references": _reads("List References"),
    "replace_references": _overwrites("Replace References"),
    "replace_reference": _overwrites("Replace Reference"),
    "print_document": _discards("Print Document"),
    "add_model_note": _adds("Add Model Note"),
    "list_model_annotations": _reads("List Model Annotations"),
    "delete_model_annotation": _discards("Delete Model Annotation"),
    "sketch_intersection_curve": _adds("Intersection Curve"),
    "create_mold_cavity": _adds("Mold Cavity"),
    "pattern_components_linear": _adds("Linear Component Pattern"),
    "pattern_components_circular": _adds("Circular Component Pattern"),
    "mirror_components": _adds("Mirror Components"),
    "add_arc_3_point": _adds("3 Point Arc"),
    "add_thermal_load": _adds("Add Thermal Load"),
    "set_thermal_transient": _sets("Set Thermal Transient"),
    "add_fatigue_event": _adds("Add Fatigue Event"),
    "create_motion_study": _adds("Create Motion Study"),
    "add_motion_motor": _adds("Add Motion Motor"),
    "add_motion_spring": _adds("Add Motion Spring"),
    "add_motion_force": _adds("Add Motion Force"),
    "add_motion_torque": _adds("Add Motion Torque"),
    "add_motion_damper": _adds("Add Motion Damper"),
    "run_motion_study": _sets("Run Motion Study"),
    "trace_motion_point": _reads("Trace Motion Point"),
    "get_motion_results": _reads("Get Motion Results"),
    "create_flow_project": _adds("Create Flow Project"),
    "add_flow_boundary": _adds("Add Flow Boundary"),
    "add_flow_goal": _adds("Add Flow Goal"),
    "run_flow_project": _sets("Run Flow Project"),
    "get_flow_results": _reads("Get Flow Results"),
    "get_flow_field": _reads("Get Flow Field"),
    "set_flow_heat_transfer": _sets("Set Flow Heat Transfer"),
    "add_flow_heat_source": _adds("Add Flow Heat Source"),
    "set_flow_ambient": _sets("Set Flow Ambient"),
    "set_flow_mesh": _sets("Set Flow Mesh"),
    "export_flow_plot": _overwrites("Export Flow Plot"),
    "add_flow_lids": _adds("Add Flow Lids"),
    "sketch_tutorial_simple_hole": _adds("Tutorial: Hole Sketch"),
    # template_management
    "compare_templates": _reads("Compare Templates"),
    "list_template_library": _reads("List Template Library"),
    # vba_generation
    "generate_vba_extrusion": _reads("Generate VBA: Extrusion"),
    "generate_vba_revolve": _reads("Generate VBA: Revolve"),
    "generate_vba_assembly_insert": _reads("Generate VBA: Insert Component"),
    "generate_vba_drawing_views": _reads("Generate VBA: Drawing Views"),
    "generate_vba_batch_export": _reads("Generate VBA: Batch Export"),
    "generate_vba_part_modeling": _reads("Generate VBA: Part Modeling"),
    "generate_vba_assembly_mates": _reads("Generate VBA: Assembly Mates"),
    "generate_vba_drawing_dimensions": _reads("Generate VBA: Drawing Dimensions"),
    "generate_vba_file_operations": _reads("Generate VBA: File Operations"),
    "generate_vba_macro_recorder": _reads("Generate VBA: Macro Recorder"),
}
