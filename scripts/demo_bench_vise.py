r"""Design a bench vise, through the MCP tools.

The tool calls an agent makes for the prompt at the top of the README
(``docs/demos.md#bench-vise``): a working mechanism taken from a brief to
checked parts, an assembly that moves, and the drawings.

The requirement
---------------
- A bench vise with 100 mm jaws that opens 100 mm.
- A cast body: a fixed jaw, a guide way and the nut block, bolted down
  through four M10 holes.
- A sliding jaw on the way, driven by a 16 mm screw with a 4 mm pitch
  thread and a sliding T-handle. A pin in a groove of the screw's nose pulls
  the jaw back when the vise opens.
- Serrated steel jaw plates, each held by two countersunk M5 screws.
- The body must take a 10 kN clamping force with a factor of safety of 4,
  and the fixed jaw must move less than 0.05 mm.

What is built
-------------
1. ``Body``: an extruded side profile, mounting lugs, the guide way, Hole
   Wizard holes (the nut bore, tapped M5, counterbored M10), fillets and a
   chamfer; then a static study with the clamping force on the jaw seat and
   its reaction in the nut bore.
2. ``SlidingJaw``: the jaw with its tongue, the socket for the screw's nose,
   tapped holes and the hole for the retaining pin.
3. ``JawPlate``: a plate with countersunk holes and a serration cut once and
   patterned across the face.
4. ``LeadScrew``: a revolved blank, the handle hole, and a thread cut by
   sweeping a trapezoid along a helix.
5. ``Handle``, ``Knob``, ``Pin`` and ``JawScrew``: revolved and extruded.
6. ``BenchVise``: the assembly. Twelve components, sixteen mates, no
   interference; the jaw swept over its whole travel; open and closed poses
   kept as configurations; an exploded view, a cut-away and a STEP file.
7. Drawings: the assembly with a BOM and balloons, and the body with a
   section along the screw.

Model axes, as the vise stands on the bench: X along the screw (the jaw
slides along X, the fixed jaw is at the low end), Y up, Z across the jaws.
The bench is Y = 0 and the screw's axis is in the plane Z = 0.

Run on Windows with SolidWorks open, from the repository root::

    .\.venv\Scripts\python.exe scripts\demo_bench_vise.py --out-dir "C:\path\to\folder"

It needs SOLIDWORKS Simulation. There is no mock mode.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import math
import sys
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT / "src"))

IRON = "Ductile Iron"
PLATE_STEEL = "AISI 4340 Steel, normalized"
SCREW_STEEL = "AISI 1045 Steel, cold drawn"
BRASS = "Brass"
STUDY = "Clamping force"

BODY_BLUE = "#2F5D8A"
MACHINED = "#C4C8CC"
PLATE_DARK = "#4A4F55"
BRIGHT_STEEL = "#B8BEC4"
BRASS_YELLOW = "#C9A24A"
BLACK_OXIDE = "#2A2D33"

Point = tuple[float, float]


@dataclass(frozen=True)
class Vise:
    """The vise and its requirement; lengths in mm, forces in N."""

    # Body: the side profile, extruded across the jaws
    length: float = 260.0
    width: float = 100.0  # across the jaws
    bed: float = 40.0  # top of the guide way above the bench
    jaw_top: float = 95.0  # top of the fixed jaw
    jaw_back: float = 22.0  # X where the fixed jaw's sloped back meets its top
    seat: float = 40.0  # X of the face the fixed jaw plate sits on
    ledge: float = 3.0  # step under each jaw plate
    ledge_top: float = 60.0  # the jaw plates stand on it
    block: float = 228.0  # X where the nut block starts
    block_top: float = 72.0
    axis: float = 58.0  # height of the screw's axis
    way_start: float = 50.0  # the guide way's groove, from here to the block
    way_width: float = 30.0
    way_depth: float = 12.0
    lug_x: tuple[float, float] = (70.0, 190.0)
    lug_reach: float = 80.0  # the lugs' outer edges, |Z|
    lug_thickness: float = 20.0
    mount_x: tuple[float, float] = (100.0, 160.0)
    mount_z: float = 65.0
    mount_size: str = "M10"
    mount_counterbore: float = 18.0  # the M10 counterbore's diameter
    root_fillet: float = 5.0
    lug_fillet: float = 12.0
    chamfer: float = 3.0
    # Sliding jaw: its back face on X = 0, the jaw towards -X, the way at Y = 0
    jaw_length: float = 45.0
    jaw_height: float = 55.0
    tongue_depth: float = 11.0
    socket: float = 12.2  # bore for the screw's nose
    socket_depth: float = 15.0
    jaw_fillet: float = 3.0
    # The retaining pin, standing in the jaw beside the screw's nose
    pin: float = 4.0
    pin_length: float = 45.0
    pin_hole_depth: float = 47.0
    pin_offset: float = 6.0  # from the screw's axis, along Z
    pin_inset: float = 7.5  # from the jaw's back face
    # Jaw plates
    plate: float = 8.0  # thickness
    plate_height: float = 35.0
    plate_hole_z: float = 30.0
    serration_pitch: float = 4.0
    serration_depth: float = 1.0
    serrations: int = 25
    # Jaw screws: M5 countersunk; the thread is modelled at its core diameter
    screw_size: str = "M5"
    screw_head: float = 8.8
    screw_neck: float = 5.0
    screw_core: float = 4.13
    screw_length: float = 16.0
    screw_sunk: float = 0.5  # head below the plate's face
    tapped_depth: float = 12.0
    # Lead screw: X = 0 where the thread starts, the nose towards -X
    major: float = 16.0
    minor: float = 12.0
    pitch: float = 4.0
    flank_deg: float = 15.0  # half the thread's 30 degree angle
    relief: float = 2.0  # plain length between the shoulder and the thread
    nose: float = 12.0
    nose_length: float = 15.0
    groove: float = 7.6  # diameter at the bottom of the pin's groove
    groove_width: float = 4.4
    shank: float = 165.0  # shoulder to head
    head: float = 26.0
    head_length: float = 28.0
    handle_hole: float = 8.5
    head_chamfer: float = 1.5
    # Handle
    handle: float = 8.0
    handle_length: float = 150.0
    ball: float = 18.0
    ball_offset: float = 80.0  # ball centres from the middle of the bar
    # The requirement
    opening: float = 100.0
    pose_opening: float = 60.0  # as the vise is assembled
    clamp_force: float = 10000.0
    min_safety_factor: float = 4.0
    max_jaw_movement: float = 0.05
    pull: float = 150.0  # a hand on the handle
    friction: float = 0.15

    # ---- profiles ---------------------------------------------------------------

    def body_profile(self) -> list[Point]:
        """The body's side: (X, Y) corners, in order."""
        seat, ledge = self.seat, self.seat + self.ledge
        return [
            (0, 0),
            (self.length, 0),
            (self.length, self.block_top),
            (self.block, self.block_top),
            (self.block, self.bed),
            (ledge, self.bed),
            (ledge, self.ledge_top),
            (seat, self.ledge_top),
            (seat, self.jaw_top),
            (self.jaw_back, self.jaw_top),
            (0, self.bed),
        ]

    @property
    def jaw_ledge_top(self) -> float:
        """Height of the sliding jaw's ledge above the way."""
        return self.ledge_top - self.bed

    def jaw_profile(self) -> list[Point]:
        """The sliding jaw's side: (X, Y) corners, its back face on X = 0."""
        face = -self.jaw_length
        return [
            (0, 0),
            (0, self.jaw_height),
            (face, self.jaw_height),
            (face, self.jaw_ledge_top),
            (face - self.ledge, self.jaw_ledge_top),
            (face - self.ledge, 0),
        ]

    def screw_profile(self) -> list[Point]:
        """Half the lead screw's section before threading: (X, radius)."""
        shoulder = -self.relief
        tip = shoulder - self.nose_length
        middle = shoulder - self.pin_inset
        low, high = middle - self.groove_width / 2, middle + self.groove_width / 2
        head = shoulder + self.shank
        return [
            (tip, 0),
            (tip, self.nose / 2),
            (low, self.nose / 2),
            (low, self.groove / 2),
            (high, self.groove / 2),
            (high, self.nose / 2),
            (shoulder, self.nose / 2),
            (shoulder, self.major / 2),
            (head, self.major / 2),
            (head, self.head / 2),
            (head + self.head_length, self.head / 2),
            (head + self.head_length, 0),
        ]

    @property
    def thread_length(self) -> float:
        """Length of the helix: it stops as far short of the head as it starts."""
        return self.shank - 2 * self.relief

    def thread_profile(self) -> list[Point]:
        """The thread groove's section at the helix's start: (X, radius).

        A 30 degree trapezoid, half the pitch wide at the pitch diameter,
        running from the core out past the crest.
        """
        pitch_radius = (self.major + self.minor) / 4
        slope = math.tan(math.radians(self.flank_deg))
        root, top = self.minor / 2, self.major / 2 + 0.3
        at_root = round(self.pitch / 4 + (root - pitch_radius) * slope, 4)
        at_top = round(self.pitch / 4 + (top - pitch_radius) * slope, 4)
        return [(-at_root, root), (at_root, root), (at_top, top), (-at_top, top)]

    def jaw_screw_profile(self) -> list[Point]:
        """Half the jaw screw's section: (radius, Y), the head's top on Y = 0."""
        head, neck, core = self.screw_head / 2, self.screw_neck / 2, self.screw_core / 2
        under_head = -round(head - neck, 4)  # a 90 degree countersunk head
        step = -(self.plate - self.screw_sunk)  # where the plate's back face is
        return [
            (0, 0),
            (head, 0),
            (neck, under_head),
            (neck, step),
            (core, step),
            (core, -self.screw_length),
            (0, -self.screw_length),
        ]

    # ---- numbers worked out by hand ---------------------------------------------

    @staticmethod
    def area(points: list[Point]) -> float:
        """The area inside a closed outline (mm2)."""
        pairs = zip(points, points[1:] + points[:1], strict=True)
        return abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in pairs)) / 2

    def jaw_volume(self) -> float:
        """The sliding jaw before its holes and fillet (mm3)."""
        side = self.area(self.jaw_profile()) * self.width
        tongue = (self.jaw_length + self.ledge) * self.way_width * self.tongue_depth
        socket = math.pi / 4 * self.socket**2 * self.socket_depth
        return side + tongue - socket

    def screw_blank_volume(self) -> float:
        """The lead screw as turned, before the handle hole and thread (mm3)."""
        points = self.screw_profile()
        volume = 0.0
        for (x1, r1), (x2, _r2) in zip(points[1:], points[2:], strict=False):
            volume += math.pi * r1**2 * (x2 - x1)
        return volume

    def thread_volume(self) -> float:
        """Metal the thread removes, by Pappus: area x 2 pi x centroid x turns (mm3)."""
        root, crest = self.minor / 2, self.major / 2
        pitch_radius = (root + crest) / 2
        slope = math.tan(math.radians(self.flank_deg))
        depth = crest - root
        area = self.pitch / 2 * depth
        # The groove widens outwards, which moves its centroid off the middle.
        centroid = pitch_radius + slope * depth**3 / (6 * area)
        turns = self.thread_length / self.pitch
        return area * 2 * math.pi * centroid * turns

    def handle_volume(self) -> float:
        """The handle: a bar with a ball on one end (mm3)."""
        r, ball = self.handle / 2, self.ball / 2
        join = math.sqrt(ball**2 - r**2)  # ball centre to where the bar enters
        bar = math.pi * r**2 * (self.handle_length / 2 + self.ball_offset - join)
        cap = ball - join
        sphere = 4 / 3 * math.pi * ball**3 - math.pi * cap**2 * (3 * ball - cap) / 3
        return bar + sphere

    def jaw_screw_volume(self) -> float:
        """The jaw screw (mm3)."""
        points = self.jaw_screw_profile()
        volume = 0.0
        for (r1, y1), (r2, y2) in zip(points[1:], points[2:], strict=False):
            volume += math.pi / 3 * (y1 - y2) * (r1**2 + r1 * r2 + r2**2)
        return volume

    def clamp_force_from_pull(self) -> float:
        """Clamping force from one hand on the handle (N).

        The torque to drive a 30 degree thread against a load, plus friction
        where the nose pushes on the jaw.
        """
        mean = (self.major + self.minor) / 2
        secant = 1 / math.cos(math.radians(self.flank_deg))
        drag = math.pi * self.friction * mean * secant
        thread = (
            mean
            / 2
            * (self.pitch + drag)
            / (math.pi * mean - self.friction * self.pitch * secant)
        )
        collar = self.friction * self.nose / 3  # friction radius of a flat end
        torque = self.pull * self.handle_length / 2
        return torque / (thread + collar)

    def self_locking(self) -> bool:
        """Whether friction holds the screw when the hand lets go."""
        mean = (self.major + self.minor) / 2
        lead = math.atan(self.pitch / (math.pi * mean))
        return lead < math.atan(self.friction / math.cos(math.radians(self.flank_deg)))

    def jaw_root_stress(self) -> float:
        """Bending stress where the fixed jaw meets the way, M / Z (MPa)."""
        arm = (self.ledge_top + self.jaw_top) / 2 - self.bed
        thickness = self.seat + self.ledge
        return self.clamp_force * arm / (self.width * thickness**2 / 6)

    # ---- where things sit in the assembly ---------------------------------------

    def jaw_x(self, opening: float) -> float:
        """X of the sliding jaw's back face for a jaw opening."""
        return self.seat + 2 * self.plate + opening + self.jaw_length

    def seat_gap(self, opening: float) -> float:
        """Distance between the two jaws' plate seats for a jaw opening."""
        return 2 * self.plate + opening

    @property
    def plate_y(self) -> float:
        """Height of the jaw screws, half way up the plates."""
        return self.ledge_top + self.plate_height / 2

    @property
    def handle_x(self) -> float:
        """X of the handle hole on the lead screw."""
        return self.shank - self.relief + self.head_length / 2


