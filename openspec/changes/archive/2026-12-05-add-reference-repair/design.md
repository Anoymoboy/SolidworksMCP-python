# Design

## Probe Findings

Measured on SOLIDWORKS 2025, 2026-12-05
(`spikes/references/probe_references.py`): a block and a plate part, an
assembly holding the block, all saved and closed.

- `GetDocumentDependencies2(assembly, traverse, search, read_only)` on the
  closed assembly returns a flat tuple `("ref_block", "<path>")`, with or
  without traversing or searching.
- After the block file was renamed it still returned the stored path: a
  missing file is only found by checking the disk.
- `ReplaceReferencedDocument(assembly, block, plate)` on the closed
  assembly returned True; the dependencies then read the plate, and the
  assembly opened with `ref_plate-1` from the plate's path.
- It returned False for a path the assembly does not reference, and False
  while the assembly was open.

## Decisions

### D1. Read from disk

`list_references` works on a file path (open or closed) and checks each
referenced file on disk for `missing`.

### D2. Replace only closed files, checked before and after

`replace_reference` refuses an open document (close it first) and a path
the document does not reference (listing what it does), and reads the
references back: the new path must be there.

### D3. Same file type

Old and new must be the same type (part for part, assembly for assembly);
the new file must exist.
