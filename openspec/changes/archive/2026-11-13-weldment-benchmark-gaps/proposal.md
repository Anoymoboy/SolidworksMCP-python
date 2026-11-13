# Proposal

## Why

The weldment sample benchmark (five questions, all answered correctly on
2026-11-13) could not be built with the weldment tools. Q2 to Q5 were
worked out by hand instead. The gaps the benchmark exposed:

| Benchmark need | Gap |
|---|---|
| Q2: a 3D sketch with semicircles | `add_3d_line` only; no 3D arc |
| Q2: Tools > Measure, total sketch length | no tool reads a sketch's segment lengths |
| Q3: "End Butt1" corner treatment | `add_structural_member` offers `miter` and `none` only (design D3 said the member feature ignores butt; it does not) |
| Q4: "vertical axis of the profile aligned with segment #1" | no profile alignment, only rotation |
| Q4: legs "trimmed cleanly" to the rails | `trim_extend_members` end trim does nothing on members of another feature, or against a face (re-probed: the phase 2 test passed on the member feature's own trimming) |
| Q5: three members in one mitred corner | no route: corner trim order is not in the classic API (Hint 2: give all groups trim order 1) |
| Q5: "select only this segment and measure its mass" | mass of the whole part only |

The user also supplied the benchmark's hints (`weldment benchmark\tips and hits.pdf`):
- Hint 1: build 3D sketches from views and planes, because angle dimensions
  in a 3D sketch do not stay flat to the Front and Right planes.
- Hint 2: a three-member miter needs all groups at trim order 1.

## What Changes

New tools (mm and degrees):
- `add_3d_arc`: a circular arc in the open 3D sketch through a start, a
  point on the arc and an end. Returns the segment name (`Arc1`), length,
  centre and radius.
- `get_sketch_lengths`: a sketch's segments (name, type, length,
  construction) and the total length, as Tools > Measure reports it.
- `trim_members_to_plane`: cut chosen member bodies flat at a plane,
  either a flat member face (the side that face looks toward is kept) or a
  point and a normal. It is the clean trim the benchmark asks for, done as a
  Cut With Surface scoped to those bodies.
- `miter_corner`: join two or more members meeting at a sketch point in
  one mitred corner. Each member's end is extended past the corner (Move
  Face) and cut by the plane bisecting it with every other member. This
  gives the Hint 2 result (all groups at trim order 1).
- `get_body_mass_properties`: the mass, volume and centre of mass of chosen
  bodies (by a point on each), or of every body, with their total
  (`IMassProperty2.SelectedItems`).

Changed tools:
- `add_structural_member`, `edit_structural_member`: `corner_treatment`
  gains `butt1` and `butt2`. Each group gains `align_with_segment` (a
  segment name) and `align_axis` (`horizontal` or `vertical`).
  `get_structural_member` reads the alignment back.
- `trim_extend_members`: `end_trim` is refused, with a pointer to
  `trim_members_to_plane`, because it never changed a member through the
  API. The phase 2 live test is corrected to build the bar in its own
  feature.

Docs and skill:
- The skill gains an benchmark-style section:
  - frames with arcs;
  - build 3D sketches from views and planes (Hint 1); computing points from
    projected angles;
  - clean trims, three-member miters, the mass of one body;
  - the volume identities used to check answers: a miter, a butt pair and
    an arc each keep area × centre-line length.
- Pitfall #45 records the Trim/Extend, alignment, butt and Move Face
  findings.

## Impact

- `adapters/solidworks/weldments.py`: alignment, butt and arc changes.
- New mixin `adapters/solidworks/weldment_corners.py`: plane trim, corner
  miter, body mass and sketch lengths.
- Base, circuit breaker, pool, mock, `tools/weldments.py`, error
  classifier, support levels, hints, catalog, coverage and skill.
- Tests: unit tests (new modules at 100%), live tests, and an end-to-end
  live test of the sample benchmark's Q1-Q5 built only with tools.