class Session:
    """Calls registered MCP tools by name, prints each, and keeps a transcript."""

    def __init__(self, tools: dict[str, Any]) -> None:
        self.tools = tools
        self.calls: list[dict[str, Any]] = []

    async def __call__(self, name: str, args: dict[str, Any] | None = None) -> dict:
        """Call one tool and require success."""
        shown = json.dumps(args or {}, ensure_ascii=False)
        print(f"{len(self.calls) + 1:>3}. {name}({shown})")
        result = await (self.tools[name]() if args is None else self.tools[name](args))
        self.calls.append({"tool": name, "args": args or {}})
        if result.get("status") != "success" or result.get("verdict") == "fail":
            raise RuntimeError(f"{name} failed: {result.get('message')}")
        print(f"     -> {result.get('message')}")
        return result

    def note(self, label: str, payload: Any) -> None:
        """Report a judgement the agent makes between calls."""
        print(f"     == {label}: {json.dumps(payload)}")


async def _tools(adapter: Any) -> dict[str, Any]:
    """Every tool, registered as the server registers them; name -> function."""
    from fastmcp import FastMCP

    from solidworks_mcp.config import SolidWorksMCPConfig
    from solidworks_mcp.tools import register_tools

    mcp = FastMCP("bench-vise-demo")
    await register_tools(mcp, adapter, SolidWorksMCPConfig())
    return {t.name: t.fn for t in await mcp.list_tools()}


