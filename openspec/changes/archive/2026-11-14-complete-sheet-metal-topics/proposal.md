# Proposal

## Why

The sheet metal benchmark covers 18 topics. Through the MCP tools today, 5 are fully
covered (linear edge flange, miter flange, K-factor, flatten, cut list
properties) and 3 partly (hem, hem improvements, bending calculation options).
The other 10 have no tool at all, so an benchmark question that needs one cannot be
answered through the server:

| Topic | Gap today |
|---|---|
| Bend Allowance, Bend Deduction | only a K-factor can be set |
| Gauge Tables | no way to pick a gauge table or gauge |
| Bending calculation options | the type can be read, not set; no bend table |
| Closed Corner | no tool |
| Jog | no tool |
| Sketched Bend | no tool |
| Curved Edge Flange | `add_edge_flange` rejects curved edges |
| Unfold and Fold | only the whole-part flatten toggle |
| Convert to Sheet Metal | no tool; an earlier probe of `InsertConvertToSheetMetal2` returned False |
| Forming Tool | no tool |
| Hem (width) / Hem Improvements | always the full edge; no inset, no mitre gap between hems |

## What changes

- **Bend calculation.** `create_base_flange` takes a `bend_calculation`
  (`k_factor`, `bend_allowance`, `bend_deduction`, `bend_table`) with its value
  or table path, and an optional gauge table and gauge. A new
  `set_sheet_metal_bend_parameters` changes them on an existing part's
  Sheet-Metal feature. `get_sheet_metal_parameters` reads all of them back,
  including the gauge table's available gauges.
- **New feature tools:** `add_closed_corner`, `add_jog`, `add_sketched_bend`,
  `add_unfold`, `add_fold`, `convert_to_sheet_metal`, `insert_forming_tool`.
- **Tools the sheet metal benchmark run (2026-11-11) also needed**, done there by
  standalone scripts (see `benchmark-findings.md`): `edit_flange_profile` (start/end
  offsets, length, polygon profile, custom relief), `start_offset_mm` /
  `end_offset_mm` on `add_edge_flange`, `set_bend_radius` for one flange,
  `apply_gauge_table` on an existing part (with a route that works without
  Excel), `check_flat_pattern` (flat extents per axis, self-overlap) and
  `pattern_forming_tool`.
- **`add_edge_flange` on curved edges:** the profile plane is made normal to
  the edge at the picked point instead of the edge being rejected.
- **`add_hem`:** an optional inset at each end of the edge ("Edit hem width")
  and a mitre gap where hems on adjacent edges meet. Hem width failed six API
  routes last time; this change tries the remaining ones with a stop rule and,
  if none builds, ships a documented trim-cut route that reproduces the inset
  hem's geometry.
- Every new tool goes through the existing adapter layers (real, base, circuit
  breaker, connection pool, mock), the tool error boundary, support levels,
  hints, docs, skill and progress files.

## Non-goals

- Fixing the faults the benchmark found in already-shipped tools (`add_edge_flange`
  `one_feature` length reference, partial builds left on failure, the
  `angle_deg` property error, unreleased `AccessSelections` in shipped code,
  the mass-properties message, a `document` argument) and a rollback-recovery
  tool: listed in `benchmark-findings.md`, handled as a separate change. New code in
  this change follows the rules those faults taught.

## Proof

Each topic is proved by a live test whose expected number comes from an
outside source: a sheet metal benchmark practice question with its answer key where the
user supplies one, otherwise a hand calculation written in the test (flat
lengths for BA/BD/K-factor, volumes for jog, corner and fold). A topic is
"covered" only when that test passes on SOLIDWORKS 2025.

## Impact

- `src/solidworks_mcp/adapters/solidworks/sheet_metal.py` (likely split: a new
  `sheet_metal_features.py` for the new feature builders, to keep modules
  small), `base.py`, `circuit_breaker.py`, `connection_pool.py`,
  `mock_adapter.py`, `tools/sheet_metal.py`, `support_levels.py`,
  `tool_hints.py`; docs catalog, coverage table, pitfalls, skill, progress.
- Existing callers are unchanged: every new argument is optional and defaults
  to today's behaviour.
- Delivered in phases, one PR each, so each phase is demoed and merged before
  the next starts (see `tasks.md`).
