# Proposal

## Why

The only sheet metal tool today is `export_flat_pattern`, which needs a
sheet metal part that the server cannot build. An agent cannot start a
sheet metal part, add flanges or hems, read its gauge (thickness, bend
radius, K-factor), or flatten it to check the blank. Sheet metal is a large
share of real parts and of the add-in product this fork aims at.

No GitHub issue; this is the first slice of sheet metal in this fork.
A feasibility spike (`spikes/sheet_metal/spike_sheet_metal.py`, SOLIDWORKS
2025, late binding) showed that a base flange, parameter reads and
flatten/fold work; edge flange, hem and convert-to-sheet-metal did not build
on the first attempt and are probed first (design.md, D5).

## What Changes

New MCP tools, all on the active part, units in mm and degrees:

- `create_base_flange`: base flange from a named sketch (closed profile →
  flat plate; open profile → bent profile extruded to a depth), with
  thickness, bend radius, K-factor and flip-thickness options. Returns the
  feature name plus the Sheet-Metal parameters it produced.
- `get_sheet_metal_parameters`: read-only; thickness, default bend radius,
  bend-allowance type and K-factor (or allowance/deduction value), whether
  the part is flattened, and the bend count. Errors clearly on a part with
  no sheet metal.
- `set_sheet_metal_flat`: flatten or fold the part (toggles the
  Flat-Pattern feature), returns the new state; idempotent.
- `add_edge_flange`: flange on one or more linear edges (edge points in mm,
  as `select_face_edges` / `list_faces` produce), with length, angle,
  length-measured-from and position options; optional bend radius override.
- `add_hem`: hem on linear edges with type (open, closed, tear drop,
  rolled), inside/outside, length and gap.

Edge flange and hem ship as `experimental` until their live tests pass.

Adapter methods for each tool on every layer (base, circuit breaker,
connection pool, mock, real). The usage skill gains a sheet metal section.

Out of this slice (later proposals): convert solid to sheet metal, sketched
bend, tab (base flange merged onto an existing body), miter flange, jog,
unfold/fold of individual bends, corner relief, gauge tables, cut lists.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/sheet-metal`: creating and inspecting sheet metal parts: base
  flange, edge flange, hem, reading sheet metal parameters, flatten/fold.

### Modified Capabilities
- `agents/usage-skill`: the skill covers building a sheet metal part with
  these tools and checking it with `get_sheet_metal_parameters` and
  `export_flat_pattern`.

## Impact

- **Touches COM/adapter code**: new methods on the base adapter interface,
  circuit-breaker and connection-pool wrappers, mock adapter, and a new real
  adapter mixin `adapters/solidworks/sheet_metal.py`. New COM members:
  `IFeatureManager.CreateDefinition`/`CreateFeature`
  (`IBaseFlangeFeatureData`, `IEdgeFlangeFeatureData`),
  `IFeatureManager.CreateCustomBendAllowance`,
  `IFeatureManager.InsertSheetMetalHem2`, `ISheetMetalFeatureData` reads,
  `IFeature.GetDefinition`, Flat-Pattern suppress/unsuppress,
  `IModelDoc2.GetBendState`. All on the connect thread via
  `_handle_com_operation`, late bound and method-flagged. Spike finding:
  `ICustomBendAllowance` arguments reject Python `None` (type mismatch) and
  need a VT_DISPATCH null or a real object, the same family as pitfall #11.
- Tool module: new `tools/sheet_metal.py`, registered like the others;
  `support_levels.py`, `tool_hints.py`.
- Docs: new `docs/user-guide/tool-catalog/sheet-metal.md`,
  `docs/planning/solidworks-api-coverage.md` rows,
  `docs/agents/com-api-pitfalls.md` (spike findings).
- Skill: `skills/solidworks-mcp/SKILL.md`.
- Tests beside each module, mock tests, `tests/live/test_live_sw_sheet_metal.py`.
- No new dependencies.