def _edge(x: float, y: float, z: float) -> str:
    """An edge by a point on it, as add_fillet and add_chamfer take it (metres)."""
    return ",".join(f"{v / 1000:.6f}" for v in (x, y, z))


def _mass(reply: dict[str, Any]) -> float:
    return round(float(reply["mass_properties"]["mass"]["value"]), 3)


async def _outline(call: Any, plane: str, points: list[Point]) -> str:
    """Draw a closed outline of straight lines on a plane; the open sketch's name."""
    sketch = await call("create_sketch", {"plane": plane})
    for (x1, y1), (x2, y2) in zip(points, points[1:] + points[:1], strict=True):
        await call("add_line", {"x1": x1, "y1": y1, "x2": x2, "y2": y2})
    return str(sketch["sketch"]["name"])


async def _describe(call: Any, description: str) -> None:
    """Name the part for the parts list: its Description property."""
    await call("set_custom_property", {"name": "Description", "value": description})


async def _finish(
    call: Any, out_dir: Path, name: str, material: str, colour: str, description: str
) -> None:
    await call("set_material", {"material_name": material})
    await call("set_appearance", {"color": colour})
    await _describe(call, description)
    await call("save_part", {"file_path": str(out_dir / f"{name}.SLDPRT")})


async def _body(v: Vise, out_dir: Path, call: Any) -> dict[str, Any]:
    """The body: fixed jaw, guide way, nut block and mounting lugs."""
    await call("create_part", {"name": "Body"})
    side = await _outline(call, "Front", v.body_profile())
    await call("exit_sketch")
    await call(
        "create_extrusion",
        {"sketch_name": side, "depth": v.width, "both_directions": True},
    )
    lugs = await call("create_sketch", {"plane": "Top"})
    await call(
        "add_rectangle",
        {"x1": v.lug_x[0], "y1": -v.lug_reach, "x2": v.lug_x[1], "y2": v.lug_reach},
    )
    await call("exit_sketch")
    await call(
        "create_extrusion",
        {"sketch_name": lugs["sketch"]["name"], "depth": v.lug_thickness},
    )
    top = await call(
        "create_reference_plane", {"reference": "Top Plane", "offset": v.bed}
    )
    way = await call("create_sketch", {"plane": top["plane"]["name"]})
    await call(
        "add_rectangle",
        {
            "x1": v.way_start,
            "y1": -v.way_width / 2,
            "x2": v.block,
            "y2": v.way_width / 2,
        },
    )
    await call("exit_sketch")
    await call(
        "create_cut_extrude",
        {"sketch_name": way["sketch"]["name"], "depth": v.way_depth},
    )
    await call(
        "add_hole",
        {
            "points": [[v.length, v.axis, 0]],
            "hole_type": "simple",
            "diameter_mm": v.major,
            "end": "blind",
            "depth_mm": v.length - v.block + 2,
        },
    )
    await call(
        "add_hole",
        {
            "points": [
                [v.seat, v.plate_y, z] for z in (-v.plate_hole_z, v.plate_hole_z)
            ],
            "hole_type": "tapped",
            "size": v.screw_size,
            "depth_mm": v.tapped_depth,
        },
    )
    for z in (-v.mount_z, v.mount_z):  # one lug, one flat face, at a time
        await call(
            "add_hole",
            {
                "points": [[x, v.lug_thickness, z] for x in v.mount_x],
                "hole_type": "counterbore",
                "size": v.mount_size,
            },
        )
    await call(
        "add_fillet",
        {
            "radius": v.root_fillet,
            "edge_names": [_edge(v.seat + v.ledge, v.bed, v.width / 4)],
        },
    )
    await call(
        "add_fillet",
        {
            "radius": v.lug_fillet,
            "edge_names": [
                _edge(x, v.lug_thickness / 2, z)
                for x in v.lug_x
                for z in (-v.lug_reach, v.lug_reach)
            ],
        },
    )
    await call(
        "add_chamfer",
        {
            "distance": v.chamfer,
            "edge_names": [_edge(v.length, v.block_top, v.width / 4)],
        },
    )
    await call("set_material", {"material_name": IRON})
    await call("set_appearance", {"color": BODY_BLUE})
    middle = (v.way_start + v.block) / 2
    for z in (-v.width / 3.2, v.width / 3.2):  # the machined ways, either side
        await call(
            "set_appearance",
            {"color": MACHINED, "scope": "face", "point_mm": [middle, v.bed, z]},
        )
    await call(
        "verify_model",
        {"bounding_box_mm": [v.length, v.jaw_top, 2 * v.lug_reach]},
    )
    mass = await call("get_mass_properties")
    await _describe(call, "VISE BODY")
    await call("save_part", {"file_path": str(out_dir / "Body.SLDPRT")})
    return {"mass_kg": _mass(mass)}


