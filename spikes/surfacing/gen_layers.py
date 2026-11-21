"""Generate the base / circuit-breaker / pool methods for surfacing tools.

Run once per phase with the phase's METHODS; it inserts each block before
``    async def add_unfold(`` in the three adapter layer files.

    python spikes/surfacing/gen_layers.py 1
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2] / "src" / "solidworks_mcp" / "adapters"

# name: (params [(name, annotation, default or None)], summary, returns)
PHASE1 = {
    "create_extruded_surface": (
        [
            ("sketch_name", "str", None),
            ("depth_mm", "float", None),
            ("end_condition", "str", '"blind"'),
            ("reverse", "bool", "False"),
            ("depth2_mm", "float | None", "None"),
            ("cap_ends", "bool", "False"),
        ],
        "Extrude a sketch (open or closed) as a surface.",
    ),
    "create_revolved_surface": (
        [
            ("sketch_name", "str", None),
            ("angle_deg", "float", "360.0"),
            ("reverse", "bool", "False"),
            ("mid_plane", "bool", "False"),
        ],
        "Revolve a sketch about its centerline as a surface.",
    ),
    "create_planar_surface": (
        [
            ("sketch_name", "str | None", "None"),
            ("edge_points_mm", "list[list[float]] | None", "None"),
        ],
        "Fill a closed sketch, or a closed flat loop of edges, with a planar surface.",
    ),
    "create_swept_surface": (
        [("profile", "str", None), ("path", "str", None)],
        "Sweep a profile sketch along a path as a surface.",
    ),
    "create_lofted_surface": (
        [
            ("profiles", "list[str]", None),
            ("guide_curves", "list[str] | None", "None"),
            ("closed", "bool", "False"),
        ],
        "Loft a surface through two or more profiles, in order.",
    ),
    "create_boundary_surface": (
        [
            ("direction1", "list[str]", None),
            ("direction2", "list[str] | None", "None"),
        ],
        "Build a boundary surface between curves in one or two directions.",
    ),
    "create_curve_through_points": (
        [("points_mm", "list[list[float]]", None), ("closed", "bool", "False")],
        "Build a Curve Through XYZ Points.",
    ),
    "create_projected_curve": (
        [
            ("sketch_name", "str", None),
            ("onto_sketch", "str | None", "None"),
            ("face_points_mm", "list[list[float]] | None", "None"),
            ("reverse", "bool", "False"),
        ],
        "Project a sketch onto another sketch, or onto faces picked by points.",
    ),
    "create_composite_curve": (
        [
            ("sketch_names", "list[str] | None", "None"),
            ("edge_points_mm", "list[list[float]] | None", "None"),
        ],
        "Join connected sketch segments and edges into one composite curve.",
    ),
    "create_helix": (
        [
            ("sketch_name", "str", None),
            ("defined_by", "str", '"pitch_and_revolutions"'),
            ("height_mm", "float | None", "None"),
            ("pitch_mm", "float | None", "None"),
            ("revolutions", "float | None", "None"),
            ("clockwise", "bool", "False"),
            ("reverse", "bool", "False"),
            ("start_angle_deg", "float", "0.0"),
        ],
        "Build a helix on a sketch that holds one circle.",
    ),
    "list_surface_bodies": ([], "List the active part's surface bodies."),
}

RETURNS = (
    "AdapterResult[dict[str, Any]]: ``feature``, ``feature_type``,\n"
    "            ``new_surface_bodies``, ``surface_bodies`` and ``solid_bodies``."
)
LIST_RETURNS = (
    "AdapterResult[dict[str, Any]]: ``surface_bodies`` (``name``,\n"
    "            ``face_count``, ``area_mm2``, ``edge_count``,\n"
    "            ``open_edge_count``, ``closed``), ``count``,\n"
    "            ``total_area_mm2`` and ``solid_bodies``."
)

PHASE2 = {
    "knit_surfaces": (
        [
            ("surface_names", "list[str]", None),
            ("create_solid", "bool", "False"),
            ("merge_entities", "bool", "True"),
            ("gap_tolerance_mm", "float", "0.0025"),
        ],
        "Knit surface bodies into one, or into a solid when they close a volume.",
    ),
    "create_filled_surface": (
        [("edge_points_mm", "list[list[float]]", None)],
        "Patch a closed loop of edges with a filled surface.",
    ),
    "thicken_surface": (
        [
            ("surface_name", "str", None),
            ("thickness_mm", "float", None),
            ("side", "str", '"side1"'),
            ("fill_volume", "bool", "False"),
            ("merge_result", "bool", "True"),
        ],
        "Thicken a surface body into a solid, or fill a closed one's volume.",
    ),
    "trim_surface": (
        [
            ("pieces_mm", "list[list[float]]", None),
            ("trim_tool", "str | None", "None"),
            ("mutual_surfaces", "list[str] | None", "None"),
            ("keep_pieces", "bool", "True"),
        ],
        "Trim surfaces with a tool, or against each other, keeping or removing picked pieces.",
    ),
    "untrim_surface": (
        [
            ("face_point_mm", "list[float]", None),
            ("edges", "str", '"all"'),
            ("distance_pct", "float", "0.0"),
            ("merge_result", "bool", "True"),
        ],
        "Untrim a surface face: close its holes and extend its outer edges.",
    ),
    "extend_surface": (
        [
            ("distance_mm", "float", None),
            ("edge_points_mm", "list[list[float]] | None", "None"),
            ("face_point_mm", "list[float] | None", "None"),
            ("extend_type", "str", '"same_surface"'),
        ],
        "Extend a surface's edges, or every edge of a face, by a distance.",
    ),
    "offset_surface": (
        [
            ("face_points_mm", "list[list[float]]", None),
            ("distance_mm", "float", None),
            ("reverse", "bool", "False"),
        ],
        "Offset faces into a new surface body.",
    ),
}

PHASES = {"1": PHASE1, "2": PHASE2}


def _sig(params: list[tuple[str, str, str | None]]) -> str:
    parts = ["self"]
    for name, ann, default in params:
        parts.append(f"{name}: {ann}" + ("" if default is None else f" = {default}"))
    return ",\n        ".join(parts)


def base_block(name: str, params, summary: str) -> str:
    args_doc = "".join(
        f"            {n} ({a}): see the ``{name}`` tool.\n" for n, a, _ in params
    )
    returns = LIST_RETURNS if name == "list_surface_bodies" else RETURNS
    args_section = f"\n        Args:\n{args_doc}" if params else ""
    return (
        f"    async def {name}(\n        {_sig(params)},\n    ) -> AdapterResult[dict[str, Any]]:\n"
        f'        """{summary}\n{args_section}\n        Returns:\n            {returns}\n        """\n'
        f"        return AdapterResult(\n            status=AdapterResultStatus.ERROR,\n"
        f'            error="{name} is not implemented by this adapter",\n        )\n\n'
    )


def cb_block(name: str, params, summary: str) -> str:
    call = ", ".join(n for n, _, _ in params)
    inputs = ", ".join(f'"{n}": {n}' for n, _, _ in params)
    return (
        f"    async def {name}(\n        {_sig(params)},\n    ) -> AdapterResult[dict[str, Any]]:\n"
        f'        """Run {name} through circuit breaker."""\n'
        f"        return await self._execute_with_circuit_breaker(\n"
        f'            "{name}",\n            lambda: self.adapter.{name}({call}),\n'
        f"            input_dict={{{inputs}}},\n        )\n\n"
    )


def pool_block(name: str, params, summary: str) -> str:
    call = ", ".join(n for n, _, _ in params)
    return (
        f"    async def {name}(\n        {_sig(params)},\n    ) -> AdapterResult[dict[str, Any]]:\n"
        f'        """Run {name} using pool."""\n'
        f"        return await self._execute_with_pool(\n"
        f'            "{name}",\n            lambda adapter: adapter.{name}({call}),\n        )\n\n'
    )


def main(phase: str) -> None:
    methods = PHASES[phase]
    anchor = "    async def add_unfold(\n"
    for file_name, maker in (
        ("base.py", base_block),
        ("circuit_breaker.py", cb_block),
        ("connection_pool.py", pool_block),
    ):
        path = ROOT / file_name
        text = path.read_text(encoding="utf-8")
        blocks = "".join(
            maker(name, params, summary)
            for name, (params, summary) in methods.items()
            if f"    async def {name}(" not in text
        )
        assert anchor in text, file_name
        text = text.replace(anchor, blocks + anchor, 1)
        path.write_text(text, encoding="utf-8")
        print(file_name, "ok")


if __name__ == "__main__":
    main(sys.argv[1])
