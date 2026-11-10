# Design

## Context

See proposal.md for why. The adapter layering is base → circuit breaker →
connection pool → mock / real (`adapters/solidworks/*` mixins). All COM work
runs on the connect thread through `_handle_com_operation` with settle
pauses, late bound and method-flagged (CLAUDE.md). The existing
`export_flat_pattern` (`adapters/solidworks/documentation.py`) already
detects sheet metal bodies with `IBody2.IsSheetMetal`.

Spike results (`spikes/sheet_metal/spike_sheet_metal.py`, SW 2025 Student,
2026-11-09):

| Step | Result |
|---|---|
| `InsertSheetMetalBaseFlange2` with `None` bend allowance | type mismatch (arg 10) |
| same with VT_DISPATCH null | returns `None`, no feature |
| `CreateDefinition(swFmBaseFlange=34)` + `Initialize(False, True, cba, False, 1, True, 0.5, 0, 0)` + set `Thickness`/`BendRadius` + `CreateFeature`, sketch pre-selected | **works** (`Base-Flange1`) |
| `ISheetMetalFeatureData` from the `SheetMetal` feature's `GetDefinition` | **works**: Thickness, BendRadius, KFactor, BendAllowanceType=2, custom bend allowance Type/KFactor |
| Unsuppress / suppress the `FlatPattern` feature | **works**; `GetBendState` reads 2 (flattened), then 1 after folding |
| `CreateDefinition(swFmEdgeFlange=37)` + set `Edges` | `GetEdgeCount()` stays 0, `CreateFeature` returns `None` |
| `InsertSheetMetalHem2` (edge pre-selected, null CBA) | returns `None` |
| `InsertConvertToSheetMetal2` on a block (fixed face selected) | `False` |
| Second probe of edge flange (`AddEdges`) and hem | hung (likely a modal dialog in SW); not concluded |

Task 1.1 probe (`spikes/sheet_metal/probe_edge_flange_hem.py`,
`probe_edge_flange_c.py`), same day:

| Step | Result |
|---|---|
| `CreateDefinition(37)` with the edge pre-selected, `AddEdges`, `Edge` | `GetEdgeCount()` stays 0; `AddEdges` returns error code 2; no feature |
| `InsertSketchForEdgeFlange` + `InsertSheetMetalEdgeFlange2` with the empty profile sketch | feature built, **volume unchanged** |
| same, profile drawn (`SketchUseEdge` + 3 lines), then `OffsetDistance` set via `ModifyDefinition` | **works**: 4800 → 6205 mm³, length exact |
| `InsertSheetMetalHem2` with a real bend allowance, `inside` | **works** (`Hem1`, +870 mm³ for a 6 mm closed hem) |
| same, `outside`, edge on the top or bottom face | returns `None` |
| `InsertSheetMetalHem2` with radius 0 | returns `None` |

Feature type names seen: `SheetMetal`, `SMBaseFlange`, `FlatPattern`.
`IFeature.Name` is a property; flagging it as a method breaks it.

## Goals / Non-Goals

Goals: the five tools of the proposal, mm/degree inputs, the standard
payloads, honest failure when SOLIDWORKS builds nothing.

Non-goals: tab, convert-to-sheet-metal, sketched bend, miter flange, jog,
corner treatments, gauge tables, multibody sheet metal, editing an existing
flange.

## Decisions

**D1 – Feature-data API (`CreateDefinition`/`CreateFeature`) over the
`Insert*` methods.** The help marks `InsertSheetMetalBaseFlange2`,
`InsertSheetMetalEdgeFlange2` and `InsertConvertToSheetMetal2` obsolete, and
the base flange only built through the feature-data path. Hem has no
feature-data type, so `InsertSheetMetalHem2` is used (not obsolete).

**D2 – Custom bend allowance always passed as a real object.** Build it with
`IFeatureManager.CreateCustomBendAllowance` and set `Type`/`KFactor`; never
pass Python `None` (type mismatch). Recorded as a new pitfall in
`docs/agents/com-api-pitfalls.md`.

**D3 – Flatten/fold by suppressing the Flat-Pattern feature.** The help says
`SetBendState` works only on old-style parts; new-style parts (base flange
first) toggle the `FlatPattern` feature. `flattened` is read from that
feature's suppression state, not from `GetBendState` (which reported 1,
"sharps", after folding rather than 3, "folded").

**D4 – Edges by point in mm, resolved with the existing edge picking.**
Reuse the selection helpers behind `select_face_edges`/`add_fillet`
(`ForceRebuild3` first, pitfall #13; VT_DISPATCH null callout, pitfall #11),
converting mm → m at the adapter boundary. Linear edges only.

**D5 – Edge flange and hem are gated on a live probe (task 1). Resolved:**
edge flange uses candidate (c) with the profile drawn and the length set
afterwards; hem uses `InsertSheetMetalHem2` with `inside` as the default
position and the part's bend radius when no radius is given. Candidates
in order: (a) select the edges *before* `CreateDefinition(37)` so the
definition picks them up, then set properties; (b) `AddEdges` with a
VT_DISPATCH array; (c) `InsertSketchForEdgeFlange` + the obsolete
`InsertSheetMetalEdgeFlange2`. For hem: selection mark, edge on the outer
face vs the side face, and `IModelDoc2.InsertSheetMetalHem`. The probe runs
with SolidWorks visible to catch modal dialogs. If a tool cannot be made to
build, it is dropped from this change (proposal and spec amended) rather
than shipped broken.

**D6 – Verify by feature count and volume.** As `add_fillet` does: count
features and read volume before and after; no new feature → error, and any
partial feature is removed.

**D7 – New tool module `tools/sheet_metal.py` and adapter mixin
`adapters/solidworks/sheet_metal.py`**, to keep `modeling.py` and
`features.py` from growing further. Base flange refuses a part that already
has a `SheetMetal` feature (tabs are a later slice).

## Risks / Trade-offs

- [Edge flange/hem may need state only the UI sets] → D5 probe first; drop
  from the slice if unresolved.
- [Student Edition differences] → record the edition in the live test; the
  API surface is the same as commercial.
- [Modal dialogs hang COM calls] (seen in the second probe) → live tests run
  with a timeout; the adapter opens no UI.
- [A part left flattened makes later feature calls fail] → tools that add
  features fold the part first and say so in the payload.

## Migration Plan

Additive only; no migration. Rollback is reverting the change.
