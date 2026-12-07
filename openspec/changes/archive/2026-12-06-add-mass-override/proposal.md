# Proposal

## Why

A bought-in part (a motor, a pump) is often modelled as a simple shape, so
its computed mass and centre of mass are wrong, and so is every assembly
that uses it. SOLIDWORKS lets a user override both (Mass Properties >
Override Mass / Override Center of Mass), but no tool could.

The SOLIDWORKS type library (2025, read 2026-12-06) has
`IMassProperty2.GetOverrideOptions` / `SetOverrideOptions` and
`IMassPropertyOverrideOptions`.

## What Changes

One new tool (352 → 353):

- **`override_mass_properties`**: set the mass and/or centre of mass of the
  active part or assembly for the active configuration, or `clear` both;
  the values before and after are read back.

Not in this change: overriding moments of inertia, other configurations
than the active one.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/mass-override`: override and clear mass and centre of mass.

## Impact

- A new `adapters/solidworks/mass_override.py` mixin; every adapter layer
  and the mock; the tool in `tools/analysis.py`.
- A guard test that every exported mixin is a base of `PyWin32Adapter`.
- A live test on a steel block; docs, the skill, pitfalls and the API
  coverage map.
