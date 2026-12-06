# Design

## Probes (2026-12-06, `spikes/simulation/probe_motion*.py`)

- `StudyType` 4 sets Motion Analysis (the add-in was on). Gravity
  (`CreateDefinition(74)`) defaults to -Z; `Axis` 1 with `ReverseDirection`
  is -Y.
- A free block over 0.5 s: `SetTime(0.5)` and its `Transform2` read a drop
  of 1 225.8 mm (g t^2 / 2). Times in between read lower: `SetTime` goes
  to the frame at or before `t`, frames being `ceil(25 x duration)`
  (13 over 0.5 s, 25 over 1 s).
- Results interfaces: `GetResults(4)` answers only to
  `ICosmosMotionStudyResults` DISPIDs; `IMotionStudyResults` members are
  "Member not found"; the plot axis data read back 0 after a typed put.
- A rotary motor needs `DirectionReference` as well as `Location`.
  `ConstantSpeedMotor(60)` gave 60 rad/s: a disc turned 7.2 rad in 0.12 s.
  On a fixed component `CreateFeature` returned the gravity feature.

## Decisions

- **Positions from the timeline**: every frame up to 2 000 is read, so the
  rotation is unwrapped frame to frame; rows are thinned to `max_samples`.
  A frame step above 150 degrees adds a `note` (about 600 rpm at 25 fps).
- **Rotation sign**: positive the way the component first turns, about the
  first axis it turns about.
- **Speed in rpm**, converted to rad/s for SOLIDWORKS.
- **Refusals**: a fixed component, a face that is not a cylinder, a study
  that is not Motion Analysis, a feature count that did not grow.