async def _clamp_check(v: Vise, call: Any) -> dict[str, Any]:
    """The body under the clamping force: stress, safety factor and movement."""
    hand = {
        "pull_on_handle_n": v.pull,
        "clamping_force_n": round(v.clamp_force_from_pull()),
        "self_locking": v.self_locking(),
        "design_force_n": v.clamp_force,
    }
    call.note("what one hand on the handle clamps with", hand)
    await call("create_study", {"name": STUDY})
    await call(
        "add_fixture",
        {"faces": [[v.length / 2, 0, 0]], "fixture_type": "fixed", "study": STUDY},
    )
    await call(
        "add_load",
        {
            "faces": [[v.seat, v.ledge_top + 20, 0]],
            "load_type": "force",
            "value": v.clamp_force,
            "study": STUDY,
        },
    )
    await call(
        "add_load",
        {
            "faces": [[(v.block + v.length) / 2, v.axis + v.major / 2, 0]],
            "load_type": "force",
            "value": v.clamp_force,
            "direction": "Right Plane",
            "study": STUDY,
        },
    )
    await call("run_study", {"study": STUDY})
    results = await call("get_study_results", {"study": STUDY})
    probe = await call(
        "probe_study_results",
        {"points": [[v.seat, v.jaw_top, 0]], "study": STUDY},
    )
    data = results["data"]
    factor = data["factor_of_safety"]["min"]
    movement = probe["data"]["points"][0]["displacement_mm"]["resultant"]
    check = {
        "clamping_force_n": v.clamp_force,
        "max_von_mises_mpa": round(data["von_mises_mpa"]["max"]["value"], 1),
        "jaw_root_by_hand_mpa": round(v.jaw_root_stress(), 1),
        "factor_of_safety": round(factor, 1),
        "jaw_movement_mm": round(movement, 4),
        "passes": factor >= v.min_safety_factor and movement <= v.max_jaw_movement,
    }
    call.note("the body under the clamping force", check)
    await call("save_part")
    return {"by_hand": hand, **check}


async def _sliding_jaw(v: Vise, out_dir: Path, call: Any) -> None:
    """The sliding jaw: its tongue, the screw's socket and the pin's hole."""
    face = -v.jaw_length
    await call("create_part", {"name": "SlidingJaw"})
    side = await _outline(call, "Front", v.jaw_profile())
    await call("exit_sketch")
    await call(
        "create_extrusion",
        {"sketch_name": side, "depth": v.width, "both_directions": True},
    )
    tongue = await call("create_sketch", {"plane": "Top"})
    await call(
        "add_rectangle",
        {
            "x1": face - v.ledge,
            "y1": -v.way_width / 2,
            "x2": 0,
            "y2": v.way_width / 2,
        },
    )
    await call("exit_sketch")
    await call(
        "create_extrusion",
        {
            "sketch_name": tongue["sketch"]["name"],
            "depth": v.tongue_depth,
            "reverse_direction": True,
        },
    )
    socket_y = v.axis - v.bed
    socket = await call("create_sketch", {"plane": "Right"})
    await call(
        "add_circle", {"center_x": 0, "center_y": socket_y, "radius": v.socket / 2}
    )
    await call("exit_sketch")
    await call(
        "create_cut_extrude",
        {"sketch_name": socket["sketch"]["name"], "depth": v.socket_depth},
    )
    await call(
        "verify_model",
        {
            "bounding_box_mm": [
                v.jaw_length + v.ledge,
                v.jaw_height + v.tongue_depth,
                v.width,
            ],
            "volume_mm3": round(v.jaw_volume()),
        },
    )
    plate_y = v.plate_y - v.bed
    await call(
        "add_hole",
        {
            "points": [[face, plate_y, z] for z in (-v.plate_hole_z, v.plate_hole_z)],
            "hole_type": "tapped",
            "size": v.screw_size,
            "depth_mm": v.tapped_depth,
        },
    )
    await call(
        "add_hole",
        {
            "points": [[-v.pin_inset, v.jaw_height, v.pin_offset]],
            "hole_type": "simple",
            "diameter_mm": v.pin,
            "end": "blind",
            "depth_mm": v.pin_hole_depth,
        },
    )
    await call(
        "add_fillet",
        {
            "radius": v.jaw_fillet,
            "edge_names": [_edge(0, v.jaw_height, v.width / 4)],
        },
    )
    await _finish(call, out_dir, "SlidingJaw", IRON, BODY_BLUE, "SLIDING JAW")


