# Proposal

## Why

A sheet metal benchmark part (a 180 × 100 × 50 mm channel whose ends are closed by
three 15 mm flanges with mitred corners and a 0.50 mm gap) could not be built.
`add_edge_flange` makes one feature per edge, so the web and flange end
flanges overlap in a 12.8 × 12.8 mm square at each corner. SOLIDWORKS mitres
the corners only when every edge is in one edge flange feature. The tool also
cannot set the corner gap or "Trim side bends", both of which the benchmark gives.

## What changes

- `add_edge_flange` gains `one_feature` (default `false`, today's behaviour):
  every edge goes into one Edge-Flange feature, one profile sketch per edge.
- `gap_mm` sets `IEdgeFlangeFeatureData.GapDistance`; `trim_side_bends` sets
  `UsePositionTrimSideBends`. Both keep SOLIDWORKS' default when omitted.
- The base, circuit breaker, connection pool and mock adapters pass the new
  arguments through; the docs catalog and the skill explain when to use them.

## Impact

- `src/solidworks_mcp/adapters/solidworks/sheet_metal.py`, `base.py`,
  `circuit_breaker.py`, `connection_pool.py`, `mock_adapter.py`,
  `tools/sheet_metal.py`; docs and skill.
- No change for existing callers: every new argument is optional and the
  default builds one feature per edge as before.
