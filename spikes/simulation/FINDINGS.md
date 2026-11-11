# Phase 0 — Simulation API feasibility (2026-11-08)

**Verdict: feasible.** pywin32 late binding drives SOLIDWORKS Simulation end to
end on SOLIDWORKS 2025 Student Edition (revision 33.5.0): load the add-in,
create a static study, apply material, fixture and normal force on faces
picked by geometry, mesh (default size, high quality), solve, read results.

Script: [`spike_static_bar.py`](spike_static_bar.py) (throwaway; run with
`.venv\Scripts\python.exe -I spikes\simulation\spike_static_bar.py` while
SOLIDWORKS is open).

## Benchmark: axial bar

10 x 10 x 100 mm, Plain Carbon Steel (E = 210 GPa, nu = 0.28), one end face
fixed, 1000 N normal force on the other end face.

| Quantity | Hand calc | Simulation | Difference |
| --- | --- | --- | --- |
| Max resultant displacement | F L / (E A) = 0.0047619 mm | 0.0047498 mm | -0.25 % |
| Axial stress (mid-bar) | F / A = 10 MPa | von Mises 5.4 - 14.2 MPa | peak is the usual singularity at the fully fixed face |

Mesh: default element size 2.155 mm, tolerance 0.108 mm, high quality.
Mesh 0.8 s, solve 1.2 s.

The -0.25 % is expected: the fixed face also stops lateral (Poisson)
contraction, which stiffens the bar slightly.

## What works, and how it must be called

| Call | Notes |
| --- | --- |
| `swApp.GetAddInObject("SldWorks.Simulation")` | Returns `None` when the add-in is not loaded. `swApp.LoadAddIn(<...>\Simulation\cosworks.dll)` loads it (status 0); takes ~4 s. |
| `addin.CosmosWorks`, `cw.ActiveDoc`, `doc.StudyManager`, `study.SolidManager`, `.LoadsAndRestraintsManager`, `.Mesh`, `.Results` | Properties (no parentheses). |
| `CreateNewStudy3(name, 0 static, 0 solid mesh, err)` | |
| `GetComponentAt(0, err)`, `GetSolidBodyAt(0, err)`, `SetLibraryMaterial(<full .sldmat path>, name)` | |
| `AddRestraint(0 fixed, faces, NULL_DISPATCH, err)` | |
| `AddForce3(1 normal, 0, -1, 0, 0, 0, [], [], False, False, 0, 0, 0 ucode, F, [1]*6, False, False, faces, NULL_DISPATCH, False, err)` | Normal force: `Ucode` 0, value in `TorqueNFVal`, `Comps` six 1.0s (per the API remarks). SI units (N). |
| `mesh.Quality = 1`; `GetDefaultElementSizeAndTolerance(0 mm, el, tol)`; `study.CreateMesh(0, el, tol)` | |
| `study.RunAnalysis()` | Returns 0 on success. |
| `results.GetMinMaxDisplacement(3 URES, 1, NULL_DISPATCH, 0 mm, err)` | Returns `(min_node, min, max_node, max)`. |
| `results.GetMinMaxStress(9 VON, 0, 1, NULL_DISPATCH, 3 N/mm2, err)` | Same shape. |

### Marshalling rules learned (the important part)

1. **ByRef out-parameters** (`ErrorCode`, element size, tolerance) must be
   passed as `VARIANT(VT_BYREF | VT_I4, 0)` / `VARIANT(VT_BYREF | VT_R8, 0.0)`
   and read back from `.value`. `pythoncom.Missing` is rejected by late
   binding ("PyOleMissing can not be converted to a COM VARIANT").
2. **Entity arrays** (`DispArray`) must be `VARIANT(VT_ARRAY | VT_VARIANT, [faces])`
   — the equivalent of VBA `Array(...)`. `VT_ARRAY | VT_DISPATCH` makes
   Simulation throw `RPC_E_SERVERFAULT` ("The server threw an exception");
   SOLIDWORKS survived it.
3. **Null reference geometry** is `VARIANT(VT_DISPATCH, None)`, same as the
   `SelectByID2` callout rule in CLAUDE.md.
4. **Zero-argument Simulation methods** (`RunAnalysis`, `GetDefaultMaterial`)
   need `_FlagAsMethod`; `sw_type_info` only knows the core SOLIDWORKS
   interfaces, so Simulation needs its own list (generate it from
   `Simulation\cosworks.tlb` with makepy, the same way).

## Issues found in the existing server (not simulation-specific)

- **Empty file-location settings.** This install has blank "Document
  Templates" and "Material Databases" locations, so `create_part` (no
  template) and `list_available_materials` fail. Both should fall back to
  `C:\ProgramData\SOLIDWORKS\SOLIDWORKS <year>\templates\Part.PRTDOT` and
  `<install>\lang\english\sldmaterials\*.sldmat`.
- **Material libraries are UTF-16.** Any code reading `.sldmat` must detect
  the BOM.
- **Stale COM handle** (CLAUDE.md runbook #3) hit in practice: the running
  MCP server returned "RPC server is unavailable" after SOLIDWORKS was
  reopened; the server needs a restart, or better, automatic reconnect.

## Reference material on this machine

- Simulation API help: `C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS\api\cworksapi.chm`
  (decompile with `hh.exe -decompile <dir> <copy-of-chm>`; contains full
  VBA/C#/VB.NET examples such as `Analyze_Part_Example_VB.htm`).
- Flow Simulation is installed (`C:\Program Files\SOLIDWORKS Corp\SOLIDWORKS Flow Simulation`)
  with its own API help — relevant for the later Flow phase.
- The online help (help.solidworks.com) is JavaScript-rendered and cannot
  be fetched by agents; use the local CHM.

## Implications for phase 1-2

- The `list_faces` tool is justified: picking faces by geometry (bounding
  box, area, planar) worked first time on this simple part and is the
  approach to generalise (surface type, normal, radius, adjacency).
- Simulation adapter code needs: add-in loading/licence check, a cosworks
  method-flag list, VARIANT helpers for out-params and entity arrays, and
  the same settle pause as other COM calls. It should route through
  `_handle_com_operation` so it stays on the connect thread.
- The two spike parts were left open, unsaved, with study `Spike_Static`
  in each; the Simulation add-in is now loaded in that SOLIDWORKS session.
