# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-07 (`spikes/display/probe_view.py`): a
40 x 30 x 20 mm block.

- `ShowNamedView2("", n)` (1 front … 9 trimetric) leaves
  `IModelView.Orientation3` a fixed rotation per view (front the identity);
  its third column is the direction toward the viewer: top (0, 1, 0),
  right (1, 0, 0), isometric (0.577, 0.577, 0.577).
- `IModelView.Scale2` reads 1.0 after a named view, 4.49 after
  `ViewZoomtofit2`; three `ViewZoomin` made it 7.77 and the fit brought it
  back to 4.49 exactly; it can be written.
- `IModelView.DisplayMode` takes 1 wireframe, 2 hidden lines removed, 3
  hidden lines visible, 4 shaded, 5 shaded with edges, and reads them back;
  6 and 7 are ignored. `ViewDisplayWireframe` and the other
  `ViewDisplay*` calls set the same values.

## Decisions

### D1. Orientation read back by matching

The rotation read back is matched against the nine standard rotations
(within 0.002); anything else is "custom". The direction toward the viewer
is reported as well.

### D2. Zoom to fit by default

`set_view` zooms to fit unless told not to; the scale is read back. A zoom
to fit is idempotent, so a second call gives the same scale.

### D3. Parts and assemblies

A drawing's sheet has no model orientation, so both tools refuse drawings.
