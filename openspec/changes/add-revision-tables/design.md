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
first), `description` (required), `date` (optional, ISO `YYYY-MM-DD`,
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
