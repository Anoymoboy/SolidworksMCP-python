# Design

## Findings

Live, 2026-12-06: the 10 mm pipe part inserted at the origin of an
assembly, the assembly saved; a project from `internal_water` on the
assembly; boundaries and goals on the pipe's caps selected as component
faces (`resolve_component_items`, then `IEntity.Select4` and
`UpdateReferenciesFromSelection(0)` as on a part). The drop matched the part
(0.70 Pa within 10 %).

## Decisions

### D1. Reuse the Simulation tools' component faces

`check_items_for_document` refuses the wrong item form for the active
document; `resolve_component_items` gives the face handles.
