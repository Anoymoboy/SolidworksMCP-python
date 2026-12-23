"""How far to trust each registered tool, in one reviewable table.

Every tool has exactly one support level:

- **stable**: checked by a live test on real SolidWorks, every input used,
  no known fault (or it never calls SolidWorks and is unit-tested);
- **beta**: works on SolidWorks, but has a known fault or covers only part
  of its COM call;
- **experimental**: implemented, never checked on real SolidWorks;
- **planned**: registered, but no adapter implements it yet (its
  description says "Not available yet").

``ToolRegistrar`` adds the level to each tool's tags and, for a beta or
experimental tool, a ``warning`` to its successful results. Fixing a fault
in the queue's small-faults list moves its tool up a level here.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class SupportLevel(StrEnum):
    """The four support levels, most trusted first."""

    STABLE = "stable"
    BETA = "beta"
    EXPERIMENTAL = "experimental"
    PLANNED = "planned"


@dataclass(frozen=True)
class Support:
    """One tool's support level and why it isn't higher.

    Attributes:
        level: The tool's support level.
        reason: One line on the gap; empty only for a stable tool.
    """

    level: SupportLevel
    reason: str = ""

    def __post_init__(self) -> None:
        """Require a reason for every level below stable.

        Raises:
            ValueError: If a level below stable has no reason, or a stable
                tool has one.
        """
        if (self.level is SupportLevel.STABLE) == bool(self.reason):
            raise ValueError(
                "a reason is required below stable, and only there: "
                f"{self.level.value!r} with reason {self.reason!r}"
            )

    def warning(self) -> str | None:
        """The sentence a successful beta or experimental result carries.

        Returns:
            str | None: ``"Beta: <reason>"`` or ``"Experimental: <reason>"``;
            None for stable and planned tools (a planned tool never succeeds).
        """
        if self.level in (SupportLevel.BETA, SupportLevel.EXPERIMENTAL):
            return f"{self.level.value.capitalize()}: {self.reason}"
        return None


#: Tool families that never call SolidWorks; their tools are stable on unit
#: tests alone.
OFFLINE_FAMILIES = frozenset({"docs_discovery", "server_admin"})

_STABLE = Support(SupportLevel.STABLE)
_UNCHECKED = Support(
    SupportLevel.EXPERIMENTAL, "not yet checked by a live test on real SolidWorks."
)
_PLANNED = Support(SupportLevel.PLANNED, "no adapter implements it yet.")


def _beta(reason: str) -> Support:
    return Support(SupportLevel.BETA, reason)


_EXPORT_FORMAT = _beta("`options` is ignored; the file extension sets the format.")
_VBA_TEXT = _beta(
    "the macro has not yet been compiled and run in SolidWorks' VBA editor; try it "
    "on a copy of your file first."
)

SUPPORT_LEVELS: dict[str, Support] = {
    # analysis
    "calculate_mass_properties": _beta(
        "moments of inertia are labelled kg·mm² but are kg·m²; its input fields "
        "are unused."
    ),
    "check_interference": _beta("`include_hidden` has no effect."),
    "get_mass_properties": _STABLE,
    "get_material_properties": _STABLE,
    "analyze_geometry": _STABLE,
    "verify_model": _STABLE,
    # automation
    "batch_process_files": _PLANNED,
    "create_template": _PLANNED,
    "generate_vba_code": _UNCHECKED,
    # docs_discovery
    "discover_solidworks_docs": _STABLE,
    "find_related_api_members": _STABLE,
    "lookup_api_interface": _STABLE,
    "lookup_api_method": _STABLE,
    "search_solidworks_api_help": _STABLE,
    # drawing
    "add_annotation": _PLANNED,
    "add_dimension": _STABLE,
    "add_hole_callout": _STABLE,
    "add_drawing_view": _beta(
        "only ever adds a view, whatever `operation` says; use `create_drawing_view`."
    ),
    "add_note": _STABLE,
    "auto_center_marks": _STABLE,
    "auto_dimension_view": _STABLE,
    "check_drawing_standards": _PLANNED,
    "create_detail_view": _STABLE,
    "create_break_view": _STABLE,
    "crop_view": _STABLE,
    "add_centerlines": _STABLE,
    "add_weld_symbol": _STABLE,
    "add_datum_target": _STABLE,
    "add_drawing_layer": _STABLE,
    "list_drawing_layers": _STABLE,
    "create_auxiliary_view": _STABLE,
    "add_balloons": _STABLE,
    "create_projected_view": _STABLE,
    "create_drawing_view": _STABLE,
    "create_section_view": _STABLE,
    "create_technical_drawing": _beta(
        "ignores `template`, `sheet_size`, `title` and `output_path`; it only "
        "places three views."
    ),
    "list_drawing_views": _STABLE,
    "update_sheet_format": _STABLE,
    "list_revisions": _STABLE,
    "add_surface_finish": _STABLE,
    "move_drawing_view": _STABLE,
    "align_drawing_view": _STABLE,
    "set_view_scale": _STABLE,
    "add_revision": _STABLE,
    "edit_drawing_annotation": _STABLE,
    "delete_drawing_annotation": _STABLE,
    "set_drawing_view_exploded": _STABLE,
    "list_sheets": _STABLE,
    "add_sheet": _STABLE,
    "activate_sheet": _STABLE,
    "delete_sheet": _STABLE,
    "rename_sheet": _STABLE,
    "reorder_sheets": _STABLE,
    "add_general_table": _STABLE,
    "update_title_block": _STABLE,
    # drawing_analysis
    "analyze_drawing_annotations": _STABLE,
    "analyze_drawing_comprehensive": _PLANNED,
    "analyze_drawing_dimensions": _STABLE,
    "analyze_drawing_views": _STABLE,
    "check_drawing_compliance": _PLANNED,
    "compare_drawing_versions": _UNCHECKED,
    "generate_drawing_report": _PLANNED,
    "validate_drawing_completeness": _STABLE,
    # drawing_automation
    "add_datum_tag": _STABLE,
    "add_gtol": _STABLE,
    "arrange_dimensions": _STABLE,
    "generate_drawing_package": _STABLE,
    "insert_bom_table": _STABLE,
    "insert_model_dimensions": _STABLE,
    "set_sheet_scale": _STABLE,
    # engineering_data
    "export_flat_pattern": _STABLE,
    # sheet_metal
    "create_base_flange": _STABLE,
    "get_sheet_metal_parameters": _STABLE,
    "set_sheet_metal_flat": _STABLE,
    "set_sheet_metal_bend_parameters": _STABLE,
    "add_edge_flange": _STABLE,
    "add_hem": _STABLE,
    "add_miter_flange": _STABLE,
    "add_closed_corner": _STABLE,
    "add_sketched_bend": _STABLE,
    "add_jog": _STABLE,
    "add_unfold": _STABLE,
    "add_fold": _STABLE,
    "convert_to_sheet_metal": _STABLE,
    "insert_forming_tool": _STABLE,
    "pattern_forming_tool": _STABLE,
    "edit_flange_profile": _STABLE,
    "set_bend_radius": _STABLE,
    "apply_gauge_table": _STABLE,
    "check_flat_pattern": _STABLE,
    "get_custom_properties": _STABLE,
    "get_cut_list_properties": _STABLE,
    "create_3d_sketch": _STABLE,
    "add_3d_line": _STABLE,
    "list_weldment_profiles": _STABLE,
    "add_structural_member": _STABLE,
    "trim_extend_members": _STABLE,
    "add_end_cap": _STABLE,
    "add_gusset": _STABLE,
    "get_structural_member": _STABLE,
    "edit_structural_member": _STABLE,
    "create_weldment_profile": _STABLE,
    "manage_cut_list": _STABLE,
    "insert_weldment_cut_list": _STABLE,
    "add_3d_arc": _STABLE,
    "get_sketch_lengths": _STABLE,
    "trim_members_to_plane": _STABLE,
    "miter_corner": _STABLE,
    "get_body_mass_properties": _STABLE,
    # surfacing
    "create_extruded_surface": _STABLE,
    "create_revolved_surface": _STABLE,
    "create_planar_surface": _STABLE,
    "create_swept_surface": _STABLE,
    "create_lofted_surface": _STABLE,
    "create_boundary_boss": _STABLE,
    "create_boundary_cut": _STABLE,
    "create_boundary_surface": _STABLE,
    "create_curve_through_points": _STABLE,
    "create_projected_curve": _STABLE,
    "create_composite_curve": _STABLE,
    "create_helix": _STABLE,
    "list_surface_bodies": _STABLE,
    "knit_surfaces": _STABLE,
    "create_filled_surface": _STABLE,
    "thicken_surface": _STABLE,
    "trim_surface": _STABLE,
    "untrim_surface": _STABLE,
    "extend_surface": _STABLE,
    "offset_surface": _STABLE,
    "move_face": _STABLE,
    "delete_face": _STABLE,
    "add_surface_fillet": _STABLE,
    "cut_with_surface": _STABLE,
    "list_edges": _STABLE,
    "mirror_surface": _STABLE,
    "trace_sketch_picture": _STABLE,
    "get_sketch_geometry": _STABLE,
    "create_ruled_surface": _STABLE,
    "delete_hole": _STABLE,
    "measure_cavity_volume": _STABLE,
    "get_material": _beta("reads the material's name and library, not its properties."),
    "list_available_materials": _STABLE,
    "list_model_dimensions": _STABLE,
    "measure_entities": _STABLE,
    "set_custom_property": _STABLE,
    "set_material": _STABLE,
    "remove_material": _STABLE,
    "create_material": _STABLE,
    "cast_rays": _STABLE,
    "find_appearances": _STABLE,
    "apply_appearance": _STABLE,
    "list_appearances": _STABLE,
    "remove_appearance": _STABLE,
    "delete_material": _STABLE,
    # export
    "batch_export": _STABLE,
    "export_dwg": _EXPORT_FORMAT,
    "export_iges": _EXPORT_FORMAT,
    "export_image": _STABLE,
    "export_pdf": _EXPORT_FORMAT,
    "validate_export": _beta("STL assumes millimetres and checks volume only."),
    "export_step": _EXPORT_FORMAT,
    "export_stl": _EXPORT_FORMAT,
    "export_parasolid": _STABLE,
    "export_3mf": _STABLE,
    "export_sat": _STABLE,
    "export_amf": _STABLE,
    "export_ifc": _STABLE,
    "export_vda": _STABLE,
    # file_management
    "activate_document": _STABLE,
    "batch_file_operations": _PLANNED,
    "classify_feature_tree": _UNCHECKED,
    "convert_file_format": _STABLE,
    "get_file_properties": _UNCHECKED,
    "get_model_info": _STABLE,
    "get_selected_entities": _STABLE,
    "list_configurations": _STABLE,
    "list_features": _STABLE,
    "get_solidworks_options": _STABLE,
    "set_solidworks_options": _STABLE,
    "list_addins": _STABLE,
    "set_addin": _STABLE,
    "list_open_documents": _STABLE,
    "clear_selection": _STABLE,
    "list_unsaved_documents": _STABLE,
    "get_solidworks_health": _STABLE,
    "restart_solidworks": _STABLE,
    "load_assembly": _UNCHECKED,
    "load_part": _UNCHECKED,
    "import_model": _STABLE,
    "import_dxf": _STABLE,
    "manage_file_properties": _PLANNED,
    "pack_and_go_assembly": _STABLE,
    "save_as": _beta("replaces an existing file whatever `overwrite` says."),
    "save_assembly": _STABLE,
    "save_body_as_part": _STABLE,
    "save_file": _beta("`force_save` is ignored."),
    "save_part": _STABLE,
    # macro_recording
    "execute_macro": _beta(
        "runs the macro once whatever `repeat_count` says, and only binary .swp files."
    ),
    # modeling
    "add_chamfer": _STABLE,
    "add_fillet": _STABLE,
    "add_mate": _STABLE,
    "add_explode_step": _STABLE,
    "list_explode_steps": _STABLE,
    "delete_explode_step": _STABLE,
    "set_exploded": _STABLE,
    "auto_explode": _STABLE,
    "add_exploded_view": _STABLE,
    "measure_clearance": _STABLE,
    "sweep_mate": _STABLE,
    "list_mates": _STABLE,
    "edit_mate": _STABLE,
    "delete_mate": _STABLE,
    "close_model": _STABLE,
    "create_assembly": _beta("`components` is ignored; use `insert_component`."),
    "create_axis": _STABLE,
    "create_cut_extrude": _STABLE,
    "create_drawing": _beta("`model_path` and `sheet_format` are ignored."),
    "create_extrusion": _beta("`direction` is ignored; use `end_condition`."),
    "create_loft": _STABLE,
    "create_part": _beta("`material` is ignored; use `set_material`."),
    "create_reference_plane": _STABLE,
    "create_reference_point": _STABLE,
    "create_revolve": _beta(
        "`sketch_name` and `axis_entity` are ignored; it revolves the sketch "
        "closed last around its centreline."
    ),
    "create_sweep": _STABLE,
    "delete_feature": _beta(
        "on SolidWorks its message doesn't name the dependent features it removed."
    ),
    "get_dimension": _STABLE,
    "insert_components": _STABLE,
    "insert_component": _STABLE,
    "get_component_transform": _STABLE,
    "set_component_transform": _STABLE,
    "set_component_configuration": _STABLE,
    "verify_configuration_poses": _STABLE,
    "create_route": _STABLE,
    "list_routes": _STABLE,
    "list_components": _STABLE,
    "mirror_feature": _STABLE,
    "open_model": _STABLE,
    "pattern_circular": _STABLE,
    "add_shell": _STABLE,
    "add_draft": _STABLE,
    "add_rib": _STABLE,
    "create_cut_revolve": _STABLE,
    "create_cut_sweep": _STABLE,
    "create_cut_loft": _STABLE,
    "add_configuration": _STABLE,
    "list_display_states": _STABLE,
    "add_display_state": _STABLE,
    "rename_display_state": _STABLE,
    "apply_display_state": _STABLE,
    "create_design_table": _STABLE,
    "read_design_table": _STABLE,
    "edit_design_table": _STABLE,
    "delete_design_table": _STABLE,
    "activate_configuration": _STABLE,
    "delete_configuration": _STABLE,
    "list_equations": _STABLE,
    "add_equation": _STABLE,
    "edit_equation": _STABLE,
    "delete_equation": _STABLE,
    "link_equation_file": _STABLE,
    "pattern_linear": _STABLE,
    "add_hole": _STABLE,
    "add_cosmetic_thread": _STABLE,
    "combine_bodies": _STABLE,
    "scale_body": _STABLE,
    "add_wrap": _STABLE,
    "split_body": _STABLE,
    "rebuild_model": _STABLE,
    "rename_feature": _STABLE,
    "select_face_edges": _STABLE,
    "list_faces": _STABLE,
    # simulation
    "create_study": _STABLE,
    "set_study_material": _STABLE,
    "add_bolt_connector": _STABLE,
    "add_contact_set": _STABLE,
    "add_pin_connector": _STABLE,
    "add_fixture": _STABLE,
    "add_load": _STABLE,
    "add_remote_load": _STABLE,
    "create_solid_copy": _STABLE,
    "mesh_study": _STABLE,
    "run_study": _STABLE,
    "get_study_results": _STABLE,
    "list_studies": _STABLE,
    "list_study_setup": _STABLE,
    "remove_study_item": _STABLE,
    "add_mesh_control": _STABLE,
    "probe_study_results": _STABLE,
    "set_study_beams": Support(
        SupportLevel.EXPERIMENTAL,
        "beam studies are new: support and point-load a frame through solid "
        "blocks its beams touch; curved members are not measured for per-length "
        "loads.",
    ),
    "add_gravity": _STABLE,
    "select_feature": _STABLE,
    "set_component_state": _STABLE,
    "set_dimension": _STABLE,
    "set_units": _STABLE,
    "suppress_feature": _STABLE,
    "undo": _STABLE,
    # server_admin
    "reset_circuit_breaker": _STABLE,
    # sketching
    "add_arc": _STABLE,
    "add_centerline": _STABLE,
    "add_circle": _STABLE,
    "add_parabola": _STABLE,
    "add_ellipse": _STABLE,
    "add_line": _STABLE,
    "add_polygon": _STABLE,
    "add_rectangle": _STABLE,
    "add_sketch_constraint": _STABLE,
    "add_sketch_dimension": _STABLE,
    "add_spline": _STABLE,
    "fully_define_sketch": _STABLE,
    "check_sketch_fully_defined": _STABLE,
    "create_sketch": _beta(
        "echoes a `sketch_name` you pass instead of SolidWorks' own name."
    ),
    "exit_sketch": _STABLE,
    "sketch_circular_pattern": _STABLE,
    "sketch_linear_pattern": _STABLE,
    "sketch_mirror": _STABLE,
    "sketch_offset": _STABLE,
    "sketch_trim": _STABLE,
    "sketch_extend": _STABLE,
    "sketch_convert_entities": _STABLE,
    "sketch_fillet": _STABLE,
    "sketch_chamfer": _STABLE,
    "sketch_split": _STABLE,
    "add_sketch_text": _STABLE,
    "get_component_mass_properties": _STABLE,
    "override_mass_properties": _STABLE,
    "add_bounding_box": _STABLE,
    "set_model_section": _STABLE,
    "clear_model_section": _STABLE,
    "set_view": _STABLE,
    "get_view": _STABLE,
    "set_appearance": _STABLE,
    "list_references": _STABLE,
    "replace_references": _STABLE,
    "replace_reference": _STABLE,
    "print_document": _STABLE,
    "add_model_note": _STABLE,
    "list_model_annotations": _STABLE,
    "delete_model_annotation": _STABLE,
    "sketch_intersection_curve": _STABLE,
    "create_mold_cavity": _STABLE,
    "pattern_components_linear": _STABLE,
    "pattern_components_circular": _STABLE,
    "mirror_components": _STABLE,
    "add_arc_3_point": _STABLE,
    "add_thermal_load": _STABLE,
    "set_thermal_transient": _STABLE,
    "add_fatigue_event": _STABLE,
    "create_motion_study": _STABLE,
    "add_motion_motor": _STABLE,
    "add_motion_spring": _STABLE,
    "add_motion_force": _STABLE,
    "add_motion_torque": _STABLE,
    "add_motion_damper": _STABLE,
    "run_motion_study": _STABLE,
    "trace_motion_point": _STABLE,
    "get_motion_results": _STABLE,
    "create_flow_project": _STABLE,
    "add_flow_boundary": _STABLE,
    "add_flow_goal": _STABLE,
    "run_flow_project": _STABLE,
    "get_flow_results": _STABLE,
    "get_flow_field": _STABLE,
    "set_flow_heat_transfer": _STABLE,
    "add_flow_heat_source": _STABLE,
    "set_flow_ambient": _STABLE,
    "set_flow_mesh": _STABLE,
    "export_flow_plot": _STABLE,
    "add_flow_lids": _STABLE,
    "sketch_tutorial_simple_hole": _beta(
        "suggests a negative-depth extrusion for the hole instead of "
        "`create_cut_extrude`."
    ),
    # template_management
    "compare_templates": _UNCHECKED,
    "list_template_library": _PLANNED,
    # vba_generation
    "generate_vba_assembly_insert": _VBA_TEXT,
    "generate_vba_assembly_mates": _VBA_TEXT,
    "generate_vba_batch_export": _VBA_TEXT,
    "generate_vba_drawing_dimensions": _VBA_TEXT,
    "generate_vba_drawing_views": _VBA_TEXT,
    "generate_vba_extrusion": _VBA_TEXT,
    "generate_vba_file_operations": _VBA_TEXT,
    "generate_vba_macro_recorder": _VBA_TEXT,
    "generate_vba_part_modeling": _VBA_TEXT,
    "generate_vba_revolve": _VBA_TEXT,
}
