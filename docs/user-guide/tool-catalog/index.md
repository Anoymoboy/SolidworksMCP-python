# Tool Catalog — All 381 Tools

This reference documents all **381 MCP tools** registered by the SolidWorks MCP server.
Each section covers one functional category with parameter tables and copy-paste sample calls.

## Quick Navigation

| Category | Count | Description |
|----------|-------|-------------|
| [Modeling Tools](modeling.md) | 54 | Create and manipulate SolidWorks parts, assemblies, and drawings — sketches, extrusions, revolves, dimensions, feature renaming, chamfers/fillets, bounding boxes, mates (list, edit, delete), exploded views (several per configuration), component patterns and mirrors, and the document unit system. |
| [Part Feature Tools](part-features.md) | 13 | Shells, drafts, ribs, wraps, scaling, linear patterns, Hole Wizard holes, cosmetic threads, combining and splitting bodies, and revolved, swept and lofted cuts, each judged by the volume change it made (a feature that changes nothing is removed and reported). |
| [Configuration Tools](configurations.md) | 17 | Variants of a part: add (or derive), activate and delete configurations, display states, dimension values kept to one configuration or applied to all, design tables that drive a family of configurations, and global variables and equations, each read back.
| [Sketching Tools](sketching.md) | 29 | Build 2-D sketch geometry (lines, circles, arcs, splines, polygons, text), constrain and dimension it, trim, extend, fillet, chamfer or split it, convert model edges into it, and intersect it with faces. |
| [Drawing Tools](drawing.md) | 43 | Create and edit 2-D technical drawings: sheets (add, rename, reorder), general tables, revision tables, surface finish symbols, view layout and scale, section, detail, projected and auxiliary views from model points, break and cropped views, centerlines, weld symbols, datum targets, layers, balloons, notes and annotations. |
| [Drawing Analysis Tools](drawing-analysis.md) | 8 | Quality-gate your drawings by analyzing dimensions, annotations, view coverage, standards compliance, and completeness. |
| [Drawing Automation Tools](drawing-automation.md) | 5 | Model dimensions laid out without overlaps, BOM tables, sheet scale and complete A3 drawings. |
| [Engineering Data Tools](engineering-data.md) | 21 | Read and edit the data drawings and BOMs are built from: model dimensions by name, measurements and rays cast at a part, materials (set, removed and custom ones created), colours and library appearances (textures and finishes), notes on the 3D model, custom properties and sheet-metal flat patterns. |
| [Sheet Metal Tools](sheet-metal.md) | 19 | Base flange from a sketch or by converting a solid, bend calculation and gauge tables (also on an existing part), edge and miter flanges (offsets, profile edits, their own bend radius), hems, closed corners, sketched bends, jogs, Unfold/Fold features, forming tools and their patterns, the gauge read back, flatten/fold and a flat pattern overlap check. |
| [Weldment Tools](weldments.md) | 17 | 3D sketch lines and arcs, sketch lengths, the weldment profile library (and custom profiles saved into it), structural members (build, read, edit) with miter or butt corners, gaps and profile alignment, Trim/Extend, flat plane trims, many-member miters, end caps, gussets, one body's mass, cut list folders and the drawing cut list table. |
| [Surfacing Tools](surfacing.md) | 31 | Splines in 3D sketches, curves through XYZ points, projected and composite curves, helixes; extruded, revolved, planar, swept, lofted, boundary, filled and offset surfaces, each reported with its area; knit (into solids), trim, untrim, extend and thicken; move, delete and fillet faces; cut with a surface; surface bodies listed with their open edges. |
| [Analysis Tools](analysis.md) | 8 | Check a finished part or assembly against expected values, extract mass (per component too), volume, center of mass, inertia, interference and material metadata, and override the mass and centre of mass. |
| [Export Tools](export.md) | 19 | Convert SolidWorks models to industry-standard interchange and manufacturing formats such as STEP, IGES, Parasolid, ACIS, STL, 3MF, AMF, IFC, VDA-FS, DWG, PDF, and images (with an on-screen section cut and a view set and read back), and print to an installed printer. |
| [File Management Tools](file-management.md) | 33 | Open, save, and manage SolidWorks documents; import STEP, IGES and Parasolid files and DXF/DWG sketches; list and repair file references; load parts and assemblies, switch the active document, enumerate what's open, inspect model metadata, classify model families, and read the live UI selection. |
| [Automation Tools](automation.md) | 3 | Generate VBA code, batch file processing and document templates. |
| [VBA Generation Tools](vba-generation.md) | 10 | Generate and execute VBA macro code for operations that exceed direct COM call complexity or require procedural automation. |
| [Template Management Tools](template-management.md) | 2 | Create, extract, apply, compare, and manage SolidWorks document templates in a reusable library workflow. |
| [Macro Recording Tools](macro-recording.md) | 1 | Record, replay, analyze, and optimize SolidWorks VBA macros, including macro libraries and batch execution workflows. |
| [Docs Discovery Tools](docs-discovery.md) | 5 | Look up SolidWorks API interfaces and member signatures, read from the installed SolidWorks type library. |
| [Simulation Tools](simulation.md) | 43 | SOLIDWORKS Simulation linear static, frequency, buckling, steady-state and transient thermal, and fatigue studies, Motion Analysis of assemblies (gravity, motors, springs, dampers, forces, torques, positions over time), and Flow Simulation internal and external flow and heat transfer, on parts and assemblies: material, fixtures (fixed, immovable, roller, hinge, symmetry), loads (force, pressure, torque) and remote loads, listing and removing study items, mesh controls, results at points and per component, gravity, H-adaptive, mesh, solve, results, frames as beams and trusses, contacts, bolts and pins, and a solid copy of sheet metal. |

