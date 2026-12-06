# Design

## Probe Findings

Measured on Flow Simulation 2025, 2026-12-06
(`spikes/simulation/probe_flow_heat.py`), the 10 mm water pipe at 0.01 m/s:

- An opening's fluid temperature is boundary parameter 10 (K, 293.2 from
  the template); `SetValue(300)` returned 0 and read back 300.
- `FDAProject.EnableHeatTransferInSolids` read False; set True read True.
  A solve then failed: "You have heat conduction in solid but no solid
  substances was defined".
- `FDAProject.DefaultSolidMaterial` is its own parameter list (no
  `GetInterface`): 32 the material path (empty), 33 transparency.
  `SetStringValue("Pre-Defined\Metals\Aluminum")` and
  `"Pre-Defined\Alloys\Steel Stainless 321"` returned 0 and read back;
  `"Pre-Defined\Nonsense\X"` returned 2 and kept the previous one. Paths as
  in the help: `Pre-Defined\<group>\<name>`.
- A surface heat source is feature 3: parameters 42 (kind: 0 heat
  generation rate, 1 surface rate), 21 (W), 22 (W/m^2). With 42 = 0 and
  21 = 1 W on the outer cylinder, named `SS Heat Generation Rate 1`.
- Goals: temperature (4) with calculate bulk average (3) is
  `SG Bulk Av Temperature (Fluid)`; solid temperature (1) maximum is
  `SG Maximum Temperature (Solid)`.
- Solved: inlet 300.000 K, outlet 300.294 K, mass flow 7.746e-4 kg/s, wall
  maximum 300.667 K. Hand: P / (m cp) = 1 / (7.746e-4 x 4180) = 0.309 K;
  read 0.294 (5 % less: some heat conducts back out through the fixed
  inlet).
- Tools that each attach to the API in turn are fine; a long-held API
  object in the same process goes stale when another is released.

## Decisions

### D1. Conduction with its material

`set_flow_heat_transfer` refuses conduction with no solid material: the
solve would fail later with a less clear message. Names without a root
gain `Pre-Defined\`.

### D2. Heat sources on faces

Power or heat flux by `kind`; a negative value cools. Values are read back.

### D3. Inlet temperature on the boundary

`temperature_k` on inlets and pressure openings (an outlet's fluid comes
from inside), 1 to 5000 K.
