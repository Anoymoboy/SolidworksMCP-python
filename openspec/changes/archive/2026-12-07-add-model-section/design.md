# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/display/probe_section_view.py`): a 40 x 30 x 20 mm block.

- `IModelViewManager.CreateSectionViewData()` gives an `ISectionViewData`.
  With `FirstPlane` set to a plane feature and `FirstOffset` in metres,
  `CreateSectionView(data)` returns True; pictures show Right Plane at
  20 mm leaving half the block, Front Plane at 5 mm a 5 mm slab.
- `GetSectionViewData("")` reads the active section back; a view name gives
  None; no argument is "Parameter not optional". After `RemoveSectionView()`
  it gives None.

## Decisions

### D1. One plane

The first plane only, with offset and direction: what a picture of the
inside needs.

### D2. Replace, then read back

A section already shown is removed first and reported as `replaced`; the
new one is read back (plane, offset, direction) or the call fails.

### D3. In the export tools

The cut exists for pictures, so the tools sit beside `export_image`.
