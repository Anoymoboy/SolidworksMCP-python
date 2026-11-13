# Tasks

Delivered in phases, one PR each. Each phase gets a live demo with the
user, then merges, before the next phase starts.

## 1. Frame basics (3D sketch, profiles, structural member, miter, gaps)

- [x] 1.1 Spike the core path and the options (`spikes/weldments/`); findings in design.md D1-D3
- [x] 1.2 Pure helpers in `adapters/solidworks/weldments.py` (no COM): profile-library walk for both layouts, input validation, mm→m, deg→rad, corner names, branch check; unit tests
- [x] 1.3 `base.py` defaults for `create_3d_sketch`, `add_3d_line`, `list_weldment_profiles`, `add_structural_member`; circuit breaker and pool pass-throughs; wrapper tests
- [x] 1.3m Mock adapter: 3D sketches with named lines, members, weldment cut list, the spec's errors; mock tests
- [x] 1.4 Real adapter mixin (D1-D3), method-flagged, through `_handle_com_operation`; fake-COM unit tests (success, branch → nothing built, unknown segment)
- [x] 1.5 `tools/weldments.py`, registration, support levels, hints, catalog page, coverage rows, pitfalls (butt corners ignored; AccessSelections null)
- [x] 1.6 Skill weldments section
- [x] 1.7 Live tests `tests/live/test_live_sw_weldments.py`, 8 passing on SW 2025 (frame lengths with miter, gaps, no corner treatment, branch error, unknown names, profile list, rotation); demoed 2026-11-13 and merged

## 2. Trim/Extend, end caps, gussets

- [x] 2.1 Probe `InsertWeldmentTrimFeature2` (end trim, butt 1/2, miter; planar face and body boundaries), `InsertEndCapFeature3`, `InsertGussetFeature3`
- [x] 2.2 `trim_extend_members`, `add_end_cap`, `add_gusset` through every layer, mock included; unit tests
- [x] 2.3 Tools, docs, skill, pitfall #42; live tests, 5 passing on SW 2025 (butt joint with and without a 2 mm gap, end trim through a post, end cap volume, triangular and polygonal gusset volumes, not-a-weldment error)
- [x] 2.4 Demoed 2026-11-13 (5 demos approved) and merged

## 3. Weldment part modification and corner modification

- [x] 3.1 Probe editing a member through `IStructuralMemberFeatureData` (profile path, size, groups) with `ModifyDefinition`; per-corner: corner management is Structural System only, so classic members use Trim/Extend (design.md D7)
- [x] 3.2 `get_structural_member` and `edit_structural_member` through every layer; unit tests
- [x] 3.3 Tools, docs, skill, pitfall #43; live tests, 3 passing on SW 2025 (3 x 3 tube 576.2 / 376.2 / 361.9 mm, group gaps and 45° rotation, rectangular tube, refused size and group)
- [x] 3.4 Demoed 2026-11-13 (3 demos approved; the demos caught a stray profile sketch, fixed) and merged

## 4. Custom profiles and advanced weldment parts

- [x] 4.1 Probe saving a profile sketch as `.sldlfp` into `<library>\<standard>\<type>\<size>.sldlfp` (one file per size, not configurations) and using it in `add_structural_member` (design.md D8)
- [x] 4.2 `create_weldment_profile` through every layer; unit tests
- [x] 4.3 Live tests, 2 passing on SW 2025: custom 40 x 20 x 3 tube (97200 mm³, "FLAT TUBE 40 X 20 X 3" folder, duplicate refused) and the advanced part (square tube frame, custom-profile legs, top plate: 9 bodies, legs folder 4 x 374.6 mm)
- [x] 4.4 Demoed 2026-11-13 (2 demos approved) and merged

## 5. Cut list folders and the drawing cut list

- [x] 5.1 Probe folder rename, `SetAutomaticCutList`, `UpdateCutList`, folder custom properties, `ExcludeFromCutList`, `IView.InsertWeldmentTable` (design.md D9, pitfall #44)
- [x] 5.2 `manage_cut_list`, `insert_weldment_cut_list` through every layer; unit tests
- [x] 5.3 Live tests, 2 passing on SW 2025: three folders (2 x 550.8, 2 x 350.8, 1 x 374.6), rename + FINISH + exclude, rename kept through a rebuild, refused duplicate and unknown folder; the drawing table's two rows without the excluded leg
- [x] 5.4 Demo and merge (2 demos approved 2026-11-13)

## 6. Close-out

- [x] 6.1 Benchmark-style end-to-end live test (no practice part supplied: `test_benchmark_style_table_frame`, a mitred table frame with legs and end caps in AISI 1020, 25.41 kg, cut list 2 x 550.8, 2 x 350.8, 4 x 374.6, 4 end caps; passing on SW 2025); archive the change and sync specs
