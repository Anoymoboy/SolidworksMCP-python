# Proposal

## Why

The simulation tools treat parts as standing still. A mechanism moves: a
door swings, a wheel is driven, a part falls. Nothing in the server makes a
motion study, drives a component or reads where it went.

The motion API (`swmotionstudy.tlb`, `sldworks.tlb`, 2025, read
2026-12-06) has `IModelDocExtension.GetMotionStudyManager`,
`IMotionStudy.StudyType` (Motion Analysis, 4), `CreateDefinition` /
`CreateFeature` for gravity and rotary motors, `SetDuration`, `Calculate`
and `SetTime`.

## What Changes

New tools (322 → 326):
- **`create_motion_study`**: a Motion Analysis study on the assembly, its
  duration and gravity direction, read back.
- **`add_motion_motor`**: a constant-speed rotary motor turning a component
  about a cylindrical face's axis, in rpm.
- **`run_motion_study`**: calculates it.
- **`get_motion_results`**: each component's origin and summed rotation,
  frame by frame, with the displacement and average speeds.

Not in this change: linear motors, forces, springs, dampers, contact, and
mate reaction forces (the results interfaces take no settings through the
API).

No breaking changes.

## Capabilities

### New Capabilities
- `tools/motion-simulation`: Motion Analysis studies on assemblies with
  gravity and rotary motors, calculated and read back as positions over
  time.

## Impact

- A new `adapters/solidworks/motion_study.py` mixin; every adapter layer and
  the mock; the tools in `tools/simulation.py`.
- A live test on three discs (fixed, hinged with a motor, free) against
  hand values; docs, the skill's simulation reference, pitfalls and the API
  coverage map.
