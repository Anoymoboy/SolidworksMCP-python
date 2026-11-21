"""Every surfacing adapter method with a full positional argument list."""

from __future__ import annotations

SURFACING_CALLS: dict[str, tuple] = {
    "create_extruded_surface": ("Sketch1", 50.0, "blind", False, 10.0, True),
    "create_revolved_surface": ("Sketch1", 180.0, True, False),
    "create_planar_surface": (None, [[0, 0, 0]]),
    "create_swept_surface": ("Sketch2", "Sketch1"),
    "create_lofted_surface": (["Sketch1", "Sketch2"], ["Sketch3"], False),
    "create_boundary_surface": (["3DSketch1", "3DSketch2"], ["3DSketch3"]),
    "create_curve_through_points": ([[0, 0, 0], [1, 2, 3]], False),
    "create_projected_curve": ("Sketch1", "Sketch2", None, False),
    "create_composite_curve": (["3DSketch1"], [[0, 0, 0]]),
    "create_helix": (
        "Sketch1",
        "height_and_pitch",
        50.0,
        10.0,
        None,
        True,
        False,
        90.0,
    ),
    "list_surface_bodies": (),
    "knit_surfaces": (["A", "B"], True, False, 0.01),
    "create_filled_surface": ([[0, 0, 0]],),
    "thicken_surface": ("A", 2.0, "both", False, True),
    "trim_surface": ([[0, 0, 0]], "Right Plane", None, False),
    "untrim_surface": ([0, 0, 0], "external", 50.0, False),
    "extend_surface": (10.0, [[0, 0, 0]], None, "linear"),
    "offset_surface": ([[0, 0, 0]], 5.0, True),
    "move_face": ([[0, 0, 0]], "rotate", None, None, [0, 0, 0], [0, 0, 10]),
    "delete_face": ([[0, 0, 0]], "delete_and_patch"),
    "add_surface_fillet": (5.0, None, [[0, 0, 0]], [[1, 1, 1]], [2, 2, 2]),
    "cut_with_surface": ("Surface-Extrude1", True),
}
