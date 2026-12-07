# tools/part-features Specification

## Purpose
Lets an agent build the features most real parts use beyond extrude, revolve
and cut: shells, drafts, ribs, linear patterns, standard holes, cosmetic
threads, and combining or splitting bodies. Each tool reports the measured
change it made. Units are mm and degrees.

## Requirements
### Requirement: Part feature tools report the measured change
`add_shell`, `add_draft`, `add_rib`, `pattern_linear`, `add_hole`,
`combine_bodies` and `split_body` SHALL return, on success, the feature's
`name` as SOLIDWORKS reads it back and the `measured_change` block of the
solid feature tools (`volume_before_mm3`, `volume_after_mm3`,
`volume_delta_mm3`, bounding-box sizes and solid body counts). A feature
SOLIDWORKS reports as built that changed nothing SHALL be an error naming
the feature, and the empty feature SHALL be deleted. Faces, edges and
bodies SHALL all be resolved before anything is built; an unresolved one is
an error and nothing is added.

#### Scenario: A feature that does nothing
- **WHEN** a part feature tool's call returns a feature but the volume and
  body count are unchanged
- **THEN** the response has `status: "error"`, names the feature, and the
  feature is no longer in the tree

### Requirement: add_shell hollows a part
The server SHALL register `add_shell` taking `faces_to_remove` (face ids or
`[x, y, z]` points; empty for a closed hollow body), `thickness_mm`
(positive) and `outward` (default false: walls grow inward). The thickness
SHALL be smaller than half the part's smallest bounding-box size, else an
error.

#### Scenario: An open box
- **WHEN** a 50 x 40 x 30 mm block is shelled 2 mm inward with its top face
  removed
- **THEN** the volume is 50·40·30 − 46·36·28 = 13 632 mm³ within 0.5 %

#### Scenario: Too thick
- **WHEN** `add_shell` is given `thickness_mm` 30 on that block
- **THEN** the response has `status: "error"` and nothing is added

### Requirement: add_draft tapers faces
The server SHALL register `add_draft` taking `faces` (the faces to draft),
`neutral` (a planar face id or point, or a reference plane's name),
`angle_deg` (0 < angle < 90) and `reverse`. Faces that are the neutral face,
or not adjacent to the part's body, SHALL be refused.

#### Scenario: A drafted block
- **WHEN** the four side faces of a 40 x 40 x 20 mm block are drafted 5°
  about its bottom face, narrowing upwards
- **THEN** the volume is within 0.5 % of the frustum 20/3 (A1 + A2 +
  sqrt(A1 A2)), A1 = 40², A2 = (40 − 2·20·tan 5°)², about 29 282 mm³

### Requirement: add_rib adds a web from an open sketch
The server SHALL register `add_rib` taking `thickness_mm`, `both_sides`
(default true: centred on the sketch), `direction` (`parallel` to the
sketch plane, the default, or `normal`) and `reverse_material`. It uses the
last closed sketch, which SHALL hold an open contour; a closed profile or
no sketch SHALL be an error.

#### Scenario: A corner gusset
- **WHEN** an L of two 60 x 40 x 5 mm plates gets a rib from a line across
  the inside corner making a 20 x 20 mm right triangle, 3 mm thick
- **THEN** the volume grows by 20·20/2·3 = 600 mm³ within 2 %

### Requirement: pattern_linear repeats features in rows
The server SHALL register `pattern_linear` taking `features` (names),
`direction` (an edge as a point on it, or a reference axis or plane by
name), `count` (≥ 2, including the seed), `spacing_mm`, `reverse`, and
optionally `direction2`, `count2`, `spacing2_mm`, `reverse2`. The reply
SHALL carry the instance count. A pattern that changes nothing (its
instances fell off the part) SHALL be an error that suggests `reverse`.

#### Scenario: A row of holes
- **WHEN** a 100 x 40 x 5 mm plate with one 6 mm cut hole is patterned 4
  times at 20 mm along its long edge
- **THEN** the volume falls by 3 more holes, 3·π·3²·5 mm³, within 0.5 %

#### Scenario: A grid
- **WHEN** the same seed is patterned 3 by 2 at 20 mm and 15 mm
- **THEN** the plate has 6 holes' worth of material removed

### Requirement: add_hole makes standard holes
The server SHALL register `add_hole` taking `points` (1 to 50 `[x, y, z]`
mm hole centres, all on one planar face of the part), `hole_type`
(`simple`, `counterbore`, `countersink`, `tapped`), `size` (an ISO metric
size such as `M6`, for all but `simple`), `diameter_mm` (for `simple`),
`end` and `depth_mm`. The ends offered are the ones checked live: a
`simple` hole `through_all` or `blind` with `depth_mm`; a counterbore or
countersink `through_all`; a tapped hole `blind` with `depth_mm` and an
optional `thread_depth_mm` (shallower than the hole: a thread as deep as the
hole cut nothing live; default the smaller of twice the size and the depth
less two pitches). The tool SHALL write SOLIDWORKS' own size strings (`Ø10.0`,
`M6x1.0`, `M6`) and drilled sizes (ISO tap drill D − P, ISO medium
clearance), set each hole centre exactly and read the centres back, and read
back the diameters and depths SOLIDWORKS holds. A tapped hole SHALL carry a
cosmetic thread. An unknown size, another end, or points on more than one
face SHALL be an error, with nothing added.

