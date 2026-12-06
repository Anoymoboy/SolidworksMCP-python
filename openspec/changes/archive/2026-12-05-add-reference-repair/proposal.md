# Proposal

## Why

An assembly or drawing stores the paths of the files it uses. When a part
is moved, renamed or replaced, the assembly opens with a missing component.
An agent has no way to see which references a file holds, which of them are
broken, or to point one at another file.

The SOLIDWORKS type library (2025, read 2026-12-05) has
`ISldWorks.GetDocumentDependencies2` (the references of a file on disk) and
`ISldWorks.ReplaceReferencedDocument` (repoint one in a closed file).

## What Changes

Two new tools (296 → 298):

- **`list_references`**: the files an assembly, drawing or part on disk
  references, each flagged `missing` when the file is not there;
  `all_levels` includes sub-assemblies' references.
- **`replace_reference`**: point a closed assembly or drawing at a
  different file in place of one it references, read back.

Not in this change: searching folders for a missing file by name, Pack and
Go, and replacing a component in an open assembly.

No breaking changes.

## Capabilities

### New Capabilities
- `tools/reference-repair`: list and repoint document references.

## Impact

- A new `adapters/solidworks/document_references.py` mixin; every adapter
  layer and the mock; the tools in `tools/file_management.py`.
- A live test that breaks and repairs an assembly's reference; docs,
  pitfalls and the API coverage map.