async def _jaw_plate(v: Vise, out_dir: Path, call: Any) -> None:
    """A jaw plate: countersunk holes and a serrated face (the face is Z = plate)."""
    half = v.width / 2
    await call("create_part", {"name": "JawPlate"})
    await call("create_sketch", {"plane": "Front"})
    await call(
        "add_rectangle", {"x1": -half, "y1": 0, "x2": half, "y2": v.plate_height}
    )
    await call("exit_sketch")
    await call("create_extrusion", {"depth": v.plate})
    await call(
        "add_hole",
        {
            "points": [
                [x, v.plate_height / 2, v.plate]
                for x in (-v.plate_hole_z, v.plate_hole_z)
            ],
            "hole_type": "countersink",
            "size": v.screw_size,
        },
    )
    # One V groove down the face, at the first serration. On the Top plane a
    # sketch's y is the model's -Z.
    first = -(v.serrations - 1) / 2 * v.serration_pitch
    proud, deep = -(v.plate + 0.2), -(v.plate - v.serration_depth)
    half_width = (deep - proud) * 1.0  # a 90 degree groove
    groove = await _outline(
        call,
        "Top",
        [(first - half_width, proud), (first + half_width, proud), (first, deep)],
    )
    await call("exit_sketch")
    cut = await call(
        "create_cut_extrude",
        {"sketch_name": groove, "depth": 10.0, "end_condition": "ThroughAllBoth"},
    )
    await call(
        "pattern_linear",
        {
            "features": [cut["cut_extrude"]["name"]],
            "direction": [0, 0, 0],
            "count": v.serrations,
            "spacing_mm": v.serration_pitch,
        },
    )
    await call("verify_model", {"bounding_box_mm": [v.width, v.plate_height, v.plate]})
    await _finish(
        call, out_dir, "JawPlate", PLATE_STEEL, PLATE_DARK, "JAW PLATE, SERRATED"
    )


async def _lead_screw(v: Vise, out_dir: Path, call: Any) -> dict[str, Any]:
    """The lead screw: a turned blank, the handle hole and a cut thread."""
    profile = v.screw_profile()
    await call("create_part", {"name": "LeadScrew"})
    blank = await _outline(call, "Front", profile)
    await call(
        "add_centerline",
        {"x1": profile[0][0] - 10, "y1": 0, "x2": profile[-1][0] + 10, "y2": 0},
    )
    await call("exit_sketch")
    await call(
        "create_revolve", {"sketch_name": blank, "axis_entity": "", "angle": 360}
    )
    await call("verify_model", {"volume_mm3": round(v.screw_blank_volume())})
    hole = await call("create_sketch", {"plane": "Front"})
    await call(
        "add_circle",
        {"center_x": v.handle_x, "center_y": 0, "radius": v.handle_hole / 2},
    )
    await call("exit_sketch")
    await call(
        "create_cut_extrude",
        {
            "sketch_name": hole["sketch"]["name"],
            "depth": 10.0,
            "end_condition": "ThroughAllBoth",
        },
    )
    head = v.shank - v.relief
    await call(
        "add_chamfer",
        {
            "distance": v.head_chamfer,
            "edge_names": [
                _edge(head, v.head / 2, 0),
                _edge(head + v.head_length, v.head / 2, 0),
            ],
        },
    )
    # The thread: a helix from the Right plane (X = 0) along the shank, and the
    # groove's section on the Front plane where the helix starts, at the top.
    base = await call("create_sketch", {"plane": "Right"})
    await call(
        "add_circle",
        {"center_x": 0, "center_y": 0, "radius": (v.major + v.minor) / 4},
    )
    await call("exit_sketch")
    helix = await call(
        "create_helix",
        {
            "sketch_name": base["sketch"]["name"],
            "defined_by": "height_and_pitch",
            "height_mm": v.thread_length,
            "pitch_mm": v.pitch,
            "start_angle_deg": 90,
        },
    )
    section = await _outline(call, "Front", v.thread_profile())
    await call("exit_sketch")
    thread = await call(
        "create_cut_sweep", {"path": helix["data"]["feature"], "profile": section}
    )
    change = (thread.get("data") or {}).get("change") or {}
    cut = {
        "turns": v.thread_length / v.pitch,
        "removed_mm3": change.get("volume_delta_mm3"),
        "by_hand_mm3": -round(v.thread_volume()),
    }
    call.note("the thread against area x 2 pi x radius x turns", cut)
    await _finish(
        call,
        out_dir,
        "LeadScrew",
        SCREW_STEEL,
        BRIGHT_STEEL,
        f"LEAD SCREW, TR{v.major:.0f} X {v.pitch:.0f}",
    )
    return cut


async def _handle(v: Vise, out_dir: Path, call: Any) -> None:
    """The handle: a bar along Y with a ball on its lower end."""
    r, ball = v.handle / 2, v.ball / 2
    top, centre = v.handle_length / 2, -v.ball_offset
    join = round(centre + math.sqrt(ball**2 - r**2), 6)
    await call("create_part", {"name": "Handle"})
    sketch = await call("create_sketch", {"plane": "Front"})
    for x1, y1, x2, y2 in (
        (0, top, r, top),
        (r, top, r, join),
        (0, centre - ball, 0, top),
    ):
        await call("add_line", {"x1": x1, "y1": y1, "x2": x2, "y2": y2})
    await call(
        "add_arc",
        {
            "center_x": 0,
            "center_y": centre,
            "start_x": r,
            "start_y": join,
            "end_x": 0,
            "end_y": centre - ball,
            "direction": "clockwise",
        },
    )
    await call(
        "add_centerline", {"x1": 0, "y1": centre - ball - 10, "x2": 0, "y2": top + 10}
    )
    await call("exit_sketch")
    await call(
        "create_revolve",
        {"sketch_name": sketch["sketch"]["name"], "axis_entity": "", "angle": 360},
    )
    await call("verify_model", {"volume_mm3": round(v.handle_volume())})
    await call("set_material", {"material_name": SCREW_STEEL})
    await call("set_appearance", {"color": BRIGHT_STEEL})
    await call(
        "set_appearance",
        {"color": BRASS_YELLOW, "scope": "face", "point_mm": [ball, centre, 0]},
    )
    await _describe(call, f"HANDLE, {v.handle:.0f} DIA X {v.handle_length:.0f}")
    await call("save_part", {"file_path": str(out_dir / "Handle.SLDPRT")})


