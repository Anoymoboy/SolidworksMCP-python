# Tools Overview

The SolidWorks MCP Server provides 381 specialized tools for CAD automation. This page is a navigation map, not a tutorial.

## Read this first

- Start with the tool catalog page for the task you are solving.
- Use analysis tools after you already have a model or assembly.
- Use automation tools when you want a repeatable sequence, macro, or batch run.
- Treat mock-mode results as simulated outputs from the mock adapter, which is the
    test/dev stand-in for SolidWorks COM. It keeps the suite runnable without SolidWorks,
    but it does not prove the CAD result is physically correct.

## Tool Categories

<div class="grid cards" markdown>

- :material-cube-outline:{ .lg .middle } **Modeling Tools**

    ---

    Core 3D modeling operations including part creation, features, assemblies, mates and exploded views.

    [**54 tools available** :octicons-arrow-right-24:](tool-catalog/modeling.md)

- :material-pencil:{ .lg .middle } **Sketching Tools**

    ---

    Complete 2D sketching toolkit with geometry creation, constraints, and dimensions.

    [**29 tools available** :octicons-arrow-right-24:](tool-catalog/sketching.md)

- :material-technical-draw:{ .lg .middle } **Drawing Tools**

    ---

    Technical drawing creation, view management, dimensions, and annotations.

    [**41 tools available** :octicons-arrow-right-24:](tool-catalog/drawing.md)

- :material-chart-line:{ .lg .middle } **Analysis Tools**

    ---

    Verify a build against expected values, mass properties (and overrides), interference checking.

    [**8 tools available** :octicons-arrow-right-24:](tool-catalog/analysis.md)

- :material-export:{ .lg .middle } **Export Tools**

    ---

    Multi-format export including STEP, IGES, Parasolid, STL, 3MF, PDF, DWG, and image formats.

    [**19 tools available** :octicons-arrow-right-24:](tool-catalog/export.md)

- :material-code-braces:{ .lg .middle } **VBA Generation**

    ---

    VBA macro text for you to run in SolidWorks' macro editor (beta: not compiled there yet).

    [**10 tools available** :octicons-arrow-right-24:](tool-catalog/vba-generation.md)

- :material-file-document:{ .lg .middle } **Template Management**

    ---

    Template comparison, and the planned template library (not available yet).

    [**2 tools available** :octicons-arrow-right-24:](tool-catalog/template-management.md)

- :material-record:{ .lg .middle } **Macro Recording**

    ---

    Running a recorded SolidWorks macro.

    [**1 tool available** :octicons-arrow-right-24:](tool-catalog/macro-recording.md)

- :material-magnify:{ .lg .middle } **Drawing Analysis**

    ---

    Quality analysis, dimension checking, compliance verification, and reporting.

    [**8 tools available** :octicons-arrow-right-24:](tool-catalog/drawing-analysis.md)

- :material-cog:{ .lg .middle } **Automation Tools**

    ---

    A VBA skeleton to fill in, and the planned batch tools (not available yet).

    [**3 tools available** :octicons-arrow-right-24:](tool-catalog/automation.md)

- :material-folder-cog:{ .lg .middle } **File Management**

    ---

    Check session health, find unsaved work and clear selections. Manage files, custom properties and references.

    [**32 tools available** :octicons-arrow-right-24:](tool-catalog/file-management.md)

- :material-ruler:{ .lg .middle } **Drawing Automation**

    ---

    Model dimensions laid out so nothing overlaps, BOM tables, sheet scale and a complete A3 drawing in one call.

    [**7 tools available** :octicons-arrow-right-24:](tool-catalog/drawing-automation.md)

- :material-ruler-square:{ .lg .middle } **Engineering Data**

    ---

    Every model dimension by name, measurements, rays cast at a part, materials (custom ones too), library appearances, custom properties and sheet-metal flat patterns.

    [**21 tools available** :octicons-arrow-right-24:](tool-catalog/engineering-data.md)

- :material-file-search:{ .lg .middle } **Docs Discovery**

    ---

    Indexes installed SolidWorks COM/VBA API references for the active version.

    [**5 tools available** :octicons-arrow-right-24:](tool-catalog/docs-discovery.md)

- :material-cube-outline:{ .lg .middle } **Part Features**

    ---

    Shells, drafts, ribs, wraps, linear patterns, Hole Wizard holes, cosmetic threads, combining and splitting bodies, and revolved, swept and lofted cuts, each judged by the change it made.

    [**13 tools available** :octicons-arrow-right-24:](tool-catalog/part-features.md)

