<div align="center">

# SolidWorks MCP Server

**Let Claude, ChatGPT and other AI agents drive SolidWorks: parts, assemblies, drawings and simulation, from a plain-English description.**

[![CI](https://github.com/Anoymoboy/SolidworksMCP-python/actions/workflows/ci.yml/badge.svg)](https://github.com/Anoymoboy/SolidworksMCP-python/actions/workflows/ci.yml)
[![Tools](https://img.shields.io/badge/MCP%20tools-381-brightgreen)](docs/progress.md)
[![Proven live](https://img.shields.io/badge/proven%20on%20real%20SolidWorks-332-success)](docs/progress.md)
[![Python 3.13+](https://img.shields.io/badge/python-3.13+-blue.svg)](https://www.python.org/downloads/)
[![SolidWorks 2025 and 2026](https://img.shields.io/badge/tested%20on-SolidWorks%202025%20%7C%202026-red)](https://www.solidworks.com/)
[![Windows](https://img.shields.io/badge/Windows-10%2F11-blue?logo=windows)](https://www.microsoft.com/windows)
[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](LICENSE)

![A bench vise designed in SolidWorks by an agent through this server's tools: the assembled vise, its exploded view, a cut-away showing the cut thread, and the assembly drawing](docs/assets/demos/bench-vise/bench-vise-hero.jpg)

<sub>A working bench vise, built in SolidWorks from one paragraph: eight parts, sixteen mates, a stress check, a motion check and two drawings, in 259 tool calls. <a href="#see-it-work">Watch it being built.</a></sub>

[Quick start](#quick-start) · [What it can do](#what-it-can-do) · [See it work](#see-it-work) · [Why this one](#why-this-one) · [Docs](#docs)

</div>

---

## What is this?

An [MCP](https://modelcontextprotocol.io/) server: a plug-in that gives an AI assistant (Claude Desktop, Claude Code, ChatGPT desktop, Codex, VS Code Copilot, Cursor, LM Studio and others) a set of **tools** for SolidWorks. You describe what you want; the agent sketches, extrudes, mates, dimensions, simulates and exports in your running copy of SolidWorks, then checks the result.

> *"Make a 100 x 50 x 10 mm AISI 1020 mounting plate with four M5 clearance holes, 10 mm in from each edge, and draw it fully dimensioned. Stack two of them 10 mm apart, check the result, and draw the assembly with a BOM."*

![The plate, its dimensioned drawing with GD&T, two plates mated 10 mm apart and the assembly drawing with a BOM, built in SolidWorks through the MCP tools](docs/assets/demos/readme/test_plate_stack_from_prompt_to_drawing-motion.gif)

<sub>The 58 tool calls an agent made from that prompt, replayed against SolidWorks 2026 (sped up). The volume, mass, the 10 mm gap and the BOM quantity are each checked against a hand calculation.</sub>

It is also a **Python library**: the same operations as plain `async` calls, for scripting SolidWorks without an AI in the loop.

```python
from solidworks_mcp.adapters.base import ExtrusionParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

adapter = PyWin32Adapter({})
await adapter.connect()
await adapter.create_part()
await adapter.create_sketch("Top")
await adapter.add_rectangle(-20, -10, 20, 10)  # mm
await adapter.exit_sketch()
await adapter.create_extrusion(ExtrusionParameters(depth=10))
```

## Why this one

- **The broadest tool set we know of.** 381 tools across modeling, surfacing, sheet metal, weldments, assemblies, drawings, simulation, flow, motion and file exchange. The other open-source SolidWorks MCP servers we surveyed expose between about 20 and 200.
- **Proven on real SolidWorks, not just mocked.** 332 tools are marked *stable*, and every stable tool has a live test that drives SolidWorks and reads the result back: a volume, a count, a measured distance.
- **Honest about what works.** Each tool carries a support level (stable, beta, experimental, planned) and the reason it isn't stable yet. A tool that can't do something says so; it never returns made-up success. The [progress page](docs/progress.md) lists all of them.
- **The agent checks its own work.** `verify_model` compares a part or assembly with the size, volume, mass, feature and mate counts you expect and names what is wrong. Features report the volume they added or removed.
- **Errors an agent can act on.** Every failure comes back with an `error_type` and a `hint` saying what to try next, so the agent recovers instead of guessing.
- **Built to stay up.** It keeps every COM call on one thread, paces SolidWorks so it doesn't crash under back-to-back calls, trips a circuit breaker on repeated failures, and reconnects by itself when SolidWorks is restarted.
- **An agent skill included.** A guide that teaches the agent the build order, units, selection and recovery, served to any MCP client and installable into Claude Code.
- **Try it without SolidWorks.** Mock mode answers every tool without SolidWorks, for trying the workflow on any machine.

## What it can do

| Area | Tools | Highlights |
| --- | ---: | --- |
| **Parts and features** | 67 | Extrude, revolve, sweep, loft and their cuts; fillets, chamfers, shells, drafts, ribs; Hole Wizard holes and cosmetic threads; linear and circular patterns, mirror; split, combine, scale and move bodies; reference planes, axes and points |
| **Sketching** | 29 | Lines, arcs, circles, splines, polygons, text; dimensions and relations; trim, extend, offset, convert, fillet, chamfer, mirror and pattern; fully-defined check |
| **Assemblies** | in Parts | Insert components, mates (add, list, edit, delete), component patterns and mirrors, exploded views, interference checks, configurations and display states |
| **Drawings** | 56 | Standard, projected, section, detail, auxiliary and break views; model dimensions laid out without overlaps; GD&T, datums, surface finish and weld symbols; hole callouts, balloons, BOMs, revision tables; multi-sheet; title block; a whole drawing package from one call |
| **Simulation** | 43 | Static, frequency, buckling, thermal, fatigue and beam studies; fixtures, loads, contacts, connectors and mesh control; Flow Simulation projects and results; motion studies with motors, springs and forces |
| **Surfacing** | 31 | Boundary bosses and cuts, extruded, revolved, swept, lofted, boundary, filled and planar surfaces; knit, trim, untrim, extend, offset, thicken; cut with surface; delete and move faces |
| **Sheet metal** | 19 | Base, edge and miter flanges, hems, jogs, sketched bends, closed corners, forming tools; gauge tables; fold and unfold; flat pattern to DXF |
| **Weldments** | 17 | Structural members from the profile library, trims, end caps, gussets, cut lists |
| **Engineering data** | 21 | Materials (including custom ones), appearances, measuring, custom and cut-list properties, model notes, ray casting |
| **Analysis and checks** | 8 | `verify_model`, draft and wall-thickness analysis, mass properties (per body, per component, overrides), interference |
| **Configurations and design tables** | 17 | Configurations, equations, design tables read and edited through Excel |
| **Files and exchange** | 51 | Open, save, Pack and Go, references and replacement; STEP, IGES, Parasolid, STL, 3MF, AMF, ACIS, VDA, IFC, DWG, PDF and image export; model and DXF import; section views and printing |
| **Macros, VBA and server** | 17 | Run macros; generate VBA for common jobs; reset the circuit breaker |
| **SolidWorks API lookup** | 5 | Search the installed SolidWorks API help, so the agent can look up an interface before using it |

Every tool, with its level and a one-line summary, is in the [tool catalog](docs/user-guide/tool-catalog/index.md).

## See it work

### A working machine from one paragraph

A bench vise, designed, checked and documented without a hand on the mouse. The agent models eight parts (a cast body with Hole Wizard holes, a sliding jaw, serrated jaw plates, a lead screw whose thread is cut along a helix, a handle, a knob, a pin and a countersunk screw), loads the body with the clamping force in a static study, assembles twelve components with sixteen mates, drives the jaw over its whole travel looking for collisions, saves open and closed poses, then makes an exploded view, a cut-away, a STEP file and two drawings. 259 tool calls, 64 different tools.

> *"Design a bench vise with 100 mm jaws that opens 100 mm. A cast-iron body with the fixed jaw, a guide way and four M10 mounting holes. A sliding jaw driven by a 16 mm screw with a real 4 mm pitch thread and a T-handle, and a pin that pulls the jaw back. Serrated steel jaw plates on countersunk M5 screws. Check that the body takes a 10 kN clamping force with a safety factor of at least 4 and that the fixed jaw moves less than 0.05 mm. Prove the jaw slides over its whole travel without a collision and keep open and closed poses. Then give me an exploded view, a cut-away, an assembly drawing with a BOM, a body drawing with a section, and a STEP file."*

![Eight parts modelled in SolidWorks through the MCP tools: the body sketched, cut, drilled and loaded in a static study, a lead screw with its thread cut along a helix, then the vise assembled, its jaw moved over its travel, exploded, cut open and drawn](docs/assets/demos/bench-vise/test_bench_vise_from_brief_to_drawings-motion.gif)

| What the agent checked | SolidWorks says | Target |
| --- | --- | --- |
| Metal removed by the thread cut (40 turns) | 7 171 mm³ | 7 172 mm³ by hand |
| Body under 10 kN: safety factor | 12.7 | 4 or more |
| Body under 10 kN: the fixed jaw moves | 0.0187 mm | 0.05 mm at most |
| Interference between the 12 components | none | none |
| Collisions as the jaw travels, 8 poses | none | none |
| Opening between the jaw plates | 2 to 100 mm | 2 to 100 mm |

<sub>Every number is read back from SolidWorks by a tool, and the agent stops if one misses. One hand on the handle clamps with about 4.8 kN, so the body is tested at twice that.</sub>

<details>
<summary><b>The drawings it handed back</b></summary>

![The assembly drawing: an exploded isometric view with balloons, a parts list and the title block BENCH VISE, BV-100](docs/assets/demos/bench-vise/bv-100-assembly.jpg)

![The body drawing: top, front and side views with dimensions, a section along the screw, a hole callout, notes with the load rating and the title block VISE BODY, BV-101](docs/assets/demos/bench-vise/bv-101-body.jpg)

</details>

How it works, call by call: [the bench vise demo](docs/demos.md#a-working-bench-vise-from-a-paragraph-bench-vise).

### A whole mechanism from a description

![An agent built SolidWorks' U-Joint sample from a written description: the original beside the agent's build](docs/assets/demos/ujoint/ujoint_original_vs_agent.jpg)

<sub>Left: SolidWorks' own U-Joint sample. Right: what Claude built from a plain-English description of it, through this server's tools.</sub>

SolidWorks' U-Joint sample, written up as a plain-English prompt: eight parts, a crank sub-assembly and a main assembly that has to move like a real joint. Claude Code built it from that prompt alone. Six of the eight parts match the sample's volume within 0.2 %, all eight within 1 %, and the mates leave the mechanism free to turn.

![The agent's tool calls replayed in SolidWorks: eight parts sketched and cut, then the crank sub-assembly and the U-joint mated together](docs/assets/demos/ujoint/test_ujoint_from_prompt_to_assembly-motion.gif)

<details>
<summary><b>The prompt</b></summary>

> I want to build a small hand-cranked universal joint in SolidWorks: eight parts, a crank sub-assembly, and the main assembly. It's a mechanism: turning the knob turns the crank, which drives the joint through an angle, so the assemblies must still move the way described in sections 9 and 10. Please reason through each part before you start drawing, check every part once it's built, and tell me if something can't be done with the tools rather than guessing. All sizes are in millimetres (the original was drawn in inches, so the numbers are odd). SolidWorks' Y axis is up. Save every part and both assemblies in this folder, with the names given below.
>
> **1. bracket.SLDPRT: a bent plate, 6.35 mm thick and 38.1 mm wide.**
> Seen from the side (sketch on the Right plane, Y up, Z towards the front), the inside outline of the bend is an open chain:
> - a back wall going straight up 82.55 mm from the origin;
> - from its top, a top arm going forward 57.15 mm;
> - from the origin, a bottom foot going forward 44.45 mm;
> - from the front of the foot, a lip rising at 40° for 42.77 mm (it ends 27.49 mm up and 77.22 mm forward).
> The 6.35 mm thickness is on the outside of that outline: above the top arm, behind the back wall and under the foot. The 38.1 mm width is centred on the Right plane. Drill a 12.7 mm hole straight down through the top arm and on through the foot below it (one cut, both plates), centred across the width and 38.1 mm forward of the back wall's inside face.
>
> **2. Yoke_male.SLDPRT: a fork with a stub shaft.**
> - Start with a 38.1 mm diameter cylinder, 47.625 mm tall, standing on the Top plane.
> - Its bottom becomes a fork with two ears. Each ear is 19.05 mm wide and 8.89 mm thick, and the gap between them is 20.32 mm, centred. Each ear has a rounded end: a full radius of 9.525 mm, centred 9.525 mm above the bottom. Where an ear meets the solid part of the cylinder, round the shoulder with a 9.525 mm radius, so the solid part starts 29.21 mm above the bottom.
> - Drill a 9.525 mm cross hole through both ears at the centre of their rounded ends, square to the ears.
> - On top, add a 12.7 mm diameter stub, 19.05 mm tall, on the cylinder's axis. Chamfer its top edge 1.27 mm at 60°.
> - Cut a flat on the stub, 12.7 mm long down from its top. The flat is 4.7625 mm from the axis, so it is 1.5875 mm deep.
>
> **3. Yoke_female.SLDPRT:** the same 38.1 x 47.625 mm cylinder with the same fork and the same cross hole as the male yoke, but no stub. Instead, a 9.525 mm hole goes all the way through along its axis.
>
> **4. spider.SLDPRT:** a 19.05 mm cube centred on the origin. It has two 9.525 mm holes, both through its centre: one front to back, and one left to right.
>
> **5. pin.SLDPRT:** a 9.398 mm diameter rod, 38.1 mm long.
>
> **6. crank-shaft.SLDPRT: a 12.573 mm diameter shaft, 40 mm long, standing on the Top plane.**
> - Around its bottom 15.875 mm, a collar 18.923 mm in diameter.
> - A 4.763 mm fillet where the collar meets the shaft, and a 4.763 mm fillet on the collar's top outer edge.
> - In the bottom, a D-shaped socket 12.7 mm deep. It is a 12.954 mm circle with a flat 4.889 mm from the axis, to take the male yoke's stub.
> - A 2.381 mm cross hole through the collar wall, square to the socket's flat and 6.35 mm up from the bottom.
> - At the top, a matching flat 6.35 mm long, 4.889 mm from the axis.
> - A 0.794 mm x 45° chamfer on the top end.
>
> **7. crank-arm.SLDPRT: a flat bar, 75 x 19.05 x 6.35 mm.**
> - Near one end, a 12.7 mm D-hole centred 9.525 mm from the end and on the bar's centreline. Its flat is 4.889 mm from the hole's centre, towards that end. It fits the shaft's top flat.
> - Near the other end, a 4.763 mm hole 9.525 mm from that end, also on the centreline.
>
> **8. crank-knob.SLDPRT: a mushroom-shaped knob, revolved 360° about the vertical axis.** Going up from the bottom, its profile has:
> - a 4.572 mm diameter shank, 6.35 mm long;
> - a step out to a 9.525 mm diameter;
> - a concave quarter-round of radius 6.35 mm that flares out to 22.225 mm diameter, 12.7 mm up;
> - a convex half-round of radius 4.7625 mm that reaches 31.75 mm diameter at its widest;
> - a flat top 22.225 mm in diameter, 22.225 mm above the bottom.
>
> **9. crank sub.SLDASM:**
> - The crank shaft is fixed.
> - The crank arm's D-hole goes on the shaft's top flat: the hole is concentric with the shaft, the flats are parallel, and the arm sits on the shoulder where the flat starts. The flats lock the arm to the shaft, so they turn together.
> - The knob's shank goes into the arm's small hole, with the knob's step resting on the arm's top face. The knob stays free to spin in its hole, like a handle.
>
> **10. UJoint.SLDASM:**
> - The bracket is fixed.
> - The male yoke hangs under the bracket's top arm. Its stub goes up through the bracket's hole (concentric), and the top of its cylinder is flat against the underside of the arm. It must stay free to turn in that hole.
> - The spider sits centred between the male yoke's ears, with one of its holes lined up with the ears' cross hole. It pivots on that axis.
> - The female yoke's ears go around the spider's other hole, centred on the spider. Its top face is parallel to the bracket's sloped lip, so its axis points down and forward. It pivots on the spider and turns about its own axis.
> - Put one pin through the male yoke's ears and the spider, and one pin through the female yoke's ears and the spider. Each pin's ends are flush with its yoke's round outside, and each pin turns with its yoke.
> - Insert the crank sub-assembly. Its shaft's D-socket goes over the male yoke's stub: concentric, with the flats parallel, and the bottom of the shaft 1 mm above the top of the bracket. The flats lock the crank to the male yoke.
> - The result should be a mechanism with one free motion: turning the knob around the crank shaft's axis turns the male yoke, the spider rocks on its pins, and the female yoke turns about its tilted axis. Choose mates that leave exactly those rotations free and lock everything else.
>
> When it's all built, check each part's size and the assembly's component and mate counts, say which rotations your mates leave free, and tell me what you couldn't do.

</details>

### Design it, test it, fix it, ship it

An agent can do more than draw what it is told. Here it designs a wall bracket against a load: it models a first design, runs a stress study and sees it fail, adds a gusset, then steps the plate down through the stock gauges, solving each one, until a gauge fails. It keeps the lightest design that passed, checks it for buckling, and hands back the part, a STEP file and a dimensioned drawing. 65 tool calls, no hand edits.

> *"I need a wall bracket for a shelf 200 mm deep, in 6061-T6 aluminium. Each bracket carries 250 N on its arm. Start with a plain L from 5 mm plate, 40 mm wide and 130 mm down the wall, with two M6 clearance holes for the wall and two 5 mm holes for the shelf, and test it. It must keep a safety factor of at least 2 against yield, and the tip of the arm may sag 1 mm at most. If it fails, fix the design. Then make it as light as stock plate allows (4, 3, 2 or 1.5 mm) while it still passes, and check the one you keep for buckling. Give me the part, a STEP file and a dimensioned drawing."*

![A wall bracket modelled in SolidWorks through the MCP tools, loaded in a static study, given a gusset when it fails, thinned gauge by gauge until it fails again, checked for buckling and drawn on an A3 sheet](docs/assets/demos/shelf-bracket/test_shelf_bracket_designed_by_simulation-motion.gif)

| Design | Peak stress | Safety factor (2 or more) | Tip sag (1 mm at most) | Mass | Verdict |
| --- | --- | --- | --- | --- | --- |
| Plain L, 5 mm plate | 143.0 MPa | 1.92 | 7.59 mm | 175 g | Fails both |
| Gusset added, 5 mm | 18.5 MPa | 14.87 | 0.10 mm | 268 g | Passes, heavy |
| Gusset, 4 mm | 28.1 MPa | 9.78 | 0.16 mm | 217 g | Passes |
| Gusset, 3 mm | 49.4 MPa | 5.56 | 0.29 mm | 165 g | Passes |
| **Gusset, 2 mm** | 111.0 MPa | 2.48 | 0.72 mm | **112 g** | **Passes, kept** |
| Gusset, 1.5 mm | 196.0 MPa | 1.40 | 1.45 mm | 85 g | Fails both |

<sub>The numbers are SOLIDWORKS Simulation's, read back by the agent after each solve. By hand, the plain L's arm is a cantilever with about 150 MPa at the corner; SolidWorks reads 143 MPa. The design kept weighs a third less than the plain bracket that failed, and a buckling study puts its buckling load at 14.4 times the shelf load.</sub>

<details>
<summary><b>The drawing it handed back</b></summary>

![The A3 drawing of the bracket: front, top, side and isometric views, dimensions, notes with the load rating and a filled title block](docs/assets/demos/shelf-bracket/sb-001-drawing.jpg)

</details>

How it works, call by call: [the shelf bracket demo](docs/demos.md#designed-by-simulation-a-shelf-bracket-shelf-bracket).

### More demos

Each one is a live test driving a real SolidWorks session through the same tools an MCP client calls.

<table>
<tr>
<td width="33%" valign="top"><img src="docs/assets/demos/monitor-stand/test_monitor_stand_from_prompt_to_part-motion.gif" alt="A 3D-printable monitor stand from a prompt" width="100%"><img src="docs/assets/demos/monitor-stand/monitor_stand_printing.gif" alt="The monitor stand being 3D printed" width="100%"><br><sub>A 3D-printable monitor stand from a prompt, then printed</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/verify-model/test_assembly_counts_components_mates_and_interference.gif" alt="An assembly: parts, mates and interference" width="100%"><br><sub>An assembly checked: parts, mates and interference</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/drawing-package/test_generate_drawing_package_on_a_block.gif" alt="A full drawing package from one call" width="100%"><br><sub>A full drawing package from one call</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/assets/demos/drawing-dimensions/test_arrange_dimensions_clears_every_overlap.gif" alt="Clearing every dimension overlap" width="100%"><br><sub>Dimensions laid out with no overlaps</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/drawing-package/test_insert_bom_table_lists_both_parts.gif" alt="A BOM on an assembly drawing" width="100%"><br><sub>A BOM on an assembly drawing</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/verify-model/test_verify_model_passes_a_block_and_names_what_is_wrong.gif" alt="verify_model passes a block and names what is wrong" width="100%"><br><sub><code>verify_model</code> passes a block and names what is wrong</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/assets/demos/sheet-metal-flange-edits/test_one_flange_at_r5_flattens_to_the_hand_calculation.gif" alt="A flange at R5 flattens to the hand calculation" width="100%"><br><sub>Sheet metal: the flat length matches the hand calculation</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/surfacing-phase1/test_3d_splines_boundary_and_lofted_surfaces.gif" alt="3D splines, boundary and lofted surfaces" width="100%"><br><sub>Surfacing: 3D splines, boundary and lofted surfaces</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/surfacing-phase2/test_knit_fill_and_knit_into_a_solid.gif" alt="Knitting surfaces into a solid" width="100%"><br><sub>Surfaces filled and knit into a solid</sub></td>
</tr>
<tr>
<td width="33%" valign="top"><img src="docs/assets/demos/tool-gaps/test_a_pin_mates_concentric_in_its_hole_by_two_faces-motion.gif" alt="A pin seated in its hole by two face mates" width="100%"><br><sub>A pin seated in its hole by two face mates</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/tool-gaps/test_a_thin_wall_from_an_open_sketch_makes_a_bent_plate-motion.gif" alt="A bent plate from an open outline" width="100%"><br><sub>A bent plate from an open outline</sub></td>
<td width="33%" valign="top"><img src="docs/assets/demos/engineering-data/test_material_applies_and_changes_mass.gif" alt="Material and mass" width="100%"><br><sub>A material applied, and the mass it gives</sub></td>
</tr>
</table>

**[Every demo, with its prompt and tool calls](docs/demos.md)**

## Quick start

**You need:** Windows 10 or 11, SolidWorks (tested on 2025 and 2026, opened at least once), [Python 3.13+](https://www.python.org/downloads/) and an MCP client such as [Claude Desktop](https://claude.ai/download), [Claude Code](https://claude.com/claude-code), the [ChatGPT desktop app or Codex](https://developers.openai.com/codex).

```powershell
git clone https://github.com/Anoymoboy/SolidworksMCP-python.git
cd SolidworksMCP-python
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

`install.ps1` creates a `.venv`, installs the server into it, then runs a guided setup that:

1. finds your SolidWorks version and the MCP clients on your PC (Claude Desktop, Claude Code, Codex and the ChatGPT desktop app, VS Code, Cursor, LM Studio);
2. lets you pick which ones to connect;
3. starts the server once in mock mode to check it lists its tools;
4. adds a `solidworks` entry to each client you picked, backing up the config first, and tells you what to restart.

Nothing needs a login or an API key, and everything runs on your PC. (Only the optional [remote mode](docs/user-guide/platform-connectivity.md), for a client on another machine, needs a key you make up yourself.)

**Check it works:** open SolidWorks, restart your client, and ask *"What model is open in SolidWorks?"* Then try *"Make a 60 x 40 x 10 mm block with a 12 mm hole through the middle and check its volume."*

<details>
<summary><b>Setup options</b></summary>

Run setup again any time to add a client: `.\.venv\Scripts\solidworks-mcp.exe setup`

| Option | What it does |
| --- | --- |
| `--client claude-desktop` | Configure one client without the list. Repeat for several (`claude-code`, `codex`, `vscode`, `cursor`, `lmstudio`). |
| `--dry-run` | Show what would change, and change nothing. |
| `--yes` | Don't ask: configure every client found. |
| `--remove` | Take the `solidworks` entry out again. |
| `--mock` | Configure mock mode, which answers without SolidWorks. |
| `--year 2026` | The SolidWorks release to work with. Default: the newest installed. |

</details>

<details>
<summary><b>Connect a client by hand</b></summary>

Each client runs `<repo>\.venv\Scripts\solidworks-mcp.exe --year 2026` (your SolidWorks year). For mock mode use `--mock` instead.

**Claude Code**

```powershell
claude mcp add --scope user solidworks -- C:\path\to\SolidworksMCP-python\.venv\Scripts\solidworks-mcp.exe --year 2026
```

**Claude Desktop** (`claude_desktop_config.json`), **Cursor** and **LM Studio** (`%USERPROFILE%\.lmstudio\mcp.json`):

```json
{
  "mcpServers": {
    "solidworks": {
      "command": "C:\\path\\to\\SolidworksMCP-python\\.venv\\Scripts\\solidworks-mcp.exe",
      "args": ["--year", "2026"]
    }
  }
}
```

Quit Claude Desktop from the system tray (closing the window isn't enough) and reopen it.

**Codex and the ChatGPT desktop app** (they share `%USERPROFILE%\.codex\config.toml`):

```toml
[mcp_servers.solidworks]
command = 'C:\path\to\SolidworksMCP-python\.venv\Scripts\solidworks-mcp.exe'
args = ['--year', '2026']
startup_timeout_sec = 60
tool_timeout_sec = 1800
```

Codex gives a tool 60 seconds by default; the longer timeout lets a simulation or flow run finish. `codex mcp list` should show `solidworks`.

**VS Code** (`%APPDATA%\Code\User\mcp.json`):

```json
{
  "servers": {
    "solidworks": {
      "type": "stdio",
      "command": "C:\\path\\to\\SolidworksMCP-python\\.venv\\Scripts\\solidworks-mcp.exe",
      "args": ["--year", "2026"]
    }
  }
}
```

</details>

<details>
<summary><b>Optional features (environment variables)</b></summary>

Set these in your client's `env` block for the server. Every `SOLIDWORKS_MCP_<FIELD>` maps to the config field of the same name.

**Session logging (off by default).** Logs every tool call to a local SQLite database, so a session can be replayed or exported as a runnable Python script ([SolidWorks as code](docs/getting-started/solidworks-as-code.md)).

| Variable | Default | Meaning |
| --- | --- | --- |
| `SOLIDWORKS_MCP_SOC_LOGGING_ENABLED` | `false` | Turn logging on. |
| `SOLIDWORKS_MCP_SOC_SESSION_ID` | *(generated)* | Session name to log under. |
| `SOLIDWORKS_MCP_SOC_DB_PATH` | `.solidworks_mcp/agent_memory.sqlite3` | The database file. |

**API docs index refresh (on by default).** The API-lookup tools read an index of the installed SolidWorks API help and rebuild it when it is older than the threshold.

| Variable | Default | Meaning |
| --- | --- | --- |
| `SOLIDWORKS_MCP_DOCS_INDEX_AUTO_REFRESH` | `true` | Rebuild a stale index automatically. |
| `SOLIDWORKS_MCP_DOCS_INDEX_MAX_AGE_DAYS` | `21` | Age after which the index counts as stale. |

**Leaving tools out.** Set `SOLIDWORKS_MCP_ENABLE_MACRO_RECORDING`, `SOLIDWORKS_MCP_ENABLE_DESIGN_TABLES` or `SOLIDWORKS_MCP_ENABLE_ANALYSIS_TOOLS` to `false` to start without the macro tools (`execute_macro` included), the design table tools, or the analysis, simulation and motion tools.

**Practice mode.** `USE_MOCK_SOLIDWORKS=true` does the same as `--mock`: simulated answers, no SolidWorks.

The server logs a warning for a `SOLIDWORKS_MCP_` variable it does not know. [`.env.example`](.env.example) lists the common ones.

**Pacing.** `SOLIDWORKS_MCP_COM_SETTLE_SECONDS` (default 0.25) and `SOLIDWORKS_MCP_DOC_SETTLE_SECONDS` (default 1.0) set the pause after each call and after opening or closing a document. When SolidWorks shows a dialog during a call, the server waits until a person answers it. `SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS` (default 15) is how long that may take before the server's log names the dialog. Only two Simulation messages that have just an OK button are closed automatically; 0 turns all of this off. `SOLIDWORKS_MCP_SOLVER_STALL_SECONDS` (default 60) is how long a Simulation solver may do nothing before the server stops it and starts the study once more; 0 turns that off.

</details>

## Teach your agent the workflow

Each tool's description says what that tool does. The **`solidworks-mcp` skill** covers what spans tools: the order to build in (sketch, close it, then the feature), units, picking faces and edges, checking results with `verify_model`, recovering from errors, and known limits.

Clients that read MCP resources get it automatically from `skill://solidworks-mcp/SKILL.md`. To install it into Claude Code:

```powershell
.\.venv\Scripts\solidworks-mcp.exe skill install
```

Add `--codex` for Codex and the ChatGPT desktop app, `--project` for the current project's `.claude/skills`, or `--dir <folder>` for another agent's skills folder. Run the same command again after an upgrade: an installed copy doesn't update itself. More in [Agent skill](docs/agents/agent-skill.md).

## How it works

```text
 AI client (Claude, Copilot, Cursor ...)
        │  MCP over stdio
        ▼
 Tools ── strict input schemas, one error boundary (error_type + hint)
        │
        ▼
 Adapter ── circuit breaker
        │
        ├─ pywin32 adapter ── SolidWorks COM API (one STA thread, paced calls, auto-reconnect)
        └─ mock adapter    ── no SolidWorks needed (tests, CI, trying it out)
```

The tools never touch COM directly; everything goes through the adapter, so the same tool runs against real SolidWorks or the mock. More in [Architecture](docs/user-guide/architecture.md).

## Status and limits

- **Windows only for real SolidWorks.** Linux and WSL work for mock mode, the tests and the docs.
- **Tested on SolidWorks 2025 SP5 and 2026.** The tools and demos this project started from were tested on 2026; everything added since, and the bench vise and shelf bracket above, on 2025 SP5. Other releases may work but are untested; please [open an issue](https://github.com/Anoymoboy/SolidworksMCP-python/issues/new/choose) with what you find.
- **Simulation and Flow need their add-ins and licences** (SolidWorks Simulation, Flow Simulation, Motion).
- **Some SolidWorks features have no API route** (for example macro recording and some surface options); those are listed as such rather than faked.
- **ChatGPT on the web can't reach it.** The web app only calls MCP servers on the internet; this one runs on your PC, next to SolidWorks. Use the ChatGPT desktop app or Codex.
- **Mock results are simulated**, for exercising the workflow only, not for engineering decisions.

Every tool's level, and why a tool isn't stable yet, is on the [progress page](docs/progress.md).

## Docs

- [Quick start](docs/getting-started/quickstart.md) and [installation](docs/getting-started/installation.md)
- [Tutorial: build the U-Joint](docs/getting-started/tutorials/u-joint-assembly-build.md)
- [Tool catalog](docs/user-guide/tool-catalog/index.md): every tool, its inputs and examples
- [Demos](docs/demos.md)
- [Agent skill](docs/agents/agent-skill.md) and [COM API pitfalls](docs/agents/com-api-pitfalls.md)
- [Architecture](docs/user-guide/architecture.md)
- [Changelog](CHANGELOG.md)

## Contributing

Issues and pull requests are welcome. For a development install:

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev,test,docs]"
.\dev-commands.ps1            # lists the workflows
.\dev-commands.ps1 dev-test   # the suite that needs no SolidWorks
.\dev-commands.ps1 dev-lint
```

`dev-test-full` adds the live tests against real SolidWorks. Contributor notes, the test layout and the COM rules are in [CLAUDE.md](CLAUDE.md).

## Contact

Found a bug or want a feature? [Open an issue](https://github.com/Anoymoboy/SolidworksMCP-python/issues/new/choose), so others can find the answer too. For anything else, email [anoymoboy.dev@gmail.com](mailto:anoymoboy.dev@gmail.com).

## Credits

This project builds on [andrewbartels1/SolidworksMCP-python](https://github.com/andrewbartels1/SolidworksMCP-python) by Andrew Bartels and its contributors, and extends it with the simulation, flow, motion, sheet metal, weldments, surfacing, drawing-detail and analysis tools, and the live tests behind them.

## License

MIT. See [LICENSE](LICENSE).