async def _knob(v: Vise, out_dir: Path, call: Any) -> None:
    """The handle's other ball: its hole runs from the centre out along -Y."""
    ball, bore = v.ball / 2, v.handle / 2 + 0.05
    rim = -round(math.sqrt(ball**2 - bore**2), 6)
    await call("create_part", {"name": "Knob"})
    sketch = await call("create_sketch", {"plane": "Front"})
    for x1, y1, x2, y2 in ((0, 0, bore, 0), (bore, 0, bore, rim), (0, ball, 0, 0)):
        await call("add_line", {"x1": x1, "y1": y1, "x2": x2, "y2": y2})
    await call(
        "add_arc",
        {
            "center_x": 0,
            "center_y": 0,
            "start_x": bore,
            "start_y": rim,
            "end_x": 0,
            "end_y": ball,
        },
    )
    await call("add_centerline", {"x1": 0, "y1": -ball - 5, "x2": 0, "y2": ball + 5})
    await call("exit_sketch")
    await call(
        "create_revolve",
        {"sketch_name": sketch["sketch"]["name"], "axis_entity": "", "angle": 360},
    )
    # The hole trims the ball where it comes out, so it is not quite a sphere.
    await call(
        "verify_model", {"bounding_box_mm": [v.ball, round(ball - rim, 3), v.ball]}
    )
    await _finish(call, out_dir, "Knob", BRASS, BRASS_YELLOW, "HANDLE KNOB")


async def _pin(v: Vise, out_dir: Path, call: Any) -> None:
    """The retaining pin: a round bar along Y, its middle at the origin."""
    await call("create_part", {"name": "Pin"})
    await call("create_sketch", {"plane": "Top"})
    await call("add_circle", {"center_x": 0, "center_y": 0, "radius": v.pin / 2})
    await call("exit_sketch")
    await call("create_extrusion", {"depth": v.pin_length, "both_directions": True})
    await call(
        "verify_model",
        {"volume_mm3": round(math.pi / 4 * v.pin**2 * v.pin_length, 1)},
    )
    await _finish(
        call,
        out_dir,
        "Pin",
        SCREW_STEEL,
        BRIGHT_STEEL,
        f"RETAINING PIN, {v.pin:.0f} DIA X {v.pin_length:.0f}",
    )


async def _jaw_screw(v: Vise, out_dir: Path, call: Any) -> None:
    """A countersunk M5 screw along -Y, its head's top on Y = 0."""
    profile = v.jaw_screw_profile()
    await call("create_part", {"name": "JawScrew"})
    sketch = await _outline(call, "Front", profile)
    await call("add_centerline", {"x1": 0, "y1": 5, "x2": 0, "y2": -v.screw_length - 5})
    await call("exit_sketch")
    await call(
        "create_revolve", {"sketch_name": sketch, "axis_entity": "", "angle": 360}
    )
    await call("verify_model", {"volume_mm3": round(v.jaw_screw_volume(), 1)})
    await _finish(
        call,
        out_dir,
        "JawScrew",
        SCREW_STEEL,
        BLACK_OXIDE,
        f"SCREW, {v.screw_size} X {v.screw_length:.0f} COUNTERSUNK",
    )


def _placements(v: Vise) -> list[dict[str, Any]]:
    """Every component's part, position and turn, for the assembled pose.

    Each part is put where it belongs, so the mates only have to hold it.
    """
    back = v.jaw_x(v.pose_opening)
    grip_fixed = v.seat + v.plate
    grip_moving = grip_fixed + v.pose_opening
    screw_x = back + v.relief
    handle_x = screw_x + v.handle_x
    plain = [
        ("Body", [0, 0, 0], None),
        ("SlidingJaw", [back, v.bed, 0], None),
        ("LeadScrew", [screw_x, v.axis, 0], None),
        (
            "Pin",
            [
                back - v.pin_inset,
                v.bed + v.jaw_height - v.pin_length / 2,
                v.pin_offset,
            ],
            None,
        ),
        # The plates' faces (their +Z) turn to face each other.
        ("JawPlate", [v.seat, v.ledge_top, 0], [0, 90, 0]),
        ("JawPlate", [grip_moving + v.plate, v.ledge_top, 0], [0, -90, 0]),
    ]
    screws = [
        ("JawScrew", [x, v.plate_y, z], turn)
        for x, turn in (
            (grip_fixed - v.screw_sunk, [0, 0, -90]),  # head towards +X
            (grip_moving + v.screw_sunk, [0, 0, 90]),  # head towards -X
        )
        for z in (-v.plate_hole_z, v.plate_hole_z)
    ]
    handle = [
        ("Handle", [handle_x, v.axis, 0], [90, 0, 0]),  # the bar along Z
        ("Knob", [handle_x, v.axis, v.ball_offset], [90, 0, 0]),
    ]
    return [
        {"part": part, "position": position, "rotation": rotation}
        for part, position, rotation in plain + screws + handle
    ]


