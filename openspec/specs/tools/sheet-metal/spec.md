# tools/sheet-metal Specification

## Purpose
Defines the sheet metal tools: `create_base_flange` starts a sheet metal
part from a sketch, `get_sheet_metal_parameters` reads its gauge,
`set_sheet_metal_flat` flattens and folds it, and `add_edge_flange` and
`add_hem` add flanges and hems on edges given by points in mm.

## Requirements
### Requirement: A base flange creates a sheet metal part from a sketch

`create_base_flange` SHALL build a base flange from a named sketch with
`thickness_mm`, `bend_radius_mm`, optional `k_factor` (default 0.5) and
`reverse_thickness`. A closed profile SHALL give a flat plate; an open
profile SHALL be bent at its corners and extruded to the then-required
`depth_mm`. The payload SHALL hold the feature name and the resulting
sheet metal parameters.

#### Scenario: A flat plate

- **WHEN** it is called on a closed 60 × 40 mm rectangle sketch with
  `thickness_mm: 2`, `bend_radius_mm: 2`
- **THEN** the part holds one sheet metal body of volume 4800 mm³ within
  0.1 %, and the payload reports thickness 2 mm, bend radius 2 mm, K-factor 0.5

#### Scenario: An open profile with no depth

- **WHEN** the sketch is an open L profile and `depth_mm` is missing
- **THEN** the tool returns `status: "error"` with an invalid-input
  `error_type` and the part is unchanged

#### Scenario: The part already has sheet metal

- **WHEN** the active part already has a base flange
- **THEN** the tool returns `status: "error"` saying a second base flange is
  not supported in this version, and the part is unchanged

### Requirement: Sheet metal parameters can be read

`get_sheet_metal_parameters` SHALL return, for the active part, the
thickness (mm), default bend radius (mm), bend-allowance type
(`k_factor`, `bend_allowance`, `bend_deduction`, `bend_table`, or `other`)
with its value, whether the part is currently flattened, and the number of
bends. It SHALL not change the model or the selection.

#### Scenario: A part without sheet metal

- **WHEN** the active part has no sheet metal feature
- **THEN** the tool returns `status: "error"` saying the part is not sheet
  metal

#### Scenario: No part open

- **WHEN** no document is active, or the active document is not a part
- **THEN** the tool returns `status: "error"` with the usual no-document /
  wrong-document-type message

### Requirement: A sheet metal part can be flattened and folded

`set_sheet_metal_flat` with `flat: true` SHALL show the part flattened, and
with `flat: false` folded, and SHALL return the resulting state. Asking for
the state the part is already in SHALL succeed without changing it.

#### Scenario: Flatten and fold

- **WHEN** the 60 × 40 mm plate with one 90° edge flange is flattened, then
  folded
- **THEN** `get_sheet_metal_parameters` reports `flattened: true` and then
  `false`, and the body volume is the same in both states within 0.1 %

### Requirement: An edge flange is added on the edges given

`add_edge_flange` SHALL add one edge flange feature on each linear edge
named by an edge point in mm, with `length_mm`, `angle_deg` (default 90),
`length_reference` (`outer_virtual_sharp`, `inner_virtual_sharp`,
`tangent_bend`; default outer) and `position` (`material_inside`,
`material_outside`, `bend_outside`; default material inside), and an
optional `bend_radius_mm` overriding the part default. The flange SHALL
use the part's thickness.

#### Scenario: One flange on a plate edge

- **WHEN** it is called on a 60 mm edge of the 2 mm plate with
  `length_mm: 15`, `angle_deg: 90`
- **THEN** the part gains one edge flange and its bend count rises by one,
  and the body volume rises by more than zero

#### Scenario: A point on no edge

- **WHEN** an edge point lies more than 0.5 mm from every edge, or on a
  curved edge
- **THEN** the tool returns `status: "error"` naming that point, and the
  part is unchanged

### Requirement: A hem is added on the edges given

`add_hem` SHALL add a hem on the linear edges named by edge points in mm,
with `hem_type` (`open`, `closed`, `tear_drop`, `rolled`), `position`
(`inside`, the default, or `outside`), `length_mm` (open/closed), `gap_mm`
(open) and, for tear drop and rolled, `angle_deg` and `radius_mm`. When
SOLIDWORKS builds no hem, the error SHALL suggest the other position.

#### Scenario: A closed hem

- **WHEN** it is called with `hem_type: "closed"`, `length_mm: 6` on a free
  edge of the plate
- **THEN** the part gains one hem feature and one bend, and the body volume
  rises by more than 6 mm × edge length × thickness (the straight leg) and
  by less than 1.4 times that (leg plus fold)

### Requirement: Sheet metal tools fail without changing the part

Every sheet metal tool that changes the model SHALL, when SOLIDWORKS accepts
the call but builds no feature, return `status: "error"` saying no feature
was created, and SHALL leave no partial feature in the tree. Errors SHALL use
the standard error payload (`status`, `message`, `error_type`, `hint`,
`execution_time`).

#### Scenario: SOLIDWORKS builds nothing

- **WHEN** the feature call returns no feature
- **THEN** the tool returns `status: "error"` and the feature count is the
  same as before the call
