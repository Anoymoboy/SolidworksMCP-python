# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-07
(`spikes/appearance/probe_render_material.py`): a 40 x 30 x 20 mm block;
the library is `<install>\data\graphics\Materials` (619 `.p2m` files).

- `IModelDocExtension.CreateRenderMaterial(p2m)` gives an
  `IRenderMaterial`; `AddEntity` takes the model (the whole part), an
  `IBody2` or an `IFace2`; `AddDisplayStateSpecificRenderMaterial(material,
  1, None, id1, id2)` (this display state) applies it, the two ids coming
  back through byref `VT_I4` variants.
- `GetRenderMaterials2(1, None)` reads the appearances back: `FileName` is
  the `.p2m` path, `GetEntities()` the targets. A target answers
  `GetTitle` (the model), `GetArea` (a face) or `Name` (a body). They
  survive a rebuild.
- The same `.p2m` on a face and a body becomes one render material with
  two entities; the same `.p2m` on the part twice keeps one.
- `CreateRenderMaterial` returns an object even for a missing file.
- `DeleteDisplayStateSpecificRenderMaterial` takes the ids as
  `VT_ARRAY | VT_I4` (plain integers return False). With the ids read from
  `GetMaterialIds` (byref outs) it removes one target of a merged
  material at a time.

## Decisions

### D1. Library names

An appearance is named by its file name without `.p2m` ("brushed
aluminum"), optionally with its folder ("aluminum/brushed aluminum"), or
by a full `.p2m` path. A name matching several files is refused with the
matches; an unknown one with the closest names.

### D2. Targets picked by a point

As in `set_appearance`, a body or face is the one through a model point
(mm); the part is the default.

### D3. Removal loops until gone

`remove_appearance` deletes by the ids read from each matching render
material, reads back, and repeats (at most 50 rounds) until none of the
appearance is left; anything left is an error.

### D4. Parts only

Assemblies hold appearances per component; they are refused.