def _mates(v: Vise) -> list[dict[str, Any]]:
    """The mates: the mechanism by faces and planes, the fasteners locked on."""
    socket_y = v.axis - v.bed
    seat_y = v.ledge_top + 20
    return [
        # The sliding jaw: on the way, centred, and a set distance from the
        # fixed jaw (the distance between the two plate seats).
        {
            "component_a": "SlidingJaw-1",
            "component_b": "Body-1",
            "face_a": [-v.jaw_length / 2, 0, v.width / 3.2],
            "face_b": [(v.way_start + v.block) / 2, v.bed, v.width / 3.2],
        },
        {
            "component_a": "SlidingJaw-1",
            "component_b": "Body-1",
            "entity_a": "Front Plane",
            "entity_b": "Front Plane",
        },
        {
            "component_a": "SlidingJaw-1",
            "component_b": "Body-1",
            "face_a": [-v.jaw_length, seat_y - v.bed, 0],
            "face_b": [v.seat, seat_y, 0],
            "mate_type": "distance",
            "distance": v.seat_gap(v.pose_opening),
        },
        # The lead screw: in the nut, its nose on the bottom of the socket.
        {
            "component_a": "LeadScrew-1",
            "component_b": "Body-1",
            "face_a": [v.shank - v.relief + 5, v.head / 2, 0],
            "face_b": [(v.block + v.length) / 2, v.axis + v.major / 2, 0],
            "mate_type": "concentric",
        },
        {
            "component_a": "LeadScrew-1",
            "component_b": "SlidingJaw-1",
            "face_a": [-v.relief - v.nose_length, 0, 0],
            "face_b": [-v.socket_depth, socket_y, 0],
        },
        {
            "component_a": "LeadScrew-1",
            "component_b": "Body-1",
            "entity_a": "Top Plane",
            "entity_b": "Top Plane",
            "mate_type": "parallel",
        },
        # The handle: through the screw's head, centred on its axis.
        {
            "component_a": "Handle-1",
            "component_b": "LeadScrew-1",
            "face_a": [v.handle / 2, 0, 0],
            "face_b": [v.handle_x, v.handle_hole / 2, v.head / 4],
            "mate_type": "concentric",
        },
        {
            "component_a": "Handle-1",
            "component_b": "LeadScrew-1",
            "entity_a": "Top Plane",
            "entity_b": "Front Plane",
        },
        *(
            {"component_a": a, "component_b": b, "mate_type": "lock"}
            for a, b in (
                ("Knob-1", "Handle-1"),
                ("Pin-1", "SlidingJaw-1"),
                ("JawPlate-1", "Body-1"),
                ("JawPlate-2", "SlidingJaw-1"),
                ("JawScrew-1", "Body-1"),
                ("JawScrew-2", "Body-1"),
                ("JawScrew-3", "SlidingJaw-1"),
                ("JawScrew-4", "SlidingJaw-1"),
            )
        ),
    ]


#: The exploded view: which components move, along which axis, how far (mm).
_EXPLODE = (
    (["LeadScrew-1", "Handle-1", "Knob-1"], "x", 190),
    (["Knob-1"], "z", 30),
    (["Handle-1"], "-z", 100),
    (
        ["SlidingJaw-1", "JawPlate-2", "JawScrew-3", "JawScrew-4", "Pin-1"],
        "y",
        110,
    ),
    (["Pin-1"], "y", 60),
    (["JawPlate-2", "JawScrew-3", "JawScrew-4"], "-x", 40),
    (["JawScrew-3", "JawScrew-4"], "-x", 40),
    (["JawPlate-1", "JawScrew-1", "JawScrew-2"], "x", 25),
    (["JawScrew-1", "JawScrew-2"], "x", 30),
)


async def _assembly(v: Vise, out_dir: Path, call: Any) -> dict[str, Any]:
    """Put the vise together, prove it moves, pose it, explode it and export it."""
    placements = _placements(v)
    await call("create_assembly", {"name": "BenchVise"})
    await call(
        "insert_components",
        {
            "items": [
                {
                    "file_path": str(out_dir / f"{p['part']}.SLDPRT"),
                    "x_mm": p["position"][0],
                    "y_mm": p["position"][1],
                    "z_mm": p["position"][2],
                    "fixed": p["part"] == "Body",
                }
                for p in placements
                if p["rotation"] is None
            ]
        },
    )
    for p in placements:
        if p["rotation"] is not None:
            x, y, z = p["position"]
            await call(
                "insert_component",
                {
                    "file_path": str(out_dir / f"{p['part']}.SLDPRT"),
                    "x": x,
                    "y": y,
                    "z": z,
                    "rotation": p["rotation"],
                    "anchor": "origin",
                },
            )
    await call("list_components")

    travel = ""
    mates = _mates(v)
    for mate in mates:
        added = await call("add_mate", {"alignment": "closest", **mate})
        if mate.get("mate_type") == "distance":
            travel = str(added["mate"]["name"])
    await call("check_interference", {"check_all_components": True})
    await call(
        "verify_model",
        {
            "component_count": len(placements),
            "mate_count": len(mates),
            "no_interference": True,
        },
    )
    mass = await call("get_mass_properties")
    weight = round(float(mass["mass_properties"]["mass"]["value"]), 2)
    await call("save_assembly", {"file_path": str(out_dir / "BenchVise.SLDASM")})

    # The jaw over its whole travel, from nearly shut to fully open.
    swept = await call(
        "sweep_mate",
        {
            "name": travel,
            "start": v.seat_gap(2.0),
            "end": v.seat_gap(v.opening),
            "steps": 8,
            "clearance_pairs": [["JawPlate-1", "JawPlate-2"]],
            # The jaw slides on the way and the screw turns in its nut:
            # contact is how it works, an overlap would be a collision.
            "count_contact": False,
        },
    )
    steps = swept["data"]["steps"]
    sweep = {
        "poses": len(steps),
        "collisions": sum(s["interference_count"] for s in steps),
        "jaw_gap_mm": [round(s["clearances"][0]["clearance_mm"], 2) for s in steps],
    }
    call.note("the jaw's travel, pose by pose", sweep)
    for name, opening in (("Open", v.opening), ("Closed", 0.0)):
        await call("add_configuration", {"name": name})
        await call(
            "edit_mate",
            {
                "name": travel,
                "distance_mm": v.seat_gap(opening),
                "configurations": "this",
            },
        )
    await call("activate_configuration", {"name": "Default"})
    await call("verify_configuration_poses")

    for components, axis, distance in _EXPLODE:
        await call(
            "add_explode_step",
            {"components": components, "axis": axis, "distance_mm": distance},
        )
    picture = {"format_type": "png", "view_orientation": "isometric"}
    await call(
        "export_image",
        {"file_path": str(out_dir / "BenchVise-exploded.png"), **picture},
    )
    await call("set_exploded", {"exploded": False})
    await call("export_image", {"file_path": str(out_dir / "BenchVise.png"), **picture})
    await call("set_model_section", {"plane": "Front"})
    await call(
        "export_image", {"file_path": str(out_dir / "BenchVise-section.png"), **picture}
    )
    await call("clear_model_section")
    await call("save_assembly")
    await call("export_step", {"file_path": str(out_dir / "BenchVise.step")})
    return {"mass_kg": weight, "travel_mate": travel, "sweep": sweep}


