# Design

Spike evidence: `spikes/weldments/probe_benchmark_frame.py`,
`probe_leg_trim.py`, `probe_trim_bisect.py`, `probe_plane_cut.py`,
`probe_butt_corners.py` (SOLIDWORKS 2025, 2026-11-13). The test frame is
the weldment sample benchmark's (Q2-Q5): a 1700 × 1000 mm base with an R500
semicircle at y = 0, the same outline pulled in 123.43 mm (700 tan 10°) at
y = 700, and four slanted legs, in the WLDM-EX1 profile (60 × 90, 10 mm
wall, R5 outer corners), in 1060 Alloy.

## D1. 3D arcs

`ISketchManager.Create3PointArc(x1, y1, z1, x2, y2, z2, x3, y3, z3)`
(start, end, a point on the arc, metres) works in an open 3D sketch with
`AddToDB` on, in any plane. It returns the segment (`Arc1`). The benchmark's
semicircles came out 1570.80 and 1183.03 mm long, centred at (1700, 0,
-500) and (1700, 700, -500), as computed. The three points must not lie on
one line; the arc's plane is the one they span. With the arcs drawn, the
whole sketch measures 13924.58 mm, the benchmark's Q2 answer.

`add_3d_arc` takes `start_mm`, `through_mm` and `end_mm`. It refuses
coincident or collinear points before SOLIDWORKS sees them.

## D2. Butt corners and profile alignment

**Butt.** `CornerTreatmentType` 2 and 3 do build butt corners, at
creation: on a 500 × 300 rectangle in 2 × 2 × 0.25 tube, each member runs
-25.4..474.6 or 25.4..525.4, so one member runs through each corner and the
other stops at its face. Design D3 of `add-weldments` said the opposite. The
probe that found that likely compared volumes, which a butt pair keeps
(area × centre-line length). On a closed rectangle both values give the
same pinwheel. `corner_treatment` gains `butt1` (2) and `butt2` (3). The
benchmark's End Butt1 frame (Q3) weighs 77001.15 g, against 77001.07 by hand.

**Alignment.** `IStructuralMemberGroup.AlignmentVector` takes a sketch
segment. `AlignAxis` picks which profile axis follows it: 1 = the
horizontal axis (the default, and what SOLIDWORKS reads back unset), 2 =
the vertical axis. With the WLDM-EX1 legs aligned to segment #1 (the base
line along x):
- `AlignAxis` 2 put the 90 mm side along x (box extents 88.68 / 61.46);
- `AlignAxis` 1 put the 60 mm side along x.

Q5's accepted answer needs `AlignAxis` 2. Groups gain `align_with_segment`
and `align_axis` (`horizontal` / `vertical`). `get_structural_member`
reads both back (the segment by name).

## D3. Trim/Extend findings, and the plane trim

`InsertWeldmentTrimFeature2`, re-probed on the frame and on small cases:
- **End trim (0)** changed no body in any case tried, across features or
  against a face, with every option value from 0 to 128. The phase 2 live
  test passed only because its bar was a later group of the same member
  feature, which trims itself against the earlier groups.
- **Butt (2, 3) and miter (1)** work on two members whose ends meet
  (separate features, oblique, either profile). In the benchmark frame they
  did nothing to the legs, or extended a leg far past the rails.

So `end_trim` is refused with a pointer to `trim_members_to_plane`. The
corner types stay for two-member corners.

**Plane trim.** A reference plane through a point, perpendicular to a
direction: draw a line along the direction in a 3D sketch, then
`InsertRefPlane(2, 0, 4, 0, 0, 0)` with the line selected under mark 0 and
its start point under mark 1. The constraints are perpendicular and
coincident. Select the plane, then call
`IFeatureManager.InsertCutSurface(flip, 0, True, False, bodies, error)`
with the bodies as a `VARIANT(VT_ARRAY | VT_DISPATCH)`. This cuts only
those bodies. With `flip` false, the side the line points toward is kept.

On the benchmark frame, the four legs cut at y = 45 (keep above) and y = 655
(keep below):
- the corner legs come out at 4376.83 g, and the legs at x = 1700 at
  4312.31 g;
- the part weighs 94379.41 g, Q4's answer b) 94379.

The helper sketch line is left in the part, hidden.

`trim_members_to_plane` takes the members by face points and the plane
either as a flat face (`face_point_mm`: the plane of the face, keeping the
side the face looks toward, away from its own body) or as `point_mm` +
`normal`. A member the plane misses is an error, because nothing would
change.

## D4. The N-member miter

Classic weldments set a corner's trim order only in the UI (Hint 2): the
API has `ICornerMember.TrimOrder` for Structure System only. The geometry
SOLIDWORKS makes at trim order 1 is that each member is bounded by the
plane bisecting it with every other member at the corner. The plane runs
through the corner point P with normal u_i − u_j, where u is the unit
direction from P along the member, and keeps the u_i side.

A plane can only remove material, so each member's end is first
lengthened past P:
- the end face is the flat face of its body nearest P whose normal runs
  along the member;
- `IFeatureManager.InsertMoveFace3(0, False, 0, d, None, None, 0, d)` moves
  it with the face selected under mark 1 (mark 0 builds nothing);
- the extension d is the distance from the face to P plus twice the
  body's largest dimension across the member. This always passes every
  bisector plane, because the extra length beyond them is cut off.

Then each bisector plane cuts that member alone (D3). On the benchmark frame
the front-left leg, already cut at y = 45, extended 100 mm and cut by its
bisectors with the two top rails, weighs 4602.03 g. Q5's accepted answer
is 4602.12 g, and a numerical integration of the same geometry gives the
same. The 0.09 g difference matches every other member: SOLIDWORKS
measures this profile 0.002 % under the hand area.

`miter_corner` takes `sketch_name` and two or more `segments` that share an
end point (the corner). Each member's direction runs from the corner to
its segment's far end; for an arc it is the tangent at the corner. Its
body is the one whose faces lie nearest the segment's midpoint. Members
whose corner treatment already butted them short are extended like the
rest.

## D5. One body's mass

`IModelDocExtension.CreateMassProperty2()`, then `SelectedItems` = the
bodies (`VARIANT(VT_ARRAY | VT_DISPATCH)`) and `Recalculate()`. `Mass`,
`Volume` and `CenterOfMass` are then those bodies' values in SI units. The
front-left leg read 4376.826 g. Without `Recalculate()` they stay the
whole part's.

`get_body_mass_properties` takes `body_points_mm` (a point on a face of
each body). With none it lists every solid body. Each body returns mass,
volume and centre of mass, plus the total of those chosen.

## D6. Sketch lengths

`ISketch.GetSketchSegments()`, then each segment's `GetLength()` (metres),
`GetType()` (0 line, 1 arc, 2 ellipse, 3 spline, …), `ConstructionGeometry`
and `GetName()`. `get_sketch_lengths` returns every segment and two
totals: all segments, and without construction geometry. Tools > Measure
counts whatever is selected.

## D7. Server restarts

The benchmark run found that the MCP server process in the host was older than
the weldment tools, so none were listed. That is not a code change. The
skill says new tools appear only after the host restarts the server.