## Standard Response Envelope

A successful call returns at least:

```json
{
  "status": "success",
  "message": "Human-readable description",
  "data": { ... },
  "execution_time": 0.123
}
```

Every tool runs inside one error boundary, so a failed call always has the
same shape, whatever went wrong:

```json
{
  "status": "error",
  "message": "What failed and why",
  "error_type": "no_active_document",
  "hint": "Open or create a document first (open_model / create_part), or activate one with activate_document, then retry.",
  "execution_time": 0.012
}
```

`data` appears on an error only when the adapter returned diagnostics worth
keeping (for example `rebuild_model` lists the failing features). `error_type`
says what kind of failure it was; `hint` is the next step to take:

| `error_type` | Meaning |
|---|---|
| `invalid_input` | The arguments failed validation; nothing was sent to SolidWorks |
| `not_supported` | The active adapter cannot do this (e.g. the mock adapter, or a missing capability) |
| `no_active_document` | The tool needs an open document and there is none |
| `document_conflict` | Another document was activated, opened or closed in the SolidWorks window. The tool did nothing; `message` names both documents. Call `activate_document` with the one you mean, then repeat the call |
| `session_busy` | Another client (a second AI assistant, say) is using the same SolidWorks and was not done within 30 s. The tool did nothing. Wait, then repeat the call |
| `document_still_open` | SolidWorks did not close the document, often because an add-in asks whether to save it. Answer that in the SolidWorks window, then repeat the call |
| `no_active_sketch` | The tool needs an open sketch and there is none |
| `wrong_document_type` | The active document is the wrong kind (e.g. a part where a drawing is needed) |
| `not_found` | A named feature, document, view, file, face or edge does not exist |
| `solidworks_unavailable` | SolidWorks was closed or crashed (RPC disconnect) |
| `circuit_open` | Calls are paused after repeated failures; retry after the breaker timeout |
| `results_outdated` | The model's geometry changed after the study or flow project was solved, so its results were not returned. Solve it again, then read them |
| `not_measured` | SolidWorks did not give a count, or did not take an option of the check. Nothing is known: it is neither 0 nor clear |
| `dialog_waited` | SolidWorks showed a dialog and the step waited until a person answered it; the server does not answer questions. Check the model, since the answer may have cancelled the step |
| `com_wrong_thread` | A SolidWorks call ran off the thread that connected (a server bug; restart the server) |
| `com_member_not_found` | SolidWorks could not resolve an API member: usually a method the server forgot to flag (a server bug; report the tool), or a stale `gen_py` cache after a SolidWorks upgrade |
| `com_type_mismatch` | SolidWorks rejected an argument's COM type (a server bug; report it) |
| `feature_not_built` | SolidWorks accepted the call but the geometry gave it nothing to build (e.g. a cut whose profile misses the body in both directions); change the inputs, don't retry as is |
| `operation_failed` | SolidWorks refused or failed the operation; read `message` |
| `internal` | An unexpected server error (a bug; report the tool and arguments) |

## Request → Response Flow

```mermaid
sequenceDiagram
    participant LLM
    participant MCP as MCP Server
    participant COM as SolidWorks COM
    participant SW as SolidWorks

    LLM->>MCP: tool call + JSON payload
    MCP->>MCP: Pydantic input validation
    MCP->>COM: COM API call (pywin32)
    COM->>SW: Windows COM dispatch
    SW-->>COM: return value / results
    COM-->>MCP: Python object
    MCP-->>LLM: success response payload
```

## Calling Tools from an LLM

Pass parameters as a JSON object.  Only **required** fields (marked ✅) must be included.
All others default to sensible values.

```text
Goal: calculate mass of the open model

Tool: calculate_mass_properties
Payload: {}
```

```text
Goal: export active part to STEP

Tool: export_step
Payload:
{  "file_path": "C:\\Temp\\part.step" }
```
