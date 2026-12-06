# Design

## Probe Findings

Measured on SOLIDWORKS 2025 / Flow Simulation 2025, 2026-12-06:

- **Lids** (`spikes/simulation/probe_flow_lids.py`), an open tube (bore r 5,
  wall to r 15 mm): the end face at y = 0 has an outer loop and one inner
  loop (`IFace2.GetLoops`, `ILoop2.IsOuter`), `Normal()` (0, -1, 0). Face
  selected, `ISketchManager.InsertSketch(True)` (not `IModelDoc2`'s: wrong
  arguments) opens a sketch on it; copying the **inner** loop and extruding
  3 mm made a 5 mm disc touching the tube along a circle: a second body
  (235.6 mm^3). Copying the **outer** loop: one body, +2 120.575 mm^3
  (pi 15^2 3), the box reaching y = -3 (outward).
- **Rotating regions** need a region body disabled in Component Control;
  the documented API has no component control (`IComponent` has no disable
  call).
- **Moving walls** (`probe_flow_rotating_wall.py`): a real wall (boundary
  type 12) on a core inside a closed annulus accepts angular velocity
  (parameter 27, 0.5 rad/s) and translation (12, 0.005 m/s) and reads them
  back, but the solve shows no flow at all (velocity 0 everywhere): the
  wall-motion switch is not in the API.

## Decisions

### D1. Outer loop, outward, one body

The lid copies the face's outer loop and extrudes it (the sketch's normal is
the face's outward normal). The part's bodies and box are read before and
after: a second body or no outward growth is an error (undo it).

### D2. Parts only

A lid is a feature of the part; on an assembly it belongs in the part file.
