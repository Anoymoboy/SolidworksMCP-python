# Sheet metal benchmark scripts (2026-11-11)

Standalone COM scripts written while solving the sheet metal benchmark
through the MCP server, for operations no tool covered yet. Each one drove a
real answer that the benchmark then confirmed (or showed wrong). They are the probe
evidence for phases 2-6 of `openspec/changes/archive/2026-11-14-complete-sheet-metal-topics`; see
`benchmark-findings.md` in that change.

Run from the repo root with SolidWorks open:

    $env:PYTHONPATH = "src"; $env:SWDOC = "Part2"   # target a document by title
    .venv\Scripts\python.exe spikes\sheet_metal\benchmark\<script>.py ...

`SWDOC` picks the document by title (`docpick.py`); without it the scripts use
the active document, which the user can switch under you.

| Script | Does | Benchmark question |
|---|---|---|
| `closed_corner.py` | selects flange end faces, `InsertSheetMetalClosedCorner` | A2001 |
| `edit_corner.py` | sets corner type/gap/ratio/open bend on the latest corner | A2001 |
| `flange_probe.py` | prints a flange's data and its profile sketch in model coordinates | A4001+ |
| `edit_flange.py` | trims an edge flange profile, sets its length and relief | A4001, A5002 |
| `move_profile_points.py` | moves profile sketch points (trapezoid support flange) | A6004 |
| `faces_near.py` | lists faces inside a model box (mm) | all |
| `apply_gauge.py` | applies a gauge table to Base-Flange1 | C2001 |
| `place_louver.py` | `InsertFormToolFeature` at a face point with rotation | D1001, D2001 |
| `convert_sm.py` | `InsertConvertToSheetMetal2` by entity selection | B1001, B2001 |