#### Scenario: A through hole
- **WHEN** a 10 mm simple hole goes through a 20 mm thick block
- **THEN** the volume falls by π·5²·20 = 1 570.8 mm³ within 0.5 %

#### Scenario: Tapped holes
- **WHEN** two M6 tapped holes, 12 mm deep, are added to a block's top face
- **THEN** the reply reads back the tap drill and thread diameters and
  depths, the volume falls by two holes - each cut at the 6 mm thread
  diameter to its thread depth, then the 5 mm tap drill, then the 118° drill
  point (as SOLIDWORKS cuts a tapped hole) - within 1 %, and both holes
  carry cosmetic threads

### Requirement: add_cosmetic_thread marks a thread
The server SHALL register `add_cosmetic_thread` taking `edge` (a point on a
circular edge: a shaft end or a hole rim), `size` (an ISO metric size such as
`M20`) and `length_mm`. It SHALL not change the volume, and SHALL read back
the thread's callout, length and minor diameter.

#### Scenario: A threaded shaft end
- **WHEN** an M20 cosmetic thread 30 mm long is put on a 20 mm shaft's end
  edge
- **THEN** the reply names the thread and its size, and the volume is
  unchanged

### Requirement: combine_bodies adds, subtracts or intersects bodies
The server SHALL register `combine_bodies` taking `operation` (`add`,
`subtract`, `common`), `main_body` (a point on it, for `subtract`) and
`bodies` (points on the others). It SHALL report the solid body count and
volume after.

#### Scenario: Two overlapping blocks
- **WHEN** two 20 x 20 x 20 mm blocks overlapping by 10 mm in x are built
  as separate bodies and combined with `add`
- **THEN** one body remains with 12 000 mm³; with `subtract` the main body
  keeps 4 000 mm³; with `common` 4 000 mm³

### Requirement: split_body cuts bodies with a plane
The server SHALL register `split_body` taking `plane` (a reference plane's
name); every solid body the plane passes through is split (the call checked
live; splitting with a surface or choosing bodies is left for later). Every
piece SHALL be kept as a body in the part. The reply SHALL list the bodies'
volumes. A plane that cuts no body SHALL be an error.

#### Scenario: Halving a block
- **WHEN** a 40 x 20 x 20 mm block centred on the Right Plane is split by it
- **THEN** two bodies of 8 000 mm³ each remain

### Requirement: Every adapter layer exposes the part features
The base adapter interface, circuit breaker, connection pool, mock adapter
and real adapter SHALL each expose the eight methods. The mock SHALL return
the same shapes and errors with volumes from its canned block, so tests run
without SOLIDWORKS.

#### Scenario: Mock shell
- **WHEN** the mock's 10 mm block is shelled 1 mm with one face removed
- **THEN** the reply's `change.volume_after_mm3` is 1000 − 8·8·9 = 424 (the
  mock reports no geometry, so `measured_change` holds no volume)

### Requirement: Scaling a part
The server SHALL register `scale_body` (`factor` one number or [x, y, z],
0.001 to 1000, `about` origin or centroid), judged by the volume: it SHALL
report an error when the volume did not change by the product of the
factors. Every adapter layer SHALL expose it.

#### Scenario: A box scaled per axis
- **WHEN** a 20 x 10 x 30 mm box is scaled (1, 2, 3) about its centroid
- **THEN** its volume goes from 6 000 to 36 000 mm^3

### Requirement: A sketch is wrapped onto a face
The server SHALL register `add_wrap` (`face` a face_id or [x, y, z] mm
point, `kind` emboss, deboss or scribe, `thickness_mm`, `reverse`,
`sketch`). It SHALL wrap the sketch's closed contours onto the face. An
emboss SHALL add volume and a deboss remove it, with the change in the
reply; a scribe SHALL add a face, with the face counts in the reply. A wrap
that builds nothing, changes nothing, or changes the volume the wrong way
SHALL be an error with no wrap left. A bad kind or thickness, an unknown
sketch or face, and a document that is not a part SHALL be errors. Every
adapter layer SHALL expose it.

#### Scenario: A square on a cylinder
- **WHEN** 10 x 10 mm squares are wrapped 2 mm onto a cylinder of radius
  20 mm
- **THEN** the emboss adds 210 mm^3, the deboss removes 190 mm^3, the scribe
  adds one face, and a square that misses the cylinder is refused
