## Why

Fifteen tools have read `not_supported` ("Not available yet") since the first
release, and none of them can be made real: SolidWorks exposes no macro
recorder to automation, the macro "analysis" and "optimisation" tools had no
defined behaviour, `execute_workflow` and `optimize_performance` duplicated
what a client does by calling tools in order or setting preferences, the
template extract/apply tools had no API route beyond what `create_template`
and the document tools already do, and `tutorial_simple_hole` duplicated
`sketch_tutorial_simple_hole` while its cut step failed on real SolidWorks.
Listing them costs every client context and suggests abilities the server
does not have.

## What Changes

- **BREAKING** Remove `automation_start_macro_recording`,
  `automation_stop_macro_recording`, `start_macro_recording`,
  `stop_macro_recording`, `analyze_macro`, `batch_execute_macros`,
  `create_macro_library`, `optimize_macro`, `execute_workflow`,
  `optimize_performance`, `extract_template`, `apply_template`,
  `batch_apply_template`, `save_to_template_library` and
  `tutorial_simple_hole` (367 -> 352 tools).
- Remove their input schemas, support-level and hint entries, tests and
  catalog sections; the coverage map lists macro recording as having no API
  route.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `tools/support-levels`: a planned tool that SolidWorks cannot back is
  removed rather than kept as a placeholder.

## Impact

- `src/solidworks_mcp/tools/`: automation, macro_recording,
  template_management, sketching, support_levels, tool_hints.
- Tests beside those modules and the integration tool lists.
- Tool catalog, tools overview, README, docs index, coverage map.
- Clients that called the retired names get "unknown tool"; each only ever
  returned `not_supported`.
