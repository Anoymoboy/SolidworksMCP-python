# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/assembly/probe_component_pattern.py`,
`probe_mirror_component.py`), a 40 x 30 x 20 mm block in an assembly:

- `FeatureLinearPattern5(3, 0.06, 1, 0, ...)` with the edge on mark 1 and
  the component on mark 2 made nothing; with the component on mark 1 and
  the edge (top-back, along x) on mark 2 it made `LocalLPattern1` and two
  instances 60 and 120 mm along -x (the edge's sense).
- `FeatureCircularPattern5(4, 2 pi, ...)` with the same marks and a
  vertical edge made `LocalCirPattern1` and three instances round it.
- `MirrorComponents3(Right Plane feature, [component], [0], False, [], ...)`
  made `MirrorComponent1` and a copy; a block centred at x = 50 mm got a
  copy centred at x = -50 mm, but its origin is turned, so origins do not
  compare: centres of mass do.
- `insert_component` takes millimetres.

## Decisions

### D1. Centres of mass

Each reply measures every component's centre of mass through the
assembly's mass property (`component_mass.measure`), so the agent can check
where each instance went, and the new ones are those not there before.

### D2. Direction by edge, flip by flag

The direction is the edge through a point; its sense is SOLIDWORKS', so
`reverse` flips it and the reply shows the result.

### D3. Copies only

The mirror makes copies of the same parts; opposite-hand parts (new files)
are left out.

### D4. Linked values

`IDisplayDimension.IsLinked` and `Unlink` exist, but nothing in the type
library creates a linked value; the coverage map records it as having no
API route (shared values are made with `add_equation` global variables).
