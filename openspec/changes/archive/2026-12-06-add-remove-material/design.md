# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-06
(`spikes/materials/probe_remove_material.py`): the type library has no
`IPartDoc.DeleteMaterialProperty`. `SetMaterialPropertyName2(config, "", "")`
(with or without a library) takes the material off: a 187.2 g Plain Carbon
Steel block read 24 g and no material. An empty library with a real name
leaves it on.

## Decisions

### D1. Empty name, then read back

The tool reads the material before and after; one still reported is an
error.

### D2. Nothing to remove is not an error

A part with no material succeeds with `removed` null.
