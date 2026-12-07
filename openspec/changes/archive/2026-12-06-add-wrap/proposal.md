# Proposal

## Why

Labels, logos and grip patterns on round parts are wrapped onto the face so
they keep their size along it. Nothing could put a sketch onto a curved
face. Flex (bend, twist, taper, stretch a body) was the other gap in the
same area.

`IFeatureManager.InsertWrapFeature2` and `InsertFlexFeature`
(`sldworks.tlb`, 2025, read 2026-12-06).

## What Changes

- **`add_wrap`** (new, 351 → 352): wrap a closed sketch onto a face as an
  emboss, deboss or scribe. Emboss and deboss are judged by the volume
  change (and its sign), scribe by the face it adds. A wrap that changes
  nothing is deleted and reported.

Not in this change: flex. `InsertFlexFeature` builds a feature that never
changed the body in any combination tried, and the API has no feature-data
interface to inspect or edit it. It is recorded as having no API route.

No breaking changes.

## Capabilities

### Modified Capabilities
- `tools/part-features`: wrap.

## Impact

- A new `adapters/solidworks/wrap_feature.py` mixin, using the part-feature
  build-and-judge helpers; every adapter layer and the mock; the tool in
  `tools/part_features.py`.
- A live test; docs, the skill, pitfalls and the API coverage map.
