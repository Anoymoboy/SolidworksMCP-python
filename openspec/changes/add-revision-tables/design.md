# Design

## Context

`drawing_sheet.py` reads the current sheet; `update_title_block` writes the
drawing's `Revision` property. Tables (`insert_bom_table`) exist only for
BOMs.

What the probe must settle:
- `ISheet.InsertRevisionTable2(True, x, y, anchor, template, shape, True)`
  with the installed template; what the table looks like (columns, header
  rows) and whether `ISheet.RevisionTable` finds it later;
- `AddRevision(letter)`: the row it adds and its id; writing description,
  date and approval into the row (`ITableAnnotation.Text(row, col)`);
- `CurrentRevision` and the drawing's `Revision` property after adding;
- what happens with no table, and with an empty revision text.

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05 (`spikes/drawings/probe_revisions.py`):

- **Table:** `ISheet.InsertRevisionTable2(True, 0, 0, 1, template, 1,
  True)` with `<install>\lang\english\standard revision block.sldrevtbt`
  returns the table; `ISheet.RevisionTable` finds it afterwards (None
  before). It has two header rows (`GetHeaderCount` 2): a title row
  (`REVISIONS`) and the column titles `ZONE`, `REV.`, `DESCRIPTION`,
  `DATE`, `APPROVED`.
- **Add:** `AddRevision(letter)` returns the row's id and appends a row at
  the bottom with the letter and today's date (`12/5/2026`);
  `GetRowNumberForId(id)` gives its row. An empty letter takes the next one
  (B after A). A letter already in the table is accepted again, so the tool
  refuses it first.
- **Cells:** read with `ITableAnnotation.Text(row, col)`; written with a
  property put on `Text` (late binding cannot assign an indexed property).
- `CurrentRevision` is not reliable (it read `C` with rows A, B, B): the
  tool reports the last row's letter.

## Goals / Non-Goals

**Goals:** revisions added and read back, the current revision reported.
**Non-Goals:** editing or deleting revisions, revision symbols, zones.

## Decisions

### D1. Where the code goes

A new `drawing_revisions.py` mixin with pure helpers (next letter, the
table's rows read into dictionaries by header) and the COM side. Tools join
`tools/drawing.py`.

### D2. Inputs

`add_revision`: `revision` (optional; the next letter after the last, A
first; SOLIDWORKS picks it), `description` (required), `date` (optional, ISO `YYYY-MM-DD`,
today), `approved` (optional). `list_revisions`: none.

### D3. The reply

`revisions` (each row by its column headers, e.g. `REV`, `DESCRIPTION`,
`DATE`, `APPROVED`), `current` and `count`; `add_revision` adds `added`
and `table_created`.

### D4. The mock

The mock keeps a revision list per drawing, with the same names and errors.

## Risks / Trade-offs

- Column titles come from the template; the reply keys rows by them so a
  different template still reads back.

## Migration Plan

None: new tools only.