- :material-layers-triple-outline:{ .lg .middle } **Configurations**

    ---

    Variants of a part (configurations added, derived, activated and deleted), display states, dimension values per configuration, design tables, and global variables and equations, each read back.

    [**17 tools available** :octicons-arrow-right-24:](tool-catalog/configurations.md)

- :material-chart-bell-curve:{ .lg .middle } **Simulation**

    ---

    SOLIDWORKS Simulation linear static, frequency, buckling, steady-state and transient thermal, and fatigue studies on parts and assemblies: material, fixtures, loads, heat and convection, gravity, frames as beams, contacts, bolts and pins, mesh, solve and results in N, MPa, mm, Hz and degC; and Flow Simulation flow through and around a part, and heat transfer (inlets, outlets, pressure openings, free stream, heat sources, forces, goals).

    [**43 tools available** :octicons-arrow-right-24:](tool-catalog/simulation.md)

- :material-vector-curve:{ .lg .middle } **Surfacing**

    ---

    Curves, extruded, revolved, swept, lofted, boundary, filled and offset surfaces, boundary bosses and cuts; knit, trim, extend, thicken and cut with a surface; surface bodies with their open edges.

    [**31 tools available** :octicons-arrow-right-24:](tool-catalog/surfacing.md)

- :material-file-outline:{ .lg .middle } **Sheet Metal**

    ---

    Base, edge and miter flanges, hems, jogs, sketched bends, closed corners, gauge tables, fold and unfold, forming tools and a flat pattern check.

    [**19 tools available** :octicons-arrow-right-24:](tool-catalog/sheet-metal.md)

- :material-grid:{ .lg .middle } **Weldments**

    ---

    3D sketch lines and arcs, structural members from the profile library, trims, miters, end caps, gussets and cut lists.

    [**17 tools available** :octicons-arrow-right-24:](tool-catalog/weldments.md)

- :material-server:{ .lg .middle } **Server**

    ---

    `reset_circuit_breaker`: let paused operations run again after repeated failures.

    [**1 tool available** :octicons-arrow-right-24:](tool-catalog/index.md)

</div>

## Tool Statistics

| Category | Tool Count | Complexity Level | Primary Use Case |
|----------|------------|------------------|------------------|
| **Modeling** | 54 | High | Part/assembly creation and modification, mates listed, edited and deleted, exploded views (several per configuration), component patterns, mirrors and cable routing |
| **Sketching** | 29 | Medium | 2D geometry and constraint management |
| **Drawing** | 41 | Medium | Technical documentation creation |
| **Drawing Analysis** | 8 | Medium | Quality assurance and compliance |
| **Drawing Automation** | 7 | Medium | Model dimensions without overlaps, BOMs, sheet scale, A3 drawing packages, GD&T frames and datum tags |
| **Engineering Data** | 21 | Medium | Dimensions, measuring, materials, appearances and properties |
| **Analysis** | 8 | High | Engineering validation and analysis |
| **Export** | 19 | Low | File format conversion and sharing (Parasolid, 3MF, ACIS, AMF, IFC and VDA-FS read back) |
| **Automation** | 3 | High | A VBA skeleton; batch processing is planned |
| **File Management** | 32 | Low | File operations, STEP/IGES/Parasolid and DXF/DWG import, session, and organization |
| **VBA Generation** | 10 | Very High | Macro text for the user to run |
| **Template Management** | 2 | Medium | Template comparison and listing |
| **Macro Recording** | 1 | High | Running a recorded macro |
| **Docs Discovery** | 5 | Medium | API and COM discovery workflows |
| **Part Features** | 13 | Medium | Shells, drafts, ribs, wraps, scaling, linear patterns, holes, threads, combine and split, revolved, swept and lofted cuts, judged by their measured change |
| **Configurations** | 17 | Medium | Variants of a part, dimension values per configuration, design tables, and equations, read back |
| **Simulation** | 43 | High | Static, frequency, buckling, steady and transient thermal, fatigue and motion studies on parts and assemblies, internal flow, frames, contacts, bolts and pins, and changing a setup |
| **Surfacing** | 31 | High | Surfaces and curves, knitted, trimmed, thickened, or used to cut |
| **Sheet Metal** | 19 | High | Flanges, hems, bends, gauge tables, forming tools and flat patterns |
| **Weldments** | 17 | High | Structural frames, trims, gussets and cut lists |
| **Server** | 1 | Low | Reset the circuit breaker |

**Total: 381 Tools**

Every tool's parameters, with a sample call, are in the [Tool Catalog](tool-catalog/index.md). Each tool's support level (stable, beta, experimental or planned), and why it isn't stable yet, is on the [progress page](../progress.md).
