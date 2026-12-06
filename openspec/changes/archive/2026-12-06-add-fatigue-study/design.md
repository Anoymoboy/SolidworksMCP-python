# Design

## Probe (2026-12-06, `spikes/simulation/probe_fatigue.py`)

A 20 x 10 x 100 mm bar on rollers at z = 0, x = 0 and y = 0, 50 kN on
z = 100: 250 MPa uniform (fixed at the end gave 133 MPa peaks against
100 MPa nominal at 20 kN: the Poisson restraint).

- Plain Carbon Steel: `RunAnalysis` 9 (NoSNCurve). The library .sldmat has
  S-N curves (`materialcurve type="19"`) for 7075-T6 (SN), Ductile Iron (SN)
  and Gray Cast Iron (SN) only. `ICWSolidBody.GetSolidBodyMaterial` throws
  RPC_E_SERVERFAULT in both studies, so a curve cannot be set.
- 7075-T6 (SN), fully reversed, 50 000 cycles: life 97 287-104 305 (fixed
  end) and 99 774 (rollers), damage 50.1 %, load factor 1.0875.
- Zero based with Goodman, Goodman and von Mises, or no correction: the
  same 4e7 life and 0.125 % damage. The correction is ignored.
- Kf 0.8: life 12 907 (hand 13 025).
- `GetStudyAssociationData` raises a type mismatch: the event's static study
  is not read back, only given.

## Decisions

- **One tool** for the event and Kf: Kf is the study's, but a fatigue study
  is set up once, with its events.
- **No mesh** on a fatigue study and no read of its static options (that
  read can break a later solve; see `SimulationSession.adaptive`).
- **Results** are min/max with nodes, as thermal.
