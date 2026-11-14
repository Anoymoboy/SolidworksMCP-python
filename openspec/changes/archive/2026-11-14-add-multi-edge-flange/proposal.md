# Proposal

## Why

A sheet metal benchmark part (a 180 × 100 × 50 mm channel, 1.2 mm 1060 Alloy, whose
ends are closed by 15 mm flanges with a 0.50 mm gap and "Trim side bends")
could not be built through the tools.

- `add_edge_flange` makes one feature per edge, so the web and flange end
  flanges overlapped in a 12.8 × 12.8 mm square at each corner, and it could
  not set the corner gap or "Trim side bends".
- With every edge in one edge flange feature the corners mitre, but the mitre
  extends the flanges over the channel's bends: the part weighed 126.66 g
  against the answer key's 125.60 ± 0.50 g.
- The intended feature is a Miter Flange, one profile run along the end's whole
  edge chain, bends included. It gives exactly 125.60 g, and no tool made one.

## What changes

- `add_edge_flange` gains `one_feature` (default `false`, today's behaviour):
  every edge goes into one Edge-Flange feature, one profile sketch per edge.
  `gap_mm` sets `IEdgeFlangeFeatureData.GapDistance`; `trim_side_bends` sets
  `UsePositionTrimSideBends`. Both keep SOLIDWORKS' default when omitted.
- A new tool, `add_miter_flange`: a point on each edge of a chain (bend arcs
  included) and a profile line from an end of the first edge. The adapter makes
  a plane perpendicular to that edge through its end vertex, sketches the
  profile on it, and calls `InsertSheetMetalMiterFlange` with `gap_mm` (rip gap,
  default 0.1), `trim_side_bends`, `position` and an optional `bend_radius_mm`.
  A failed build deletes the plane and sketch it made.
- `add_hem` sent the wrong `swHemPositionTypes_e` values (1 for inside, 2 for
  outside; SOLIDWORKS uses 0 and 1), so every hem was built outside, its fold
  beyond the edge, and outside built nothing. Fixed; Q6 (two 10 mm open hems)
  now weighs 138.41 g against the key's 138.13 ± 0.50 g. A hem narrower than
  its edge (the key's 2 mm inset) is still not possible through the API.
- Base, circuit breaker, connection pool and mock adapters pass both through;
  the docs catalog, the skill and the tool descriptions say when to use which.

## Impact

- `src/solidworks_mcp/adapters/solidworks/sheet_metal.py`, `base.py`,
  `circuit_breaker.py`, `connection_pool.py`, `mock_adapter.py`,
  `tools/sheet_metal.py`, `support_levels.py`, `tool_hints.py`; docs, skill and
  progress files.
- No change for existing callers: every new `add_edge_flange` argument is
  optional and the default builds one feature per edge as before.
