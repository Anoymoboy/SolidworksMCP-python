r"""Design a shelf bracket by simulation, through the MCP tools.

The tool calls an agent makes for the prompt on the Demos page
(``docs/demos.md#shelf-bracket``): model an aluminium wall bracket, load it
in a static study, change the design until it meets both limits, then draw
it and export it for machining.

The requirement
---------------
- A 6061-T6 bracket holds a shelf 200 mm deep, 130 mm down the wall, 40 mm
  wide: two M6 screws into the wall, two wood screws up into the shelf.
- 50 kg on the shelf, shared by two brackets: 250 N on each bracket's arm.
- Factor of safety against yield at least 2, and the arm's tip may sag at
  most 1 mm (L/200).
- As light as it can be.

The design loop
---------------
A. A plain L, 5 mm plate: strong enough (stress about M/Z), far too
   flexible: the arm is a 200 mm cantilever.
B. The same L with a 5 mm gusset across the inside corner: the arm is now
   held up near its end, so it is stiff, with strength to spare.
C. The plate thinned to 3 mm, gusset kept: lighter, and checked again.

Each design is solved by the same study; its results are read back with
``get_study_results`` and judged against the two limits. The lightest design
that passes is kept, checked with ``verify_model``, saved, drawn with
``generate_drawing_package`` (A3, PDF) and exported as STEP.

Model axes: X along the arm (away from the wall), Y up, Z across the
bracket's width. The wall is the plane X = 0. The L is a thin extrusion of
an open chain (wall leg, then arm), 40 mm wide about the Front Plane.

Run on Windows with SolidWorks open, from the repository root::

    .\.venv\Scripts\python.exe scripts\demo_shelf_bracket.py --out-dir "C:\path\to\folder"

It needs SOLIDWORKS Simulation. There is no mock mode: the design loop only
means something with a real solver behind it.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

MATERIAL = "6061-T6 (SS)"


@dataclass(frozen=True)
class Bracket:
    """The bracket and its requirement; lengths in mm, force in N."""

    height: float = 130.0  # wall leg, down the wall from the shelf
    arm: float = 200.0  # shelf arm, from the wall
    width: float = 40.0  # across the bracket (Z)
    plate: float = 5.0  # plate thickness of design A and B
    thin_plate: float = 3.0  # plate thickness tried in design C
    corner_radius: float = 5.0  # fillet in the L's inside corner
    gusset: float = 5.0  # gusset thickness
    gusset_foot: float = 30.0  # gusset meets the wall leg this high (Y)
    gusset_reach: float = 150.0  # gusset meets the arm this far out (X)
    wall_hole: float = 6.6  # M6 clearance
    wall_hole_y: float = 60.0
    shelf_hole: float = 5.0  # wood screw clearance
    shelf_hole_x: float = 165.0
    hole_spacing: float = 24.0  # the two holes of a pair, across Z
    load: float = 250.0  # 50 kg on two brackets
    min_safety_factor: float = 2.0
    max_sag: float = 1.0  # L/200

    def l_volume(self, plate: float) -> float:
        """Volume of the L before holes, fillet and gusset (mm3)."""
        return (self.height * plate + (self.arm - plate) * plate) * self.width

    def holes(self, plate: float) -> float:
        """The four holes' volume: two of each size through the plate (mm3)."""
        return 2 * math.pi / 4 * (self.wall_hole**2 + self.shelf_hole**2) * plate

    def fillet_volume(self) -> float:
        """Material the inside-corner fillet adds (mm3)."""
        return (1 - math.pi / 4) * self.corner_radius**2 * self.width

    def judge(self, results: dict[str, Any]) -> dict[str, Any]:
        """The study's numbers against the two limits."""
        data = results["data"]
        factor = data["factor_of_safety"]["min"]
        sag = abs(data["displacement_mm"]["uy"]["min"]["value"])
        return {
            "max_von_mises_mpa": round(data["von_mises_mpa"]["max"]["value"], 1),
            "factor_of_safety": round(factor, 2),
            "tip_sag_mm": round(sag, 2),
            "strong_enough": factor >= self.min_safety_factor,
            "stiff_enough": sag <= self.max_sag,
            "passes": factor >= self.min_safety_factor and sag <= self.max_sag,
        }


