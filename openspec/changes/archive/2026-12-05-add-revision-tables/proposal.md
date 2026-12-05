# Proposal

## Why

A released drawing records its changes in a revision table: each row a
revision letter, a description, a date and who approved it, and the title
block shows the current revision. `update_title_block` can write a revision
into the title block, but an agent cannot keep the revision table itself,
so the drawing's history is lost.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`ISheet.InsertRevisionTable2` (with the installed `standard revision
block.sldrevtbt` template), `ISheet.RevisionTable`,
`IRevisionTableAnnotation.AddRevision` / `DeleteRevision` /
`CurrentRevision`, and the table's cells through `ITableAnnotation`.

## What Changes

Two new tools (277 → 279):

- **`add_revision`**: add a revision row to the current sheet's revision
  table (made the first time): `revision` (the next letter by default),
  `description`, `date` (today by default) and `approved`. The reply reads
  the table back and gives the current revision.
- **`list_revisions`**: the current sheet's revision table, row by row, and
  the current revision (none when there is no table).

Also: the usage skill's drawing reference and the drawing catalog cover
them; support levels, hints and the error classifier know them.

Not in this change: deleting or editing revisions, revision symbols
(balloons on the changed area), zone columns, and custom table templates.

No breaking changes: existing tools are unchanged.

## Capabilities

### New Capabilities
- `tools/revision-tables`: add revisions to a drawing's revision table and
  read it back.

### Modified Capabilities
- `agents/usage-skill`: the skill names the revision tools.

## Impact

- New `adapters/solidworks/drawing_revisions.py` mixin; every adapter layer
  and the mock; tools in `tools/drawing.py`.
- Live tests on a drawing with two revisions; docs, the skill, the pitfalls
  catalogue and the API coverage map.
