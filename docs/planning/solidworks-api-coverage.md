# SolidWorks API Coverage Map

**Last updated:** 2026-06-13  
**Reference:** SolidWorks 2026 API (SOLIDWORKS COM API via pywin32)  
**Purpose:** Planning reference for future tool development — maps every major SolidWorks API functional category against what this MCP server currently implements.

---

## Table of Contents

1. [Implemented Tools](#1-implemented-tools)
2. [SolidWorks API Coverage Map](#2-solidworks-api-coverage-map)
3. [Missing High-Priority Tools](#3-missing-high-priority-tools)
4. [Missing Medium/Low Priority Tools](#4-missing-mediumlow-priority-tools)
5. [Summary Table](#5-summary-table)

---

## 1. Implemented Tools

### Document / Model Lifecycle (`modeling.py`, `file_management.py`)

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `open_model` | Opens any SW file (.sldprt/.sldasm/.slddrw) | ISldWorks / IModelDoc2 |
| `create_part` | Creates a new blank part document | ISldWorks::NewDocument |
| `create_assembly` | Creates a new blank assembly document | ISldWorks::NewDocument |
| `create_drawing` | Creates a new blank drawing document | ISldWorks::NewDocument |
| `close_model` | Closes the active document (optionally saving) | IModelDoc2::CloseDoc |
| `load_part` | Convenience wrapper: opens a .sldprt | ISldWorks::OpenDoc6 |
| `load_assembly` | Convenience wrapper: opens a .sldasm | ISldWorks::OpenDoc6 |
| `save_file` | Saves the active document in place | IModelDoc2::Save3 |
| `save_as` | Saves the active document to a new path/format | IModelDoc2::SaveAs4 |
| `save_part` | Type-safe save with path validation for parts | IModelDoc2::Save3 |
| `save_assembly` | Save modified references silently and check open documents | IModelDoc2::Save3 / SaveAs4 / GetDependencies2 / GetSaveFlag |
| `replace_references` | Validate and rewrite a closed document tree | ISldWorks::GetDocuments / GetDocumentDependencies2 / ReplaceReferencedDocument |
| `get_file_properties` | Returns file metadata (simulated) | IModelDoc2::CustomPropertyManager |
| `get_model_info` | Compact model context summary (type, config, feature count) | IModelDoc2 introspection |
| `pack_and_go_assembly` | Copies assembly + all referenced parts to a new folder | IModelDocExtension::GetPackAndGo / SavePackAndGo |

### Feature Tree / Configurations (`file_management.py`)

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `list_features` | Lists all feature-tree entries | IModelDoc2::FirstFeature / GetNextFeature |
| `classify_feature_tree` | Classifies model family (solid, sheet metal, VBA, assembly, drawing) | Internal classifier |
| `list_configurations` | Lists configuration names | IModelDoc2::GetConfigurationNames |
| `manage_file_properties` | Read/update/copy/move/delete file properties | IModelDoc2::CustomPropertyManager |
| `convert_file_format` | Open a file on disk, export it, close it again (active document restored; output checked on disk) | OpenDoc6 + SaveAs3 |
| `batch_file_operations` | Bulk file lifecycle operations | Filesystem |
| `batch_export` | Converts every matching file in a folder (up to 100), per-file results | OpenDoc6 + SaveAs3 |

### Sketching (`sketching.py`)

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `create_sketch` | Creates a new sketch on a named reference plane | ISketchManager::InsertSketch |
| `exit_sketch` | Exits sketch editing mode | ISketchManager::InsertSketch (exit) |
| `check_sketch_fully_defined` | Reports under/fully/over-defined status | ISketch::GetConstrainedStatus |
| `fully_define_sketch` | Add relations and baseline dimensions from the origin | ISketchManager::FullyDefineSketch |
| `add_line` | Adds a line segment | ISketchManager::CreateLine |
| `add_circle` | Adds a circle | ISketchManager::CreateCircle |
| `add_rectangle` | Adds a 2-corner rectangle (4 lines) | ISketchManager::CreateCornerRectangle |
| `add_arc` | Adds a center-point arc | ISketchManager::CreateArc |
| `add_spline` | Adds a spline through control points | ISketchManager::CreateSpline |
| `add_centerline` | Adds a construction/centerline | ISketchManager::CreateLine (construction) |
| `add_polygon` | Adds a regular N-sided polygon | ISketchManager::CreatePolygon |
| `add_parabola` | Adds a parabolic arc and measures its length | ISketchManager::CreateParabola, ISketchSegment::GetLength |
| `add_ellipse` | Adds an ellipse | ISketchManager::CreateEllipse |
| `add_sketch_constraint` | Adds a geometric relation (parallel, tangent, etc.) | ISketchRelationManager::AddRelation |
| `add_sketch_dimension` | Adds a dimensional constraint | IModelDocExtension::AddSmartDimension2 |
| `sketch_linear_pattern` | Linear step-and-repeat of sketch entities | ISketchManager::CreateLinearSketchStepAndRepeat |
| `sketch_circular_pattern` | Circular step-and-repeat of sketch entities | ISketchManager::CreateCircularSketchStepAndRepeat |
| `sketch_mirror` | Mirrors entities about a centerline | ISketchManager::SketchMirror |
| `sketch_offset` | Offsets sketch entities by a distance | ISketchManager::SketchOffset4 |
| `sketch_tutorial_simple_hole` | Tutorial: full hole sketch workflow | Composed from above |

### Feature Modeling — Boss/Cut/Form (`modeling.py`, `adapters/solidworks/features.py`)

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `create_extrusion` | Boss-extrude from active sketch | IFeatureManager::FeatureExtrusion3 |
| `create_cut_extrude` | Cut-extrude from active sketch | IFeatureManager::FeatureCut4 |
| `create_revolve` | Revolve boss around centerline axis | IFeatureManager::FeatureRevolve2 |
| `create_sweep` | Sweep profile along a path sketch | IFeatureManager::InsertProtrusionSwept4 |
| `create_loft` | Loft solid between ≥2 profile sketches | IFeatureManager::InsertProtrusionBlend2 |
| `add_fillet` | Constant-radius fillet on named edges | IModelDoc2::FeatureFillet3 / IFeatureManager::FeatureFillet3 |
| `add_chamfer` | Equal-distance chamfer on named edges | IFeatureManager::InsertFeatureChamfer |
| `get_dimension` | Reads a named dimension value | IModelDoc2::Parameter |
| `set_dimension` | Sets a named dimension and rebuilds | IModelDoc2::Parameter / ForceRebuild3 |

### Export (`export.py`)

Neutral and mesh exports count all marks with
`ISelectionMgr::GetSelectedObjectCount2(-1)`. By default they call
`IModelDoc2::ClearSelection2(true)` and verify the count is zero before
saving. With `selected_only` they require a nonempty selection and keep it.

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `export_step` | STEP export (AP214/AP203) | IModelDoc2::SaveAs3 |
| `export_iges` | IGES export | IModelDoc2::SaveAs3 |
| `validate_export` | Compare a temporary import or STL mesh with reference measurements | ISldWorks::LoadFile4 / CloseDoc / ActivateDoc3, IBody2::GetMassProperties |
| `export_step` | STEP export (AP214/AP203) | IModelDoc2::SaveAs4 |
| `export_iges` | IGES export | IModelDoc2::SaveAs4 |
| `export_stl` | STL mesh quality, units, binary or ASCII, triangle count and volume check | ISldWorks::Get/SetUserPreferenceIntegerValue, Get/SetUserPreferenceDoubleValue, Get/SetUserPreferenceToggle, IModelDocExtension::SaveAs2, IModelDoc2::SaveAs3, IBody2::GetMassProperties, IModelDocExtension::CreateMassProperty2 |
| `export_pdf` | PDF export from drawing/part | IModelDoc2::SaveAs4 |
| `export_dwg` | DWG export from drawing | IModelDoc2::SaveAs4 |
| `export_image` | JPG/PNG/BMP image capture | IModelDoc2::SaveBitmapWithVariable |
| `batch_export` | Directory-level multi-format export | Composed from above |

### Analysis (`analysis.py`)

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `calculate_mass_properties` | Volume, surface area, mass, CoM, MoI | IMassProperty |
| `get_mass_properties` | Alias for calculate_mass_properties | IMassProperty |
| `check_interference` | Assembly interference detection | IInterferenceDetectionMgr |
| `analyze_geometry` | Draft per face against a pull direction (from the tessellation normals) or wall thickness per face (a ray cast inward); parts only | IFace2::GetTessNorms / IModelDocExtension::RayIntersections |
| `get_material_properties` | The assigned material's physical properties, from its `.sldmat` library; density checked against mass / volume | IPartDoc::GetMaterialPropertyName2 |

### Drawing (`drawing.py`, `drawing_analysis.py`)

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `create_drawing_view` | Places a model view by orientation | IDrawingDoc::CreateDrawViewFromModelView3 |
| `add_dimension` | Dimensions view edges picked by model points | IView::GetVisibleEntities2 + SelectEntity, IModelDoc2::AddDimension2 |
| `add_hole_callout` | Hole callout on a hole edge picked by a model point | IDrawingDoc::AddHoleCallout2 |
| `add_note` | Adds a text note on the sheet | IModelDoc2::InsertNote |
| `create_section_view` | Section through a model point | IDrawingDoc::CreateSectionViewAt5 |
| `create_detail_view` | Detail around a model point | IDrawingDoc::CreateDetailViewAt4 |
| `create_projected_view` | Projected view beside a parent | IDrawingDoc::CreateUnfoldedViewAt3 |
| `update_sheet_format` | Paper size, scale, projection, format file | IDrawingDoc::SetupSheet5, ISheet::GetProperties2 |
| `auto_dimension_view` | Baseline, chain or ordinate dimensions on one view | IDrawingDoc::AutoDimension |
| `check_drawing_standards` | Validates against drafting standards (simulated) | Internal |
| `create_technical_drawing` | Full drawing-from-model workflow | IDrawingDoc |
| `add_drawing_view` | Add/update/delete a drawing view | IDrawingDoc |
| `add_annotation` | Add annotation (note, balloon, symbol) | IAnnotationView |
| `update_title_block` | Title block fields as properties, read back | ICustomPropertyManager::Add3 (drawing and model) |
| `analyze_drawing_comprehensive` | Full quality analysis of a drawing (simulated) | IDrawingDoc inspection |
| `analyze_drawing_dimensions` | Every dimension with view, value and text | IView::GetDisplayDimensions |
| `analyze_drawing_annotations` | Every annotation by view and type | IView::GetFirstAnnotation3, IAnnotation |
| `check_drawing_compliance` | Standards compliance check (simulated) | Internal |
| `analyze_drawing_views` | Every view's type, scale, parent and place | IView |
| `generate_drawing_report` | Comprehensive quality report (simulated) | Internal |
| `compare_drawing_versions` | Compares two drawing revisions (simulated) | Internal |
| `validate_drawing_completeness` | Findings: views without dimensions, empty title fields, views off the sheet, model dimensions not shown | IView, ISheet, IFeature dimensions |

### Automation (`automation.py`)

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `generate_vba_code` | Generates template VBA code for an operation | Internal template |
| `batch_process_files` | Batch rebuild/export across a directory (simulated) | ISldWorks / IModelDoc2 |
| `create_design_table` / `read_design_table` / `edit_design_table` / `delete_design_table` | Excel-driven design tables | IDesignTable |
| `create_template` | Creates a blank document template file (simulated) | ISldWorks::NewDocument |

### Miscellaneous

| Tool Name | What It Does | SW API Category |
|---|---|---|
| `vba_generation.*` | Advanced VBA generation helpers | Internal |
| `docs_discovery.*` | SW API documentation search | Web/filesystem |
| `template_management.*` | Template extract/apply/batch/compare | IModelDoc2 / CustomPropertyManager |
| `macro_recording.*` | Dedicated macro recording module | ISldWorks::RunMacro2 |

**Total implemented MCP tools: ~75**  
**Backed by real COM calls: ~40** (the remainder return simulated/placeholder data)

---

## 2. SolidWorks API Coverage Map

The SW API is organized around the major interfaces exposed by the COM type library. Categories below map to the official SolidWorks API functional hierarchy.

---

### 2.1 Application-Level API (`ISldWorks`)

Covers top-level application control: document management, add-in registration, user-preference settings, macro execution, and application events.

| Operation | Status | Tool / Notes |
|---|---|---|
| Open document (`OpenDoc6`) | Implemented | `open_model`, `load_part`, `load_assembly` |
| Create new document (`NewDocument`) | Implemented | `create_part`, `create_assembly`, `create_drawing` |
| Close document (`CloseDoc`) | Implemented | `close_model` |
| Get active document (`ActiveDoc`) | Implemented | Internal — used by all adapter ops |
| Clear all selection marks | Implemented | `clear_selection` calls `ClearSelection2(True)` and checks `GetSelectedObjectCount2(-1)`. |
| Unsaved work | Implemented | `list_unsaved_documents` reads `GetDocuments`, `GetSaveFlag` and `GetPathName` without activation. |
| Restart and recover | Implemented | `restart_solidworks`: `ExitApp`, waits for `GetProcessID` to end (ends it after 60 s), starts `GetExecutablePath`\SLDWORKS.exe, rebinds with `GetActiveObject`, waits for `StartupProcessCompleted`, reopens with `OpenDoc6`. Refused while unsaved or with a second copy running. |
| Session health | Implemented | `get_solidworks_health` times `RevisionNumber`, reads `GetProcessID`, `ActiveDoc` and document save flags, and checks Windows memory and dialogs. |
| List open documents (`GetDocuments`) | Implemented | `list_open_documents` — read-only enumeration with per-doc `is_active` |
| Activate a specific document (`ActivateDoc3`) | Implemented | `activate_document` — resolves by title / path / file name, verifies against `ActiveDoc` |
| Run a VBA macro (`RunMacro2`) | Implemented (beta) | `execute_macro` |
| Get/set user preferences (`SetUserPreferenceInteger`) | Partial | `set_units` sets the document unit system (`swUnitSystem`, verified via read-back) |
| SolidWorks version info (`RevisionNumber`) | Implemented | Internal version detection in features.py |
| Application preferences | Experimental | `get_solidworks_options` and `set_solidworks_options` use ISldWorks Get/SetUserPreferenceToggle, IntegerValue and DoubleValue for nine settings. |
| Add-in management | Experimental | `list_addins` and `set_addin` use GetAddInObject, LoadAddIn, UnloadAddIn and the current user startup flag. |
| Application events (document open/close callbacks) | **Missing** (Low) | Event sink registration |
| Frame/window handle | **Missing** (Low) | UI manipulation |

---

### 2.2 Document API (`IModelDoc2`) — Core

Covers operations on the active document regardless of type (part/assembly/drawing): rebuild, properties, selection, dimensions, and configurations.

| Operation | Status | Tool / Notes |
|---|---|---|
| `Save3` / `SaveAs4` | Implemented | `save_file`, `save_as`, `save_part`, `save_assembly` |
| `ForceRebuild3` | Implemented | `rebuild_model`; also internal — called before SelectByID2 |
| `IModelDocExtension::GetWhatsWrong` / `GetWhatsWrongCount` | Implemented | `rebuild_model` — per-feature rebuild errors with `swFeatureError_e` names and fix hints |
| `IFeature::GetErrorCode2` / `GetParents` | Implemented | `rebuild_model` (fallback source, parent references) |
| `Parameter` (read dimension) | Implemented | `get_dimension` |
| `Parameter.SystemValue = x` (write dimension) | Implemented | `set_dimension` |
| `FirstFeature` / `GetNextFeature` | Implemented | `list_features`, internal tree walks |
| `FeatureByName` | Implemented | Internal — sweep/loft/selection |
| `IFeature.Name = x` (rename feature) | Implemented | `rename_feature` — settable property, read-back verified, collision-guarded |
| `EditSuppress2` / `EditUnsuppress2` | Implemented | `suppress_feature` |
| `EditDelete` (delete feature) | Implemented | `delete_feature` |
| `Extension.SetUserPreferenceInteger` (unit system) | Implemented | `set_units` — `swUnitSystem` set + read-back; `create_part(units=...)` routes through the same helper |
| `GetPathName` | Implemented | Internal — pack-and-go reference resolution |
| `GetTitle` | Implemented | Internal — model info |
| `GetDependencies2` | Implemented | `save_assembly` with `include_references=True` |
| `GetConfigurationNames` | Implemented | `list_configurations` |
| `ActiveConfiguration` | Implemented | `active` in every configuration reply; `get_dimension` with `configuration` |
| `ShowConfiguration2` | Implemented | `activate_configuration` |
| `AddConfiguration2` | Implemented | `add_configuration` (a copy of the active configuration or `copy_from`) |
| `CopyConfiguration` | Implemented (indirectly) | `add_configuration` with `copy_from` |
| `DeleteConfiguration2` | Implemented | `delete_configuration` |
| `GetAnnotations` (in 3D) | Implemented | `list_model_annotations`, `delete_model_annotation` |
| `InsertNote` (3D) | Implemented | `add_model_note` |
| `CustomPropertyManager.Get6/Set` | Implemented | `get_custom_properties`, `set_custom_property` |
| `Extension.CustomPropertyManager` | Implemented | `get_custom_properties` / `set_custom_property` with `configuration` |
| `SketchManager` (enter sketch) | Implemented | `create_sketch` |
| `ClearSelection2` | Implemented | Internal — used before multi-edge operations |
| `FeatureFillet3` | Implemented | `add_fillet` |
| `FeatureChamfer` | Implemented | `add_chamfer` |

---

### 2.3 Part API (`IPartDoc`)

Extends `IModelDoc2` for parts: body operations, material assignment, sheet metal.

| Operation | Status | Tool / Notes |
|---|---|---|
| `GetBodies2` — list solid bodies | Implemented | `get_body_mass_properties` lists every solid body with its volume; `save_body_as_part` resolves a body by name |
| `CreateSaveBodyFeature` (Save Bodies) | Implemented | `save_body_as_part` — extract one solid body to a standalone part file |
| `GetMaterialPropertyName2` | Implemented | `get_material`; `get_material_properties` reads the material's physical properties from its library |
| `SetMaterialPropertyName2` | Implemented | `set_material`, `get_material` |
| `GetBodies2` (surface bodies) | Implemented | `list_surface_bodies`: each surface body's faces, area, open edges (`IEdge.GetTwoAdjacentFaces2`) and whether it is closed |
| Sheet metal operations (`ISheetMetalFeatureData`) | Implemented | `get_sheet_metal_parameters` — thickness, bend radius, bend calculation, gauge, bend count |
| Bend calculation (`ICustomBendAllowance`) and gauge tables | Implemented | `create_base_flange` (`bend_calculation`, `gauge_table_path`, `gauge`), `set_sheet_metal_bend_parameters` — K-factor, bend allowance, bend deduction, bend table |
| Base flange / edge flange / miter flange / hem / closed corner | Implemented | `create_base_flange`, `add_edge_flange`, `add_miter_flange`, `add_hem` (insets through split lines, mitre gap), `edit_flange_profile` / `set_bend_radius` (`IEdgeFlangeFeatureData`, profile redrawn), `apply_gauge_table` (`IBaseFlangeFeatureData` on an existing part), `check_flat_pattern` (flat outline self-crossing), `add_closed_corner` (`IClosedCornerFeatureData`), `add_sketched_bend` (`InsertSheetMetal3dBend`), `add_jog` (two sketched bends; `InsertSheetMetalJog` builds nothing), `add_unfold` / `add_fold` (`InsertSheetMetalUnfold` / `InsertSheetMetalFold`), `convert_to_sheet_metal` (`InsertConvertToSheetMetal2`), `insert_forming_tool` / `pattern_forming_tool` (`InsertFormToolFeature`, `FeatureLinearPattern5`) (tab, curved-edge flange: still missing) |
| Flatten / fold | Implemented | `set_sheet_metal_flat` (suppresses the Flat-Pattern feature) |
| Weldment structural members (`InsertStructuralWeldment5`, `InsertWeldmentFeature`) | Implemented | `add_structural_member` (groups, miter, butt or no corner treatment, gaps, rotation, `AlignmentVector` / `AlignAxis`), `list_weldment_profiles`, `create_3d_sketch` / `add_3d_line` / `add_3d_arc` (`Insert3DSketch2`, `Create3PointArc`), `get_sketch_lengths`, `trim_extend_members` (`InsertWeldmentTrimFeature2`: butt, miter, weld gap), `trim_members_to_plane` (`InsertRefPlane` + `InsertCutSurface`), `miter_corner` (`InsertMoveFace3` + bisector plane cuts), `get_body_mass_properties` (`IMassProperty2.SelectedItems`), `add_end_cap` (`InsertEndCapFeature3`), `add_gusset` (`InsertGussetFeature2`), `get_structural_member` / `edit_structural_member` (`IStructuralMemberFeatureData` + `ModifyDefinition`), `create_weldment_profile` (`SaveAs3` to `.sldlfp`), `manage_cut_list` (`IBodyFolder`, cut list folder `Name`, `ExcludeFromCutList`, `CustomPropertyManager.Add3`), `insert_weldment_cut_list` (`IView.InsertWeldmentTable`) |
| `GetFeatureManagerDesignTree` | Implemented (indirectly) | `list_features` |
| Multi-body: `InsertCombineFeature` | Implemented | `combine_bodies` (add, subtract, common; bodies by a point) |
| `InsertShell` | Implemented | `add_shell` (`IModelDoc2.InsertFeatureShell`) |
| `InsertRib` | Implemented | `add_rib` |
| `InsertDome` | No API route | Runs and builds nothing on 2025; no `CreateDefinition` ID (pitfall #82) |
| `InsertSplit` | Implemented | `split_body` (`PreSplitBody` / `PostSplitBody2`, by a plane) |

---

### 2.4 Assembly API (`IAssemblyDoc`)

Extends `IModelDoc2` for assemblies: component insertion, mating, explode views, BOM.

| Operation | Status | Tool / Notes |
|---|---|---|
| Batch insert (`AddComponent4`, `AddComponent5`, `Transform2`, `FixComponent`, `UnfixComponent`, `EditRebuild3`) | Implemented | `insert_components` (1 to 100 origins with readback) |
| Sub-assembly mates (`GetModelDoc2`, `OpenDoc6`, `ActivateDoc3`, `Save3`, `CloseDoc`) | Implemented | `add_mate`, `list_mates`, `delete_mate` with `subassembly` |
| `AddComponent5` — insert component | Implemented | `insert_component` (`rotation`, `anchor`) |
| `IComponent2.Transform2` — read and set placement | Implemented | `get_component_transform`, `set_component_transform` |
| Component configuration (`AddComponent4` config name, `IComponent2.ReferencedConfiguration`) | Implemented | `insert_component` (`configuration`), `set_component_configuration` |
| `IRouteManager.StartRoute`, `AddToRoute`, `CreateRouteLine`, `ExitRoute` | Implemented | `create_route` builds an electrical harness in a saved assembly and can finish at an existing connector with `end_component` |
| `IsRouteAssembly`, `GetAllRouteSegmentIDs`, `IElectricalRoute.GetSketchSegments`, `GetRouteProperty`, `GetWires` | Implemented | `list_routes` reads segment lengths, bend radii and wires |
| `GetComponents` — list components | Implemented | `list_components` |
| `GetComponentByName` | Implemented | `list_components` names them; component tools take those names |
| `AddMate5` — add mate constraint | Implemented | `add_mate` (lock; limit distance and angle via `min_*`/`max_*`) |
| List mates (`MateGroup` sub-features, `IMate2`) | Implemented | `list_mates` |
| Minimum component gap and closest points (`IModelDoc2.ClosestDistance`) | Experimental | `measure_clearance` |
| Sample a mate, check contacts and restore (`IDimension.SetSystemValue3`, `IMate2.Flipped`, `EditRebuild3`, `IInterferenceDetectionMgr`) | Experimental | `sweep_mate` |
| Edit and delete mates (`IMate2.DisplayDimension`, `Flipped`, `EditDelete`) | Implemented | `edit_mate`, `delete_mate` |
| Poses per configuration (`IDimension.SetSystemValue3` this/named configurations, reopen and compare `IComponent2.Transform2`) | Implemented | `edit_mate` (`configurations`), `verify_configuration_poses` |
| `CheckInterferences` | Simulated | `check_interference` (real adapter path present) |
| Exploded view and steps (`CreateExplodedView`, `AddExplodeStep2`) | Implemented | `add_explode_step`, `list_explode_steps`, `delete_explode_step` |
| Collapse / explode (`ShowExploded2`) | Implemented | `set_exploded` |
| `AutoExplode` | Implemented | `auto_explode` (the move read back from the components) |
| BOM management (`IBomTable`) | Implemented | `insert_bom_table` |
| Linear component pattern (`FeatureLinearPattern5` in an assembly) | Implemented | `pattern_components_linear` |
| Circular component pattern (`FeatureCircularPattern5` in an assembly) | Implemented | `pattern_components_circular` |
| Mirror component (`IAssemblyDoc::MirrorComponents3`) | Implemented | `mirror_components` (copies) |
| Smart mates | **Missing** (Low) | Smart-mate via drag |
| Simulation-ready assembly check | **Missing** (Low) | Pre-simulation validation |

---

### 2.5 Drawing API (`IDrawingDoc`)

Extends `IModelDoc2` for drawings: sheets, views, annotations, BOM tables, revision tables.

| Operation | Status | Tool / Notes |
|---|---|---|
| `CreateDrawViewFromModelView3` | Implemented | `create_drawing_view` |
| `CreateSectionViewAt5` | Implemented | `create_section_view` (through a model point) |
| `CreateDetailViewAt4` | Implemented | `create_detail_view` (around a model point) |
| `CreateAuxiliaryViewAt2` | Implemented | `create_auxiliary_view` (square to an edge through a model point) |
| `CreateUnfoldedViewAt3` | Implemented | `create_projected_view` |
| `ActivateView` | Implemented | Internal: section, detail, projected views, dimensions |
| Sheet setup (`IDrawingDoc::SetupSheet5`, `ISheet::GetProperties2`) | Implemented | `update_sheet_format` |
| Add, list, activate and delete sheets (`NewSheet4`, `GetSheetNames`, `ActivateSheet`, `DeleteSelection2`) | Implemented | `add_sheet`, `list_sheets`, `activate_sheet`, `delete_sheet` |
| Rename/reorder sheets | **Covered** | `rename_sheet`, `reorder_sheets` |
| `AddBomTable4` — insert BOM table | Implemented | `insert_bom_table` |
| Revision table (`InsertRevisionTable2`, `AddRevision`) | Implemented | `add_revision`, `list_revisions` |
| Edit and delete drawing annotations (`INote::SetText`, `IDisplayDimension::SetText`, `IAnnotation::SetPosition2`, `DeleteSelection2`) | Implemented | `edit_drawing_annotation`, `delete_drawing_annotation` |
| Exploded drawing view (`IView::ShowExploded`, `IsExploded`) | Implemented | `set_drawing_view_exploded` |
| General table | **Covered** | `add_general_table` (cells read back) |
| `IView::GetOutline`, `ModelToViewTransform` | Implemented | `analyze_drawing_views`; model points mapped onto the sheet |
| Per-view scale (`IView::ScaleRatio`, `UseSheetScale`) | Implemented | `set_view_scale` |
| Move/align views (`IView::Position`, `AlignWithView`) | Implemented | `move_drawing_view`, `align_drawing_view` |
| Break view | **Covered** | `create_break_view` (break lines between two model points; read back by how much the view shortens). Broken-out sections remain |
| Crop view | **Covered** | `crop_view` (a circle around a model point) |
| Move one annotation and read both positions (`IAnnotation::SetPosition2`, `GetPosition`) | Implemented | `edit_drawing_annotation` |
| Filter imported dimensions (`IDrawingDoc::InsertModelAnnotations3`, `IDimension::FullName`, `DeleteSelection2`) | Implemented | `insert_model_dimensions` |
| Linear arc ends (`IDimension::SetArcEndCondition`, `GetArcEndCondition`) | Implemented | `add_dimension` |
| Dimension in drawing (`AddDimension2`) | Implemented | `add_dimension` (not in detail views) |
| Auto-dimension (`AutoDimension`) | Implemented | `auto_dimension_view` (baseline, chain, ordinate) |
| Geometric tolerance (FCF) | Implemented | `add_gtol` |
| Surface finish symbol (`InsertSurfaceFinishSymbol3`) | Implemented | `add_surface_finish` |
| Weld symbol | **Covered** | `add_weld_symbol` (ANSI types, size, length, arrow/other/both, field, all around; texts read back) |
| Datum target | **Covered** | `add_datum_target` (e.g. A1 on an edge) |
| Balloons (`CreateAutoBalloonOptions`, `AutoBalloon5`) | Implemented | `add_balloons` (item numbers read back) |
| Center mark auto-insert (`IView::AutoInsertCenterMarks2`) | Implemented | `auto_center_marks` — holes / fillets / slots in a named view, before/after count reported |
| Centerline auto-insert | **Covered** | `add_centerlines` (`IDrawingDoc::InsertCenterLine2` on the selected view) |
| Hole callout (`AddHoleCallout2`) | Implemented | `add_hole_callout` |
| Note | Implemented | `add_note` |
| Layer management | **Covered** | `add_drawing_layer`, `list_drawing_layers` (colour, visibility, current) |
| Print/plot drawing (`PrintOut4`) | Implemented | `print_document` |
| `IDrawingDoc::RebuildAndSave` | No API route | Not in the SOLIDWORKS 2025 type library; use `rebuild_model` then `save_file` |

---

### 2.6 Sketch API (`ISketchManager` / `ISketch`)

| Operation | Status | Tool / Notes |
|---|---|---|
| `InsertSketch` (enter/exit) | Implemented | `create_sketch`, `exit_sketch` |
| `CreateLine` | Implemented | `add_line` |
| `CreateCircle` | Implemented | `add_circle` |
| `CreateCornerRectangle` | Implemented | `add_rectangle` |
| `CreateArc` (center-point) | Implemented | `add_arc` |
| `CreateSpline` | Implemented | `add_spline` |
| `CreateParabola` | Implemented | `add_parabola` |
| `CreateEllipse` | Implemented | `add_ellipse` |
| `CreatePolygon` | Implemented | `add_polygon` |
| `SketchMirror` | Implemented | `sketch_mirror` |
| `SketchOffset4` | Implemented | `sketch_offset` |
| `CreateLinearSketchStepAndRepeat` | Implemented | `sketch_linear_pattern` |
| `CreateCircularSketchStepAndRepeat` | Implemented | `sketch_circular_pattern` |
| `AddRelation` (via ISketchRelationManager) | Implemented | `add_sketch_constraint` |
| `AddSmartDimension2` | Implemented | `add_sketch_dimension` |
| Trim and extend (`SketchTrim`, `SketchExtend`) | Implemented | `sketch_trim` (closest, corner), `sketch_extend` |
| Split entities (`SplitOpenSegment`) | Implemented | `sketch_split` |
| Sketch text (`IModelDoc2::InsertSketchText`) | Implemented | `add_sketch_text` |
| Convert entities (`SketchUseEdge3`) | Implemented | `sketch_convert_entities` (a face or edges) |
| Intersection curve (`Sketch3DIntersections`) | Implemented | `sketch_intersection_curve` |
| 3D sketch | Implemented | `create_3d_sketch`, `add_3d_line`, `add_3d_arc`; `add_spline` takes `z` in a 3D sketch and closes with `closed` (`CreateSpline2`) |
| `ISketch::GetConstrainedStatus` | Implemented | `check_sketch_fully_defined`, `fully_define_sketch` |
| `ISketchManager::FullyDefineSketch` | Implemented | `fully_define_sketch` |
| Sketch fillet and chamfer (`CreateFillet`, `CreateChamfer`) | Implemented | `sketch_fillet`, `sketch_chamfer` |
| `SketchChamfer` | Implemented | `sketch_chamfer` |
| Dynamic mirror (live symmetry) | No API route | `InsertSketchMirror` is not in the SOLIDWORKS 2025 type library; `sketch_mirror` mirrors once |
| Sketch picture / texture | **Missing** (Low) | Import image as sketch reference |
| 3-point arc (`Create3PointArc`) | Implemented | `add_arc_3_point` |
| Parabolic / conic arc | Implemented | `add_parabola` (`CreateParabola`); `CreateConic` builds the same parabola-type entity, so there is no separate conic tool |

---

### 2.7 Feature Manager API (`IFeatureManager`)

| Operation | Status | Tool / Notes |
|---|---|---|
| `FeatureExtrusion3` / `FeatureExtrusion2` | Implemented | `create_extrusion` |
| `FeatureCut4` / `FeatureCut3` | Implemented | `create_cut_extrude` |
| `FeatureRevolve2` | Implemented | `create_revolve` |
| `InsertProtrusionSwept4` | Implemented | `create_sweep` |
| `InsertProtrusionBlend2` (loft) | Implemented | `create_loft` |
| `FeatureFillet3` | Implemented | `add_fillet` |
| `InsertFeatureChamfer` | Implemented | `add_chamfer` |
| `InsertShell` | Implemented | `add_shell` |
| `InsertRib` | Implemented | `add_rib` |
| Linear pattern (`FeatureLinearPattern5`) | Implemented | `pattern_linear` (one or two directions; cuts and bosses) |
| Circular pattern (`FeatureCircularPattern5`) | Implemented | `pattern_circular` (cuts and bosses; the reply says whether material was added or removed) |
| Mirror feature (`InsertMirrorFeature2`) | Implemented | `mirror_feature` |
| Cosmetic thread (`InsertCosmeticThread3`) | Implemented (ISO) | `add_cosmetic_thread` |
| Hole Wizard (`HoleWizard5`) | Implemented (ISO) | `add_hole`: simple, counterbore, countersink, tapped (with cosmetic threads); ANSI sizes not yet |
| Draft feature (`InsertMultiFaceDraft`) | Implemented (neutral plane) | `add_draft`; parting-line and step drafts not yet |
| `InsertDome` | No API route | Runs and builds nothing on 2025; no `CreateDefinition` ID (pitfall #82) |
| `InsertSplit` | Implemented | `split_body` |
| `InsertScale` | **Covered** | `scale_body` (checked by the volume ratio) |
| Thicken (`FeatureBossThicken`) | Implemented | `thicken_surface` (side 1, side 2, both, fill volume) |
| Wrap feature (`InsertWrapFeature2`) | Implemented | `add_wrap` (emboss, deboss, scribe; judged by the change) |
| Flex feature | No API route | `InsertFlexFeature` builds a Flex feature that does not change the body, and there is no feature-data interface to set it (pitfall #98) |
| `InsertCutSurface` | Implemented | `cut_with_surface` (a surface body or plane cuts the solids) |
| Cut-revolve (`FeatureRevolve2`, `IsCut`) | Implemented | `create_cut_revolve` |
| Cut-sweep (`InsertCutSwept5`) | Implemented | `create_cut_sweep` (profile or circular) |
| Cut-loft (`InsertCutBlend`) | Implemented | `create_cut_loft` |
| `InsertBoundaryBoss` | Implemented | `create_boundary_boss` and `create_boundary_cut` use `InsertNetBlend` types 1 and 3 with `WantsSolid` enabled. |
| Surfaces from sketches | Implemented | `create_extruded_surface` (`FeatureExtruRefSurface3`), `create_revolved_surface` (`InsertRevolvedRefSurface`), `create_planar_surface` (`InsertPlanarRefSurface`), `create_swept_surface` (`InsertSweepSurface3`, guides on mark 2, `swTwistControlType_e`), `create_lofted_surface` (`InsertLoftRefSurface2`), `create_boundary_surface` (`InsertNetBlend` type 2; model edges as curves; end conditions not settable through the API) |
| Surface edits | Implemented | `knit_surfaces` (`InsertSewRefSurface`, solid via `ISurfaceKnitFeatureData.UseTryToFormSolid`), `create_filled_surface` (`InsertFillSurface2`, contact only; curvature control and optimize not settable through the API), `trim_surface` (`PreTrimSurface` / `PostTrimSurface`, standard and mutual), `untrim_surface` (`InsertUntrimSurface2`), `extend_surface` (`InsertExtendSurface`), `offset_surface` (`InsertOffsetSurface`) |
| Face edits | Implemented | `move_face` (`InsertMoveFace3`: offset, translate by `TranslationParams`, rotate by `RotationParams`), `delete_face` (`InsertDeleteFace2`: delete, patch, fill), `add_surface_fillet` (`FeatureFillet3` on surface edges; face fillets through `ISimpleFilletFeatureData2`, side by `ReverseFaceNormal` + `ModifyDefinition`; curvature-continuous and conic profiles through `ISimpleFilletFeatureData2` for edges too) |
| Surface mirror and reads | Implemented | `mirror_surface` (`InsertMirrorFeature2` on surface bodies, knit), `list_edges` (`CurveParamData`, `ICurve.GetLength3` / `GetTessPts`), `trace_sketch_picture` (`ISketchPicture.GetPixelmap` / `GetPointOnSketchFromPixel`) |
| Ruled surface, delete hole, cavity volume | Implemented | `create_ruled_surface` (`InsertRuledSurfaceFromEdge2`, edges mark 4, plane mark 1, then `IRuledSurfaceFeatureData` by `ModifyDefinition`), `delete_hole` (`IModelDoc2.InsertDeleteHole`), `measure_cavity_volume` (Shell suppressed, `IModeler.CreateBodyFromBox3` + `IBody2.Operations2` intersect), `get_sketch_geometry` (`ISketch.GetSketchSegments`, spline `GetPoints2`, ellipse axis points) |
| Reference curves | Implemented | `create_curve_through_points` (`InsertCurveFileBegin` / `Point` / `End`), `create_projected_curve` (`InsertProjectedSketch2`), `create_composite_curve` (`InsertCompositeCurve`), `create_helix` (`InsertHelix`) |
| `InsertDeformSurface` | No API route | No deform call in the SOLIDWORKS 2025 type library |
| `InsertFreeform` | **Missing** (Low) | Freeform surface push/pull |
| `InsertMoldCavity` | Implemented | `create_mold_cavity` via `IAssemblyDoc.InsertCavity4` |

---

### 2.8 Configuration API (`IConfiguration` / `IConfigurationManager`)

| Operation | Status | Tool / Notes |
|---|---|---|
| `GetConfigurationNames` | Implemented | `list_configurations` |
| `ShowConfiguration2` (activate) | Implemented | `activate_configuration` |
| `AddConfiguration2` (create) | Implemented | `add_configuration` |
| `CopyConfiguration` | Implemented (indirectly) | `add_configuration` with `copy_from` copies every dimension value |
| `DeleteConfiguration2` | Implemented | `delete_configuration` (not the active one, never the last) |
| `IConfiguration.Name` | Implemented | `active` in every configuration reply |
| `IDimension.SetSystemValue3` (this / all / named) | Implemented | `set_dimension` with `configurations`; `get_dimension` with `configuration` reads by activating it |
| `IConfiguration.Comment` | Implemented | `add_configuration` with `comment` (read back) |
| Design table (`IDesignTable`, the embedded worksheet) | Implemented | `create_design_table`, `read_design_table`, `edit_design_table`, `delete_design_table` |
| `GetDesignTable` | Implemented | `read_design_table` |
| `InsertFamilyTableMate` | No API route | Not in the SOLIDWORKS 2025 type library; `edit_mate` sets a mate per configuration |
| Exploded views per configuration (`GetExplodedViewNames2(config)`, `CreateExplodedView`) | Implemented | `add_exploded_view`; `set_exploded` with `view` (activates its configuration); `views_by_configuration` in every explode reply; configurations of assemblies |
| Display states | Implemented | `list_display_states`, `add_display_state`, `rename_display_state`, `apply_display_state` |
| Derived configurations | Implemented | `add_configuration` with `derived` (parent read back) |

---

### 2.9 Selection API (`IModelDocExtension::SelectByID2` / `ISelectionMgr`)

| Operation | Status | Tool / Notes |
|---|---|---|
| `SelectByID2` (by entity name + type) | Implemented | Internal — used by fillet, chamfer, cut |
| `SelectByID2` (by coordinate) | Implemented | Internal — coordinate-based edge selection |
| `Select2` (via `IFeature`) | Implemented | `select_feature` (`FeatureByName` + `Select2`, with `append`); sweep/loft profile selection |
| `IEntity::Select4` + `ISelectionMgr::CreateSelectData` | Implemented | `select_face_edges` — multi-select every edge of a face (by point / side / plane, `edge_type` filter) |
| `IFace2::GetEdges` / `GetClosestPointOn`, `ICurve::IsCircle` / `CircleParams` | Implemented | `select_face_edges` face resolution and edge description |
| `ClearSelection2` | Implemented | Internal |
| `ForceRebuild3` (pre-selection rebuild) | Implemented | Internal |
| `GetSelectedObjectCount2` | Implemented | `get_selected_entities`; `selection_count` in `select_feature` / `select_face_edges` |
| `GetSelectedObject6` | Implemented | `get_selected_entities` |
| `ISelectionMgr::GetSelectedObjectsComponent4` | Implemented | `get_selected_entities` names each entity's `component` in an assembly |
| Selection filters | **Missing** (Low) | Filter selection to faces/edges/vertices |

---

### 2.10 Equations / Global Variables (`IEquationMgr`)

| Operation | Status | Tool / Notes |
|---|---|---|
| `Value` (evaluated) | Implemented | `list_equations` (model units) |
| `GetCount` | Implemented | `list_equations` |
| `Equation` (get / put) | Implemented | `list_equations`; `edit_equation` puts the text and reads it back |
| `Add2` | Implemented | `add_equation` (all configurations; `Add3` refuses under late binding) |
| `Delete` | Implemented | `delete_equation` |
| External file (`FilePath`, `LinkToFile`, `UpdateValuesFromExternalEquationFile`) | Implemented | `link_equation_file`; `list_equations` reports the `linked_file` |
| Global variables (`GlobalVariable`) | Implemented | `add_equation` with `"Name" = value`; `list_equations` flags them |
| Linked values | No API route | Nothing in the type library creates one (`IDisplayDimension.IsLinked` / `Unlink` only); use `add_equation` global variables |

---

### 2.11 Mass Properties (`IMassProperty`)

| Operation | Status | Tool / Notes |
|---|---|---|
| Volume | Implemented | `calculate_mass_properties` |
| Surface area | Implemented | `calculate_mass_properties` |
| Mass | Implemented | `calculate_mass_properties` |
| Center of mass | Implemented | `calculate_mass_properties` |
| Moments of inertia (Ixx, Iyy, Izz, Ixy, Ixz, Iyz) | Implemented | `calculate_mass_properties` |
| Principal axes | Missing | `principal_axes` of `calculate_mass_properties` is always null |
| Per-body mass props (multi-body) | Implemented | `get_body_mass_properties` |
| Per-component mass props (assembly) | Implemented | `get_component_mass_properties` |
| Override mass / center of mass | Implemented | `override_mass_properties` (active configuration; `clear` restores the computed values) |

---

### 2.12 Geometry / Topology API (`IFace2`, `IEdge`, `IVertex`, `IBody2`)

| Operation | Status | Tool / Notes |
|---|---|---|
| `GetFaces` | Implemented | `list_faces` (also `select_face_edges`): every face of every solid body |
| `IFace2::GetArea` | Implemented | `list_faces`: `area_mm2` |
| `IFace2::Normal` | Implemented | `list_faces`: outward `normal` of planes (with `ISurface` parameters for cylinders, cones, spheres and tori) |
| `IEdge::GetCurve` | Implemented | `list_edges` (`curve`) |
| `IEdge::GetLength` | Implemented | `list_edges` (`length_mm`) |
| `IVertex::GetPoint` | Implemented | `list_edges` (`start_mm`, `end_mm`) |
| `IBody2::GetMassProperties` | Implemented | `get_body_mass_properties` |
| Bounding box (`GetBox`, extreme points) | Implemented | `verify_model` (`bounding_box_mm`), every feature's `measured_change`, `import_model` |
| Ray intersection (`IModelDocExtension::RayIntersections`) | Implemented | `cast_rays` (hits nearest first, entering or leaving, normals, face areas, material length) |
| Sheet metal flat pattern geometry | Implemented | `set_sheet_metal_flat`, `check_flat_pattern` (flat extents, outline self-overlap), `export_flat_pattern` |

---

### 2.13 Materials API (`IPartDoc` / `IMaterial`)

| Operation | Status | Tool / Notes |
|---|---|---|
| `GetMaterialPropertyName2` | Implemented | `get_material`; `get_material_properties` reads the material's physical properties from its library |
| `SetMaterialPropertyName2` | Implemented | `set_material` |
| Material library (`ISwAppExt::GetMaterialDatabaseFileNames`) | Implemented | `list_available_materials` |
| Custom material creation (`.sldmat` library in the configured custom folder) | Implemented | `create_material`, `delete_material` (server-owned library; assigned and density read back) |
| Material appearance / color | Implemented | `apply_appearance` (library `.p2m` files), `set_appearance` (colour) |
| Remove material (`SetMaterialPropertyName2` with no name) | Implemented | `remove_material` (read back) |

---

### 2.14 Reference Geometry (`IRefPlane`, `IRefAxis`, `IRefPoint`)

| Operation | Status | Tool / Notes |
|---|---|---|
| Select named plane for sketch | Implemented | `create_sketch` resolves "Top/Front/Right" |
| `InsertRefPlane` (reference plane) | Implemented | `create_reference_plane` — offset from a plane/face |
| `InsertAxis2` (reference axis) | Implemented | `create_axis` — from two principal planes, or along a line in a hidden 3D sketch (through a point along a direction, or two points); `IRefAxis.GetRefAxisParams` reads it back |
| `InsertReferencePoint` | Implemented | `create_reference_point` — along an edge (distance / %) or at a face centre |
| Mate references | **Missing** (Low) | Persistent mate references on a model |
| Mate references | **Missing** (Low) | Persistent mate references on a model |
| Bounding box reference (`InsertGlobalBoundingBox`) | Implemented | `add_bounding_box` (best fit or square to a plane; the size read back from its configuration properties) |

---

### 2.15 Appearances / Display (`IDisplayStateMgr`, `IAppearanceSetting`)

| Operation | Status | Tool / Notes |
|---|---|---|
| Set part/body/face colour (`MaterialPropertyValues`) | Implemented | `set_appearance` |
| Assign library appearance (`CreateRenderMaterial`, `AddDisplayStateSpecificRenderMaterial`) | Implemented | `find_appearances`, `apply_appearance`, `list_appearances`, `remove_appearance` (part, body or face; read back) |
| Display states | Implemented | `list_display_states`, `add_display_state`, `rename_display_state`, `apply_display_state` |
| `IModelDoc2::ViewZoomtofit2`, `ShowNamedView2`, `IModelView.DisplayMode` | Implemented | `set_view`, `get_view` (orientation, zoom and display mode read back) |
| Render with PhotoView 360 | **Missing** (Low) | High-fidelity render |
| Section view (3D) (`IModelViewManager.CreateSectionView`) | Implemented | `set_model_section`, `clear_model_section` (one plane; read back) |

---

### 2.16 File Format Import/Export (Extended)

| Operation | Status | Tool / Notes |
|---|---|---|
| Export volume and solid count (`LoadFile4`, `GetBodies2`, `GetMassProperties`) | Implemented | `validate_export` (STL volume from triangles) |
| Import diagnostics and body selection (`IBody2::Select2`, `IFeatureManager::InsertDeleteBody2`) | Implemented | `import_model` |
| STEP export | Implemented | `export_step` |
| IGES export | Implemented | `export_iges` |
| STL export | Implemented | `export_stl` |
| PDF export | Implemented | `export_pdf` |
| DWG/DXF export | Implemented | `export_dwg` |
| Image export (JPG/PNG) | Implemented | `export_image` |
| 3MF export (`SaveAs3`, .3mf) | Implemented | `export_3mf` (mesh read back) |
| OBJ export | **No API route** | `SaveAs3` to `.obj` writes nothing (error 256) |
| ACIS (SAT) export | **Covered** | `export_sat` (ACIS version read back) |
| Parasolid export (`SaveAs3`, .x_t / .x_b) | Implemented | `export_parasolid` |
| VRML export | **No API route** | `SaveAs3` to `.wrl` opens a modal export dialog |
| AMF export | **Covered** | `export_amf` (unit, mesh and box read back) |
| DXF flat-pattern export | Implemented | `export_flat_pattern` |
| eDrawings export | **No API route** | `SaveAs3` to `.eprt` opens a modal configurations dialog |
| Import STEP/IGES/Parasolid (`LoadFile4`) | Implemented | `import_model` |
| Import DXF/DWG | **Covered** | `import_dxf` (into a new part sketch; segments and size read back) |

---

### 2.17 Pack and Go / References

| Operation | Status | Tool / Notes |
|---|---|---|
| `IModelDocExtension::GetPackAndGo` | Implemented | `pack_and_go_assembly` (native path) |
| `IPackAndGo::SavePackAndGo` | Implemented | `pack_and_go_assembly` |
| `IPackAndGo::SetSaveToName` | Implemented | Internal |
| `IPackAndGo::FlattenToSingleFolder` | Implemented | Internal |
| `GetDependencies2` (fallback) | Implemented | `save_assembly` include_references |
| Update file references (`ReplaceReferencedDocument`) | Implemented | `replace_reference`, `replace_references` |
| Find and repair broken references (`GetDocumentDependencies2`) | Implemented | `list_references` then `replace_reference` or `replace_references` |
| `IModelDoc2::FileFindReferences` | **Missing** (Low) | List where-used |

---

### 2.18 Macros and VBA (`ISldWorks::RunMacro2`, `IVBAMacro`)

| Operation | Status | Tool / Notes |
|---|---|---|
| Generate VBA code (template) | Implemented | `generate_vba_code` |
| Run an existing VBA macro | Implemented | `execute_macro` (`RunMacro2`) |
| Start/stop macro recording | No API route | SolidWorks exposes no macro recorder to automation; the tools were retired |
| Export/import macro | **Missing** (Low) | .swp file management |

---

### 2.19 Simulation / Analysis (SolidWorks Simulation / Flow)

> These require the SolidWorks Simulation and/or Flow Simulation add-in to be licensed and loaded.

| Operation | Status | Tool / Notes |
|---|---|---|
| FEA study creation | **Covered** | `create_study` (linear static with H-adaptive, frequency, buckling), `set_study_material`, `list_studies`, `list_study_setup`, `remove_study_item` |
| FEA loads and fixtures | **Covered** | `add_fixture` (fixed, immovable, roller, hinge, symmetry), `add_load` (force, pressure, torque; faces or beams, per length), `add_remote_load`, `add_gravity`. No bearing loads: `AddBearingLoad` crashed SOLIDWORKS with a coordinate system made through the API |
| Beam and truss studies (frames) | **Covered** | `set_study_beams`; supports and point loads through solid blocks (no joint picks) |
| Assembly studies | **Covered** | `create_study` on an assembly, faces named by component, `set_study_material` per component |
| Contacts and connectors | **Covered** | `add_contact_set` (no penetration, bonded, free), `add_bolt_connector`, `add_pin_connector`; `get_study_results` gives `connector_forces`. No friction, springs, bearings or weld connectors |
| Frequency (modal) and buckling studies | **Covered** | `create_study` with `study_type` and `modes`; `get_study_results` gives frequencies and mass participation, or load factors |
| FEA mesh generation | **Covered** | `mesh_study`, or meshed by `run_study`; `add_mesh_control` on faces or edges |
| FEA result extraction | **Covered** | `get_study_results`: displacement, von Mises, automatic factor of safety, supplied strength ratios per study and component, tensile fallback for parts, reactions, beam stresses, connector forces, per-component stress on assemblies; `probe_study_results` at points (nearest node) |
| Flow simulation | **Covered** | `create_flow_project`, `add_flow_boundary`, `add_flow_goal`, `run_flow_project`, `get_flow_results`, `get_flow_field` (min/max and values at points), `set_flow_heat_transfer`, `add_flow_heat_source`, `set_flow_ambient`, `set_flow_mesh`, `export_flow_plot` (colour maps), `add_flow_lids`: internal and external flow, forces and heat transfer on parts and assemblies (no fans, porous media, rotating regions, moving walls or transient runs: not in the documented API) |
| Thermal studies | **Covered** | `create_study` (thermal), `add_thermal_load` (temperature, heat power, heat flux, convection), `set_thermal_transient` (time steps from a starting temperature); `get_study_results` gives temperatures, heat flux and a transient's history |
| Fatigue study | **Covered** | `create_study` (fatigue), `add_fatigue_event` (constant amplitude, fully reversed, zero based or a ratio, Kf); life, damage and load factor. Library S-N curves only; no mean-stress correction (the solve ignores it) |
| Motion study | **Covered** | `create_motion_study` (Motion Analysis, gravity), `add_motion_motor` (rotary or linear; constant, distance then hold, oscillating; relative to another component), `add_motion_spring` (linear), `add_motion_force` (constant, on a face), `add_motion_torque`, `add_motion_damper`, `run_motion_study`, `get_motion_results` (origins and rotation by frame), `trace_motion_point` (assembly path, length, bounds and sampled reach). No reaction forces |
| Design study (optimisation) | **Missing** (Low) | SW Simulation Premium |

---

## 3. Missing High-Priority Tools

These are the most impactful gaps — operations that a typical modeling workflow needs and that the current server cannot handle with real COM calls.

---

### 3.2 Configuration Management Tools (done)

**Why needed:** Almost all real SW parts have multiple configurations (material variants, size families). Without the ability to switch, create, and inspect configurations, the server cannot support parametric variant workflows.

**Tools to add:**
- `switch_configuration(name: str)` → `IModelDoc2::ShowConfiguration2`
- `get_active_configuration()` → `IModelDoc2::ConfigurationManager::ActiveConfiguration`
- `add_configuration(name: str, copy_from: str | None)` → `IModelDoc2::AddConfiguration3`
- `delete_configuration(name: str)` → `IModelDoc2::DeleteConfiguration2`

**Adapter method:** `pywin32_adapter.py` via the COM executor.

---

### 3.3 Custom Properties (Real Implementation)

**Why needed:** `get_file_properties()` returns hard-coded simulated data. Custom properties are used for BOM, revision tracking, and PLM integrations. This is one of the most-used SW API features in enterprise workflows.

**Tools to add:**
- `get_custom_properties(config_name: str | None)` → `IModelDoc2::Extension::CustomPropertyManager::Get6`
- `set_custom_property(name: str, value: str, config_name: str | None)` → `ICustomPropertyManager::Set3`
- `delete_custom_property(name: str, config_name: str | None)` → `ICustomPropertyManager::Delete2`

---

### 3.4 Material Assignment (Real Implementation)

**Why needed:** `get_material_properties()` is entirely simulated. Assigning the correct material drives mass properties, simulation, and BOM data. This is a basic modeling task.

**Tools to add:**
- `set_material(material_name: str, library: str | None)` → `IPartDoc::SetMaterialPropertyName2`
- `get_material()` → `IPartDoc::GetMaterialPropertyName2` (real call)
- `list_available_materials(library: str | None)` → filesystem scan of SW material DB

---

### 3.5 Feature Pattern Tools

**Why needed:** Linear/circular patterns are the most common operation for creating arrays of holes, bosses, or cuts. There is no pattern tool today.

**Tools to add:**
- `create_linear_pattern(feature_name: str, direction: str, spacing: float, count: int, direction2: str | None, spacing2: float | None, count2: int | None)` → `IFeatureManager::FeatureLinearPattern3`
- `create_circular_pattern(feature_name: str, axis: str, angle: float, count: int)` → `IFeatureManager::FeatureCircularPattern3`
- `mirror_feature(feature_name: str, mirror_plane: str)` → `IFeatureManager::InsertMirrorFeature2`

---

### 3.6 Hole Wizard Tool

**Why needed:** Hole Wizard creates parametric, standards-compliant holes (clearance holes, tapped holes, counterbores, countersinks) that appear correctly in BOMs and drawings. Raw cut-extrude cannot encode the fastener standard.

**Tools to add:**
- `create_hole_wizard(standard: str, type: str, size: str, depth: float | None, position_x: float, position_y: float, plane: str)` → `IFeatureManager::HoleWizard5`

---

### 3.7 Convert Entities (Sketch)

**Why needed:** "Convert Entities" projects existing model edges/faces into the active sketch. This is used in nearly every sketch-on-face workflow (e.g., pocket on a face that matches the face boundary). Without it, users must manually redraw geometry.

**Tools to add:**
- `sketch_convert_entities(entity_names: list[str])` → `ISketchManager::SketchConvertEntities`

---

### 3.8 Trim / Extend Entities (Sketch)

**Why needed:** After adding multiple intersecting sketch entities (circles, lines), you need to trim the unwanted portions. This is required for any complex profile (slots with rounded ends, keyways, etc.).

**Tools to add:**
- `sketch_trim(entity_name: str, trim_location_x: float, trim_location_y: float)` → `ISketchManager::SketchTrim5`

---

### 3.9 Run Existing Macro

**Why needed:** The `generate_vba_code` tool generates code but cannot execute it. Closing the loop by running a saved `.swp` macro file would unlock complex operations not directly supported by the MCP API surface.

**Tools to add:**
- `run_macro(macro_path: str, module_name: str, sub_name: str)` → `ISldWorks::RunMacro2`

---

### 3.10 Assembly Component Operations

**Why needed:** Creating assemblies currently only creates the assembly document; no components can be inserted or mated. This gap makes the assembly workflow unusable end-to-end.

**Tools to add:**
- `insert_component(part_path: str, position: list[float] | None)` → `IAssemblyDoc::AddComponent5`
- `list_components()` → `IAssemblyDoc::GetComponents`
- `add_mate(type: str, entity1: str, entity2: str, flip: bool, distance: float | None)` → `IAssemblyDoc::AddMate5`
- ~~`delete_mate(mate_name: str)`~~ Done: `list_mates`, `edit_mate`, `delete_mate`

---

### 3.11 Bounding Box

**Why needed:** Knowing a model's bounding box is essential for packaging, clearance checks, shipping box sizing, and aligning components in an assembly. Currently no tool exposes this.

**Tools to add:**
- `get_bounding_box()` → `IModelDoc2::GetBox` → returns min/max XYZ in metres

---

### 3.12 Shell Feature

**Why needed:** Shelling is the standard way to make a solid into a hollow enclosure (product housings, cases, cups). Currently the only way to hollow a part is manual sketch+cut operations.

**Tools to add:**
- `create_shell(thickness: float, face_names: list[str])` → `IFeatureManager::InsertShell`

---

### 3.13 Drawing Views (Real COM Calls) (done)

**Why needed:** All current drawing tools (`create_drawing_view`, `add_dimension`, `create_section_view`, etc.) return simulated data without touching SolidWorks. A real COM-backed drawing view creation path is needed.

**Adapter work required:**
- Implement `create_drawing_view_real` in `io.py` or a new `drawing.py` adapter mixin using `IDrawingDoc::CreateDrawViewFromModelView3`
- Implement `create_section_view_real` using `IDrawingDoc::CreateSectionView5`
- Implement `create_projection_view` using `IDrawingDoc::CreateProjectionView`

---

### 3.14 Sheet Metal Tools

**Done (2026-11-14).** 19 sheet metal tools cover 17 of the 18 sheet metal benchmark
topics, each backed by a live test; see the
[sheet metal catalog](../user-guide/tool-catalog/sheet-metal.md#sheet-metal-benchmark-topic-coverage).
The one gap is a flange along a curved edge: no edge, miter or swept flange
along one builds through the API (COM pitfall #46), so `add_edge_flange`
refuses curved edges with the reason. `export_flat_pattern` writes the DXF.

---

### 3.15 Equation Manager (done)

**Why needed:** Parametric designs driven by equations and global variables are a cornerstone of engineering-grade SW usage. Currently `get_dimension`/`set_dimension` only handles hard-coded dimension values, not formula-driven ones.

**Tools to add:**
- `list_equations()` → `IEquationMgr::GetEquationCount` + `GetEquation`
- `set_equation(name: str, formula: str)` → `IEquationMgr::SetEquation`
- `get_equation(name: str)` → `IEquationMgr::GetEquation`
- `delete_equation(name: str)` → `IEquationMgr::DeleteEquation`

---

## 4. Missing Medium/Low Priority Tools

### 4.1 Medium Priority

| Feature | SW API Method | Notes |
|---|---|---|
| Reference plane creation | `IFeatureManager::InsertRefSurface` | Required for off-axis sketches |
| Reference axis | `IFeatureManager::InsertRefAxis` | Needed for circular patterns |
| ~~Cut-revolve, cut-sweep, cut-loft~~ | `FeatureRevolve2`, `InsertCutSwept5`, `InsertCutBlend` | Done: `create_cut_revolve`, `create_cut_sweep`, `create_cut_loft` |
| `InsertThicken` | `IFeatureManager::InsertThicken` | Thicken surface to solid |
| ~~List faces / face area~~ | `IBody2::GetFaces` / `IFace2::GetArea` | Done: `list_faces` |
| ~~3MF export~~ | `SaveAs3` with .3mf | Done: `export_3mf` |
| Import STEP/IGES | `ISldWorks::OpenDoc6` with neutral format | Receive supplier files |
| Select active document | `ISldWorks::ActivateDoc3` | Multi-document workflows |
| List open documents | `ISldWorks::GetDocuments` | Multi-document context |
| Ordinate dimensions (drawing) | `IModelDocExtension::AddOrdinateDimension` | Drawing chain dims |
| Hole callout (drawing) | `IModelDocExtension::AddHoleCallout` | Auto hole annotation |
| BOM table | `IDrawingDoc::AddBomTable4` | Assembly documentation |
| ~~Update file references~~ | `ISldWorks::ReplaceReferencedDocument` | Done: `replace_reference`, `replace_references` |
| 3D sketch | `ISketchManager::Insert3DSketch` | Space curves |
| ~~Sketch text~~ | `IModelDoc2::InsertSketchText` | Done: `add_sketch_text` |
| Sketch split | `ISketchManager::SketchSplit` | Split entity at a point |
| ~~Sketch fillet~~ | `ISketchManager::CreateFillet` | Done: `sketch_fillet` |
| ~~Display states~~ | `IConfiguration::CreateDisplayState` | Done: `add_display_state` and the other display-state tools |

### 4.2 Low Priority

| Feature | SW API Method | Notes |
|---|---|---|
| Rib feature | `IFeatureManager::InsertRib` | Plastic-part ribs |
| ~~Dome feature~~ | `IModelDoc2::InsertDome` | No API route on 2025 (pitfall #82) |
| Split body | `IFeatureManager::InsertSplit` | Multi-body splitting |
| ~~Wrap feature~~ | `IFeatureManager::InsertWrapFeature2` | Done: `add_wrap` |
| Deform feature | `IFeatureManager::InsertDeform` | Flex/deform body |
| Freeform surface | `IFeatureManager::InsertFreeform` | Push-pull surface |
| Weldments | `IFeatureManager::InsertStructuralMember` | Structural member |
| Component patterns (assembly) | `InsertLinearComponentPattern` | Repeat component |
| ~~Mirror component (assembly)~~ | `IAssemblyDoc::MirrorComponents3` | Done: `mirror_components` |
| ~~Explode view~~ | `IAssemblyDoc::CreateExplodedView` | Done: `add_explode_step`, `add_exploded_view` (several per configuration) |
| ~~Auto-explode~~ | `IAssemblyDoc::AutoExplode` | Done: `auto_explode` |
| Render (PhotoView) | `ISldWorks::GetAddInObject("SldWorks.Application.PhotoView360")` | High-fidelity render |
| ~~Set body color~~ | `IBody2::MaterialPropertyValues2` | Done: `set_appearance` |
| eDrawings export | `ISldWorks::RunCommand` | eDrawings publish |
| OBJ/VRML/AMF export | `IModelDoc2::SaveAs4` | Mesh formats |
| Dynamic mirror sketch | `ISketchManager::InsertSketchMirror` | Live symmetry |
| Sketch picture | `ISketchManager::InsertSketchPicture` | Image reference |
| Print drawing | `IModelDoc2::Print3` | Paper/plotter output |
| ~~FEA stub~~ | SW Simulation COM API | Done for linear static, frequency, buckling and steady-state and transient thermal, and constant-amplitude fatigue studies: the `simulation` tools (`create_study` ... `get_study_results`, `add_thermal_load`, `set_thermal_transient`, `add_fatigue_event`); nonlinear and dynamic remain |
| Motion study | SW Motion COM API | Requires Motion license |
| ~~Flow simulation~~ | Flow Simulation API (`NIKCommonApi2`) | Done for internal flow on parts: the flow tools; external flow, heat transfer and plots remain |
| Material library management | Filesystem scan + DB | List available materials |
| ~~Derived configurations~~ | `IConfigurationManager::AddConfiguration2` with parent | Done: `add_configuration` with `derived` |
| Export revision table | `IRevisionTable` | Drawing revision history |
| ~~Layer management (drawing)~~ | `ILayerMgr` | Done: `add_drawing_layer`, `list_drawing_layers` |

---

## 5. Summary Table

| SW API Category | Approx. API Operations | Implemented (real COM) | Implemented (simulated) | Missing | % Real Coverage |
|---|---|---|---|---|---|
| Application (`ISldWorks`) | 30 | 6 | 1 | 23 | 20% |
| Document core (`IModelDoc2`) | 40 | 18 | 2 | 20 | 45% |
| Part (`IPartDoc`) | 25 | 2 | 1 | 22 | 8% |
| Assembly (`IAssemblyDoc`) | 30 | 1 | 1 | 28 | 3% |
| Drawing (`IDrawingDoc`) | 50 | 22 | 4 | 24 | 44% |
| Sketch (`ISketchManager`) | 35 | 17 | 0 | 18 | 49% |
| Feature Manager (`IFeatureManager`) | 45 | 7 | 0 | 38 | 16% |
| Configuration (`IConfiguration`) | 20 | 8 | 1 | 11 | 40% |
| Selection (`ISelectionMgr`) | 15 | 5 | 0 | 10 | 33% |
| Equations (`IEquationMgr`) | 10 | 6 | 0 | 4 | 60% |
| Mass Properties (`IMassProperty`) | 10 | 8 | 0 | 2 | 80% |
| Geometry / Topology (`IFace2`, `IEdge`) | 20 | 4 | 0 | 16 | 20% |
| Materials (`IMaterial`) | 10 | 3 | 0 | 7 | 30% |
| Reference Geometry | 10 | 2 | 0 | 8 | 20% |
| Appearances / Display | 15 | 3 | 0 | 12 | 20% |
| Export formats | 20 | 6 | 1 | 13 | 30% |
| Import formats | 10 | 0 | 0 | 10 | 0% |
| Pack and Go / References | 10 | 5 | 0 | 5 | 50% |
| Macros / VBA | 8 | 0 | 3 | 5 | 0% |
| Simulation / FEA / Flow | 20 | 9 | 0 | 11 | 45% |
| **TOTAL** | **~433** | **~129** | **~14** | **~290** | **~30%** |

> **Note on "simulated":** Tools marked simulated accept parameters and return plausible-looking responses but do not make any COM calls to SolidWorks. They will not modify a real document. These are stubs awaiting a real implementation.

> **Note on counting:** "API operations" are counted at the granularity of meaningful user-facing operations (not every individual overload of every COM method). The ~433 figure is an estimate derived from the major interface areas; the actual SW API has thousands of individual method signatures.

---

### Recommended Implementation Sequence

Based on impact and dependency order:

1. **Real custom properties** (`get_custom_properties`, `set_custom_property`) — 1 day
2. ~~**Configuration switching**~~ — done (`add_configuration`, `activate_configuration`, `delete_configuration`)
3. **`set_material` / `get_material`** — 1 day
4. **Feature patterns** (linear, circular, mirror) — 2 days
5. **Hole Wizard** — 1 day
6. ~~**`sketch_trim` / `sketch_convert_entities`**~~ — done (`sketch_trim`, `sketch_extend`, `sketch_convert_entities`)
7. **Reference plane / axis creation** — 1 day
8. **Shell feature** — 0.5 days
9. **Bounding box** — 0.5 days
10. **Assembly: insert component + add mate** — 3 days
11. ~~**Equation Manager**~~ — done (`list_equations`, `add_equation`, `edit_equation`, `delete_equation`)
12. ~~**Real drawing view creation**~~ — done (section, detail and projected views, dimensions, hole callouts, sheet setup, title block, completeness check)
13. ~~**Sheet metal (base flange, edge flange, flatten, DXF export)**~~ — done (19 tools)
14. **Run macro** — 0.5 days