class Session:
    """Calls registered MCP tools by name, prints each, and keeps a transcript."""

    def __init__(self, tools: dict[str, Any]) -> None:
        self.tools = tools
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, name: str, args: dict[str, Any] | None = None) -> dict:
        """Call one tool and require success."""
        shown = json.dumps(args or {}, ensure_ascii=False)
        print(f"{len(self.calls) + 1:>2}. {name}({shown})")
        result = await (self.tools[name]() if args is None else self.tools[name](args))
        self.calls.append({"tool": name, "args": args or {}})
        if result.get("status") != "success":
            raise RuntimeError(f"{name} failed: {result.get('message')}")
        print(f"    -> {result.get('message')}")
        return result

    def note(self, label: str, payload: Any) -> None:
        """Report a judgement the agent makes between calls."""
        print(f"    == {label}: {json.dumps(payload)}")


async def _tools(adapter: Any) -> dict[str, Any]:
    """Register the tool families the build uses; name -> tool function."""
    from fastmcp import FastMCP

    from solidworks_mcp.tools.analysis import register_analysis_tools
    from solidworks_mcp.tools.drawing_automation import (
        register_drawing_automation_tools,
    )
    from solidworks_mcp.tools.engineering_data import register_engineering_data_tools
    from solidworks_mcp.tools.export import register_export_tools
    from solidworks_mcp.tools.file_management import register_file_management_tools
    from solidworks_mcp.tools.modeling import register_modeling_tools
    from solidworks_mcp.tools.part_features import register_part_feature_tools
    from solidworks_mcp.tools.simulation import register_simulation_tools
    from solidworks_mcp.tools.sketching import register_sketching_tools

    mcp = FastMCP("shelf-bracket-demo")
    for register in (
        register_modeling_tools,
        register_sketching_tools,
        register_part_feature_tools,
        register_simulation_tools,
        register_analysis_tools,
        register_engineering_data_tools,
        register_file_management_tools,
        register_export_tools,
        register_drawing_automation_tools,
    ):
        await register(mcp, adapter, {})
    return {t.name: t.fn for t in await mcp.list_tools()}


async def _solve(call: Any, bracket: Bracket, design: str) -> dict[str, Any]:
    """Solve the study for the current geometry and judge the result."""
    await call("run_study", {"study": "Shelf load"})
    results = await call("get_study_results", {"study": "Shelf load"})
    mass = await call("get_mass_properties")
    grams = round(float(mass["mass_properties"]["mass"]["value"]) * 1000)
    verdict = {"design": design, **bracket.judge(results), "mass_g": grams}
    call.note(f"design {design}", verdict)
    return verdict


