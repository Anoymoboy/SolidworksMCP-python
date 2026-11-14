# Findings from the sheet metal benchmark run (2026-11-11, SW 2025)

The full 15-question sheet metal benchmark was solved through the MCP server
(14/15 correct). Where no tool existed, standalone COM scripts did the work;
they are in `spikes/sheet_metal/benchmark/`. This file records what those runs
proved, so the open phases start from facts instead of fresh probes.

## Answers the phases were going to probe for

| Phase | Finding (proved by an benchmark answer) |
|---|---|
| 2 closed corner | Select the flange **end faces** (`IEntity.Select4`), then `IModelDoc2.InsertSheetMetalClosedCorner()`; edit through `IClosedCornerFeatureData` (`CornerType` 1 butt / 2 overlap / 3 underlap, `GapDistance`, `OverlapUnderlapRatio`, `OpenBendRegion`). Underlap of the *side* flanges' end faces = front/rear overlap the sides. Does **not** build on a mitred one-feature edge flange; needs separate flanges. Confirmed: A2001 365.48 g, and A5002 flat extent matched 488.96 to 0.01 mm only with the closed corner in the part. |
| 4 convert to sheet metal | `InsertConvertToSheetMetal2` builds with the fixed face at **Mark 0**, bend edges at **Mark 1**, and **no rip edges selected** (SW collects them; selecting rips at any mark makes it fail). It returns **False even when it builds**: check the body. `ReverseThickDir=True` put the sheet outside on B_2. The benchmark's rip corners are **open butt (OverlapType 0)** even though the question lists an overlap ratio: B2001 area 271.44 matched only with 0; overlap gave 275.20 (and B1001 mass 2.15 instead of 2.12 lb). |
| 5 forming tools | `IFeatureManager.InsertFormToolFeature(path, flip, rotRad, "", False, True, True, True, False)` after selecting the target face **at the tool's centre point** (`SelectByID2` FACE). Path can be the `.SLDFTP` anywhere; no Design Library copy needed. Rotation 90° turned the louver across the part. Repeating the call at offsets reproduces a linear pattern (D2001 CoM matched). |
| 6 hem width | Hem profile = one sketch line with one relation (type 32, the line on the model edge). Moving its endpoints fails while that relation exists; deleting it and moving them makes the hem fail to rebuild, and re-adding collinear by `SelectByID2` of the edge failed. Workaround used for B3001: per-length scaling of the full hem's volume (2.20 lb, accepted). **Solved in phase 6** (2026-11-14): a split line on the edge's end face at each inset, then the hem on the middle edge; Q6 138.129 g (pitfall #49). |

## Gauge tables (phase 1 follow-up)

- `.xls` gauge tables are read through Microsoft Excel. With Excel's licence
  expired, SW lists the gauge names but not the bend values: the part's K becomes
  -1 and the body disappears. Fallback that worked: read the table with `xlrd`,
  set thickness/radius on Base-Flange1 and the bend allowance with
  `set_sheet_metal_bend_parameters` (C2001 27.80 lb accepted).
- Applying a gauge table to an **existing** part goes through
  `IBaseFlangeFeatureData` (`UseGaugeTable`, `GaugeTablePath`,
  `ThicknessTableName`, `TableRadius`), not `ISheetMetalFeatureData`.
- Per-bend radius (C3001): `IEdgeFlangeFeatureData.UseDefaultBendRadius=False`,
  `BendRadius`, `UseDefaultBendAllowance=False` + custom allowance on the flange.

## Faults in shipped tools

1. `add_edge_flange` with `one_feature: true` ignores `length_reference`
   (measures from the inner face); single flanges measure from the outer face.
2. `add_edge_flange` with several edges that fails part-way leaves the flanges
   it did build (no clean-up), and reports an error.
3. `add_edge_flange` with `angle_deg` != 90 reports "Property `OffsetDistance`
   can not be set" though the flange is built (wrong length).
4. A script (or a tool) that calls `AccessSelections` and then raises leaves the
   model rolled back: 0 bodies, `rebuild_model` says clean, mass properties
   fail. `FeatureManager.EditRollback(1, "")` recovers it. Every
   `AccessSelections` needs a `finally: ReleaseSelectionAccess()`.
5. `calculate_mass_properties` with no bodies says only "Failed to get mass
   properties"; it should say the part has no solid body (rolled back or failed).
6. Tools act on the *active* document; the user switching windows mid-task
   redirected one call. A `document` argument (title) on modelling tools would
   prevent it.

## Tools the benchmark needed that do not exist yet

| Tool | Benchmark use | Notes |
|---|---|---|
| `add_closed_corner` | A2001-A7004 | faces by flange, type, gap, ratio, open bend region |
| `edit_flange_profile` | A4001-A7004 | trim/offset an edge flange (start/end offsets), set length, reshape (polygon), custom relief type/size |
| `add_edge_flange` `position` fix + `start_offset_mm`/`end_offset_mm` | A4001 | `material_outside` was the setting that matched the benchmark |
| `convert_to_sheet_metal` | B1001-B3001 | fixed face, bend edges, gap, relief, `corner_type` default open butt, keep body |
| `insert_forming_tool` (+ `pattern_forming_tool`) | D1001, D2001 | path, face point, rotation |
| `apply_gauge_table` (existing part) | C2001 | with the Excel-free fallback above |
| `set_bend_radius` (per flange/bend) | C3001 | radius + allowance from the table |
| `check_flat_pattern` | A7004 | flat extents per axis and self-overlap of the flat outline |
| `rollback_to_end` / auto-recovery | all | see fault 4 |

## Benchmark method (for any benchmark-style run)

- The segment builds **one cumulative part**; only A/B/C change per question.
- Multiple-choice answers are a free check: a measured value that is not exactly
  a choice means the model is wrong; find the cause before moving on (it fixed
  A4001/A5002 and B1001/B2001 here).
- X of the A5002 flat strip is linear in A+B+C, so A7004's answer (same sum)
  had to come from something non-linear; that question was the one missed.
