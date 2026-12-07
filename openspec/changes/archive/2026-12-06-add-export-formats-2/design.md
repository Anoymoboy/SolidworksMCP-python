# Design

## Probe (2026-12-06, `spikes/export/probe_more_formats.py`)

A 20 x 10 x 30 mm box, `SaveAs3(path, 0, 2)` per extension:

| Extension | Result |
|---|---|
| .sat | 0, 5 958 bytes, `3300 0 1 0` then `... ACIS 33.0.1 NT ...` |
| .amf | 0, 1 487 bytes, `<amf unit="millimeter">`, 8 vertices, 20 x 10 x 30 |
| .ifc | 0, `ISO-10303-21`, `FILE_SCHEMA(('IFC2X3'))` |
| .vda | 0, `... HEADER / 20`, `VDAFS VERSION : 2.0` |
| .obj, .dxf | 256, no file |
| .wrl | a modal "Export" dialog (faces / bodies / all bodies) |
| .eprt | a modal "Save Configurations to eDrawings file" dialog |

## Decisions

- One reader per format; a missing or malformed file is an operation
  failure, a wrong extension invalid input.
- No VRML or eDrawings tool: a dialog behind an automation call blocks
  SOLIDWORKS until a person clicks.