async def build(bracket: Bracket, out_dir: Path, call: Any) -> dict[str, Any]:
    """Run the build's tool calls in order; return the designs tried."""
    b = bracket
    part = out_dir / "ShelfBracket.SLDPRT"
    await call("create_part", {"name": part.stem, "units": "mm"})

    # Design A: the L, a thin wall grown inside an open chain (wall leg, arm).
    await call("create_sketch", {"plane": "Front"})
    leg = await call("add_line", {"x1": 0, "y1": 0, "x2": 0, "y2": b.height})
    arm = await call("add_line", {"x1": 0, "y1": b.height, "x2": b.arm, "y2": b.height})
    # Dimensioned, so the drawing shows the sizes and they can be changed.
    for line, size in ((leg, b.height), (arm, b.arm)):
        await call(
            "add_sketch_dimension", {"entity1": line["line"]["id"], "value": size}
        )
    await call("exit_sketch")
    await call(
        "create_extrusion",
        {
            "sketch_name": "Sketch1",
            "depth": b.width,
            "both_directions": True,
            "thin_feature": True,
            "thin_thickness": b.plate,
            "thin_side": "one_side",
        },
    )
    inner = [b.plate / 1000, (b.height - b.plate) / 1000, 0]
    await call(
        "add_fillet",
        {
            "radius": b.corner_radius,
            "edge_names": [",".join(f"{v:.6f}" for v in inner)],
        },
    )
    half = b.hole_spacing / 2
    await call(
        "add_hole",
        {
            "points": [[0, b.wall_hole_y, half], [0, b.wall_hole_y, -half]],
            "diameter_mm": b.wall_hole,
            "end": "through_all",
        },
    )
    await call(
        "add_hole",
        {
            "points": [
                [b.shelf_hole_x, b.height, half],
                [b.shelf_hole_x, b.height, -half],
            ],
            "diameter_mm": b.shelf_hole,
            "end": "through_all",
        },
    )
    await call("set_material", {"material_name": MATERIAL})
    expected_a = b.l_volume(b.plate) + b.fillet_volume() - b.holes(b.plate)
    await call(
        "verify_model",
        {
            "bounding_box_mm": [b.arm, b.height, b.width],
            "volume_mm3": round(expected_a, 1),
            "solid_body_count": 1,
        },
    )

    # The study: the back face screwed to the wall, the load on the arm.
    await call("create_study", {"name": "Shelf load"})
    await call("set_study_material", {"material_name": MATERIAL})
    await call("add_fixture", {"faces": [[0, b.height - 30, 0]]})
    await call(
        "add_load",
        {
            "load_type": "force",
            "value": b.load,
            "faces": [[b.arm / 2, b.height, 0]],
            "direction": "Top Plane",
            "reverse": True,
        },
    )
    designs = [await _solve(call, b, "A: plain L, 5 mm")]

    # Design B: a gusset across the inside corner.
    await call("create_sketch", {"plane": "Front"})
    await call(
        "add_line",
        {
            # Drawn from the arm down to the wall, so the corner is on the
            # line's right: the side the rib grows towards.
            "x1": b.gusset_reach,
            "y1": b.height - b.plate,
            "x2": b.plate,
            "y2": b.gusset_foot,
        },
    )
    await call("exit_sketch")
    await call("add_rib", {"thickness_mm": b.gusset})
    designs.append(await _solve(call, b, "B: gusset, 5 mm"))

    # Design C: B has strength and stiffness to spare, so thin the plate and
    # the gusset to save weight, and check again.
    async def dimension(feature: str, value: float) -> str:
        listed = await call("list_model_dimensions", {"feature_name": feature})
        return next(
            d["full_name"]
            for d in listed["data"]
            if abs(float(d["value"]) - value) < 1e-6
        )

    plate = await dimension("Extrude-Thin1", b.plate)
    gusset = await dimension("Rib1", b.gusset)
    await call("set_dimension", {"name": plate, "value": b.thin_plate})
    await call("set_dimension", {"name": gusset, "value": b.thin_plate})
    thin = f"C: gusset, {b.thin_plate:g} mm"
    designs.append(await _solve(call, b, thin))
    if not designs[-1]["passes"]:
        await call("set_dimension", {"name": plate, "value": b.plate})
        await call("set_dimension", {"name": gusset, "value": b.gusset})
        designs.append(await _solve(call, b, "B again"))

    call.note("kept", {k: designs[-1][k] for k in ("design", "mass_g")})
    await call(
        "verify_model",
        {"solid_body_count": 1, "bounding_box_mm": [b.arm, b.height, b.width]},
    )
    await call("save_part", {"file_path": str(part), "overwrite": True})
    await call(
        "export_step",
        {"file_path": str(part.with_suffix(".step")), "format_type": "step"},
    )
    await call(
        "generate_drawing_package",
        {
            "model_path": str(part),
            "output_dir": str(out_dir),
            "title": "SHELF BRACKET",
            "drawing_number": "SB-001",
            "notes": [
                f"RATED {b.load:g} N ON THE ARM, SAFETY FACTOR "
                f"{designs[-1]['factor_of_safety']:g} (STATIC STUDY).",
            ],
        },
    )
    return {"designs": designs, "part": str(part)}


def _parse(argv: list[str] | None) -> argparse.Namespace:
    p = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    p.add_argument(
        "--out-dir",
        type=Path,
        required=True,
        help="folder for the part, drawing and STEP",
    )
    p.add_argument(
        "--calls-json", type=Path, help="write the tool calls made to this file"
    )
    return p.parse_args(argv)


async def _run(args: argparse.Namespace) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

    adapter: Any = PyWin32Adapter({})
    await adapter.connect()
    try:
        call = Session(await _tools(adapter))
        made = await build(Bracket(), args.out_dir, call)
        return made, call.calls
    finally:
        await adapter.disconnect()


def main(argv: list[str] | None = None) -> int:
    """Design the bracket and report each design tried."""
    args = _parse(argv)
    args.out_dir.mkdir(parents=True, exist_ok=True)
    try:
        made, calls = asyncio.run(_run(args))
    except RuntimeError as exc:
        print(f"Stopped: {exc}", file=sys.stderr)
        return 1
    if args.calls_json:
        args.calls_json.write_text(json.dumps(calls, indent=2), encoding="utf-8")
    print(f"\nDone: {len(calls)} tool calls.")
    for design in made["designs"]:
        print(f"  {design}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
