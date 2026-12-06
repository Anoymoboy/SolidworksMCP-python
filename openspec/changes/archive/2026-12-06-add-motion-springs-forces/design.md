# Design

## Probe (2026-12-06, `spikes/simulation/probe_motion_spring.py`)

Two 40 x 30 x 20 mm Plain Carbon Steel blocks, the second 100 mm up,
coincident Front and Right Planes (it slides along y only), the spring from
the first's top face to the second's bottom face (70 mm gap), no gravity.

- The new spring reads `SpringConstant` 1.0 and `FreeLength` 0.0; after
  `SetEndPoints` still 0 (not the gap, as the UI would). A negative free
  length is ignored.
- k = 10 N/m, free length 0: a 70 mm swing about the fixed face, period
  0.86 s (hand 0.8597): `SpringConstant` is N/m.
- Free length 0.06 m: y = 75 + 10 cos(7.309 t) mm; 65.2399 at 0.4 s
  (hand 65.24). `FreeLength` is metres.

## Probe (2026-12-06, `spikes/simulation/probe_motion_force.py`)

The same slider; `CreateDefinition(75)`, `ActionLocation` and
`ActionDirection` its top face, `ActionType` 0, `ForceFunctionType` 0,
`FunctionConstantValue` 1: it moved +y (out of the face) 106.84 mm at 0.2 s
and 2 670.94 mm at 1 s (hand F t^2 / (2 m): 106.84, 2 670.94).

## Decisions

- **N/mm and mm** in the tool (the units of the rest of the server),
  converted to SI.
- **Free length required**: the API default (0) is not the UI's.
- Two different components; any face; read back within 1e-9 / 1e-6 mm.
- **Force along the face normal**, on a flat face only; negative newtons
  set `ReverseDirection`. The reply gives the direction in the component's
  coordinates.