#: Where things go on the assembly drawing's A3 sheet (mm from its lower left).
_ASSEMBLY_VIEW_AT = [135.0, 150.0]
_BOM_AT = [236.0, 216.0]  # the table's lower left corner
_NOTE_AT = [20.0, 24.0]
#: The body drawing's section view: the cell the isometric would have had.
_SECTION_AT = [317.0, 222.0]


def _view(views: dict[str, Any], orientation: str, default: str) -> str:
    """The name of the drawing view with a given orientation."""
    for view in (views.get("data") or {}).get("views", []):
        if orientation in str(view.get("orientation")).lower():
            return str(view["name"])
    return default


async def _drawings(v: Vise, out_dir: Path, call: Any, made: dict) -> None:
    """The drawings: the assembly with its BOM, and the body with a section."""
    check = made["clamp_check"]
    # The assembly: one exploded isometric, a parts list and balloons.
    await call("create_drawing", {"name": "BV-100"})
    await call("update_sheet_format", {"paper_size": "A3", "projection": "third"})
    placed = await call(
        "create_drawing_view",
        {
            "model_path": str(out_dir / "BenchVise.SLDASM"),
            "view_type": "isometric",
            "position_x": _ASSEMBLY_VIEW_AT[0],
            "position_y": _ASSEMBLY_VIEW_AT[1],
        },
    )
    view = str(placed["data"]["name"])
    await call("set_drawing_view_exploded", {"view": view})
    # The sheet's scale, set once its view is placed, so the title block agrees.
    await call("set_sheet_scale", {"numerator": 1, "denominator": 3})
    await call("move_drawing_view", {"view": view, "position_mm": _ASSEMBLY_VIEW_AT})
    await call(
        "insert_bom_table",
        {"view_name": view, "x_mm": _BOM_AT[0], "y_mm": _BOM_AT[1]},
    )
    await call("add_balloons", {"view": view})
    await call(
        "update_title_block",
        {
            "title": "BENCH VISE",
            "drawing_number": "BV-100",
            "revision": "A",
            "date": date.today().isoformat(),
        },
    )
    await call(
        "add_note",
        {
            "text": (
                f"JAWS {v.width:.0f} WIDE, OPENING 0 TO {v.opening:.0f}. "
                f"SCREW TR{v.major:.0f} X {v.pitch:.0f}. "
                f"MASS {made['assembly']['mass_kg']} KG."
            ),
            "position_x": _NOTE_AT[0],
            "position_y": _NOTE_AT[1],
            "font_size": 12,
        },
    )
    await call("save_file", {"file_path": str(out_dir / "BV-100.SLDDRW")})
    await call("export_pdf", {"file_path": str(out_dir / "BV-100.pdf")})

    await call(
        "generate_drawing_package",
        {
            "model_path": str(out_dir / "Body.SLDPRT"),
            "output_dir": str(out_dir),
            "title": "VISE BODY",
            "drawing_number": "BV-101",
            # The assembly drawing has the picture; this cell takes the section.
            "include_isometric": False,
            "notes": [
                "CAST, THEN MACHINE THE WAY, THE JAW SEAT AND THE NUT BORE.",
                f"{v.clamp_force / 1000:.0f} KN CLAMPING FORCE: SAFETY FACTOR "
                f"{check['factor_of_safety']} (FEA).",
            ],
        },
    )
    views = await call("analyze_drawing_views")
    top = _view(views, "top", "Drawing View2")
    await call(
        "create_section_view",
        {
            "view": top,
            "through_mm": [v.length / 2, v.axis, 0],
            "direction": "horizontal",
            "label": "A",
            "flip": True,  # looking from the front, so it reads like the front view
        },
    )
    await call(
        "move_drawing_view",
        {
            "view": "Section View A-A",
            "position_mm": _SECTION_AT,
            "break_alignment": True,
        },
    )
    await call(
        "add_hole_callout",
        {
            "view": top,
            "point_mm": [
                v.mount_x[1] + v.mount_counterbore / 2,
                v.lug_thickness,
                -v.mount_z,
            ],
            "offset_mm": 18,
        },
    )
    await call("save_file")
    await call("export_pdf", {"file_path": str(out_dir / "BV-101.pdf")})


async def build(vise: Vise, out_dir: Path, call: Any) -> dict[str, Any]:
    """Run the build's tool calls in order.

    Returns:
        dict[str, Any]: what the build measured: the ``body`` (mass), the
        ``clamp_check`` (stress, safety factor, jaw movement), the ``thread``
        (metal removed against the hand value), the ``assembly`` (mass and
        the travel sweep) and the ``files`` written.
    """
    made: dict[str, Any] = {}
    made["body"] = await _body(vise, out_dir, call)
    made["clamp_check"] = await _clamp_check(vise, call)
    await _sliding_jaw(vise, out_dir, call)
    await _jaw_plate(vise, out_dir, call)
    made["thread"] = await _lead_screw(vise, out_dir, call)
    await _handle(vise, out_dir, call)
    await _knob(vise, out_dir, call)
    await _pin(vise, out_dir, call)
    await _jaw_screw(vise, out_dir, call)
    made["assembly"] = await _assembly(vise, out_dir, call)
    await _drawings(vise, out_dir, call, made)
    made["files"] = sorted(
        p.name for p in out_dir.iterdir() if not p.name.startswith("~$")
    )
    return made


def _parse(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--calls-json", type=Path, default=None)
    return parser.parse_args(argv)


async def _run(args: argparse.Namespace) -> tuple[dict[str, Any], list[dict]]:
    from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter

    adapter: Any = PyWin32Adapter({})
    await adapter.connect()
    try:
        call = Session(await _tools(adapter))
        made = await build(Vise(), args.out_dir, call)
        return made, call.calls
    finally:
        await adapter.disconnect()


def main(argv: list[str] | None = None) -> int:
    """Build the bench vise and report what was measured."""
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
    print(json.dumps(made, indent=2))
    return 0


if __name__ == "__main__":
    sys.exit(main())
