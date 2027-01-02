# COM API Pitfalls for LLM Agents

This page documents hard-won lessons from debugging the SolidWorks COM bridge.
If you are an AI coding assistant (Claude, GPT-4, Gemini, Copilot, etc.) working on this codebase,
**read this page before touching any COM-related code**.
Every entry below caused a real runtime failure that required hours to diagnose.

!!! tip "For LLM agents"
    The patterns here are not obvious from the SolidWorks API docs alone.
    They are the delta between "what the documentation says" and "what actually works"
    under pywin32 late-binding on SW 2025/2026.

!!! note "Using the server, not changing it?"
    This page is for changing the COM code. For how an agent should *use* the
    tools (build order, units, selection, known limits), see the
    [Agent Skill](agent-skill.md).

---

## 1. `SelectByID2` — `Callout` must be `VT_DISPATCH` null, not `None`

**Symptom:** `(-2147352571, 'Type mismatch.', None, 8)` when calling `SelectByID2`.

**Root cause:** The `Callout` parameter (8th argument, type `VT_DISPATCH`) expects a COM
null pointer, not a Python `None`. Python `None` marshals as `VT_NULL` which SolidWorks
rejects with `DISP_E_TYPEMISMATCH`.

**Fix:**

```python
import pythoncom
import win32com.client as _win32com

null_callout = _win32com.VARIANT(pythoncom.VT_DISPATCH, None)
model.Extension.SelectByID2(
    "", "EDGE", x, y, z,
    append, mark,
    null_callout,   # <- NOT plain None
    0,
)
```

**Applies to:** Every call to `SelectByID2` or `SelectByID` that doesn't need a real callout object.
The same issue occurs for `FACE`, `EDGE`, `VERTEX`, and other entity types.

---

## 2. `InsertFeatureChamfer` lives on `IFeatureManager`, not `IModelDocExtension`

**Symptom:** `<unknown>.InsertFeatureChamfer` error when calling through `model.Extension`.

**Root cause:** `InsertFeatureChamfer` (DISPID 83) is a method of `IFeatureManager`, not
`IModelDocExtension`. Routing it through `model.Extension` causes `DISP_E_MEMBERNOTFOUND`.

**Fix:**

```python
import math

fm = model.FeatureManager          # IFeatureManager (property access, no parens)
feature = fm.InsertFeatureChamfer(
    1,                             # Options
    1,                             # ChamferType = swChamferEqualDistance
    distance_m,                    # Width in metres
    math.pi / 4,                   # Angle (45 degrees)
    0.0,                           # OtherDist (unused for equal-distance)
    0.0, 0.0, 0.0,                 # VertexChamDist1, 2, 3 (unused)
)
```

**Applies to:** Any chamfer feature creation. Do not use `model.Extension.InsertFeatureChamfer`.

---

## 3. `ForceRebuild3` must run before coordinate-based edge/face selection

**Symptom:** `SelectByID2("", "EDGE", x, y, z, ...)` returns `False` even when the coordinate
is geometrically on an edge.

**Root cause:** After creating a feature (revolve, cut, extrude), the new edges are not
tessellated until the model is explicitly rebuilt. `SelectByID2` uses the tessellated mesh to
find nearby entities; without it, the edge does not exist in the selection index.

**Fix:** Call `ForceRebuild3(True)` before the first coordinate-based selection in any
feature operation:

```python
model.ForceRebuild3(True)   # True = top-level only (faster); False = deep rebuild
model.Extension.SelectByID2("", "EDGE", x, y, z, False, 0, null_callout, 0)
```

**Only needed once** per feature-creation sequence, before the first `SelectByID2` call.

---

## 4. `GetTessellation` is on `IFace2`, not on `IEdge`

**Symptom:** `<source>.GetTessellation` error when iterating `body.GetEdges()` and calling
`edge.GetTessellation(tol)`.

**Root cause:** `GetTessellation` is a method of `IFace2` (face objects), not `IEdge`.
Edge objects do not have a tessellation method accessible via late binding.

**What to use instead for edge sampling:** `IEdge.GetCurveParams2` (property, no parens) returns
`[t0, t1, ...]`; then use the `ICurve` returned by `IEdge.GetCurve` and call
`curve.Evaluate2(t, 0)` to sample points.

```python
params = edge.GetCurveParams2    # property — no ()
curve  = edge.GetCurve           # property — no ()
t0, t1 = float(params[0]), float(params[1])
pt = curve.Evaluate2((t0 + t1) / 2, 0)   # midpoint
```

But prefer `SelectByID2` with coordinates over body traversal — it is faster and more reliable.

---

## 5. Zero-arg COM methods accessed without `()` in late binding

**Symptom:** `TypeError: 'str' object is not callable` or `TypeError: 'tuple' object is not callable`.

**Root cause:** Under pywin32 late binding, zero-argument COM methods are returned as their
result value (property-style), not as callable objects. Calling `()` on the result tries to
invoke the returned value (a string, tuple, etc.) as a function.

**Examples:**

```python
# WRONG
title = model.GetTitle()     # TypeError: 'str' is not callable
params = edge.GetCurveParams2()  # TypeError: 'tuple' is not callable

# CORRECT
title = model.GetTitle       # returns the string directly
params = edge.GetCurveParams2    # returns the tuple directly
```

**Rule:** Any SW method with no parameters must be accessed **without** `()`.
The `sw_type_info.flag_methods` system handles which names are treated as methods vs properties.
Check `gen_py` (`IEdge`, `IModelDoc2`, etc.) to see whether a name is a `def` (method) or
in `_prop_map_get_` (property).

---

## 6. `FeatureChamfer(Width, Angle, Flip)` returns `int`, not `IFeature`

**Symptom:** Checking `if not feature:` fails even on success; `feature.Name` crashes.

**Root cause:** `IModelDoc2.FeatureChamfer(Width, Angle, Flip)` (DISPID 65583) returns
`VT_I4` (an integer): `1` on success, `0` on failure. It does **not** return an `IFeature`.
Code that treats the return value as a COM object will fail.

**Fix:** Use `IFeatureManager.InsertFeatureChamfer` (see pitfall #2) which returns a proper
`IFeature`. If you must use the `IModelDoc2` variant as a fallback, check the int:

```python
result_int = model.FeatureChamfer(width_m, math.pi / 4, False)
if not result_int:
    raise Exception("FeatureChamfer returned 0 (failure)")
# result_int is now 1 (truthy), not an IFeature
```

---

## 7. `IModelDoc2.FeatureFillet3` on SW 2025+ returns `int`, not `IFeature`

**Symptom:** `feature.Name` raises `AttributeError: int object has no attribute Name`.

**Root cause:** Starting with SW 2025 (major version ≥ 33), `IModelDoc2.FeatureFillet3`
returns `VT_I4` (1 = success, 0 = failure), not an `IFeature` dispatch object.
The older `IFeatureManager.FeatureFillet3` still returns `IFeature` on older builds.

**Fix:** Branch on SW major version:

```python
rev = adapter.swApp.RevisionNumber
major = int(str(rev).split(".")[0])

if major >= 33:
    result_code = model.FeatureFillet3(radius_m, True, 0, False, 0, 0, None, False, False)
    if not result_code:
        raise Exception("FeatureFillet3 returned 0")
    # No IFeature comes back: once GetFeatureCount has grown, read the new
    # feature (and its real name) with IModelDoc2.FeatureByPositionReverse(0)
else:
    feature = model.FeatureManager.FeatureFillet3(radius_m, 0, 0, 0, 0, ...)
    if not feature:
        raise Exception("FeatureFillet3 returned None")
    name = feature.Name
```

---

## 8. The `<unknown>.<Method>` error pattern

**Symptom:** Error message like `<unknown>.InsertFeatureChamfer` or `GetEdges.GetTessellation`.

**Root cause:** This is pywin32's error format when `IDispatch.GetIdsOfNames` returns
`DISP_E_MEMBERNOTFOUND` for a method name. It means you are calling a method on the **wrong COM
interface** — the COM object does not know that method name.

**The format:** `<ProgId>.<MethodName>` where `<ProgId>` is how pywin32 identified the object
(`<unknown>` if it has no registered ProgId, or a method name if the object was returned from a call).

**How to diagnose:**
1. Check the gen_py file for which class owns the method (search for `def MethodName`).
2. Confirm the class name printed near the `def` is the interface you are calling through.
3. If they differ, navigate through the correct property chain to reach the right interface.

---

## 9. `InsertRefPlane` for face sketches is more reliable than `SelectByID2 FACE`

**Symptom:** Sketch placed via `SelectByID2 FACE` fails after a parametric cut operation
because the face topology name has changed and the new face isn't found.

**Fix:** Create an offset reference plane from a named plane (e.g. Top Plane) and open a
sketch on that instead:

```python
top_plane = model.FeatureByName("Top Plane") or model.FeatureByName("Planta")
top_plane.Select2(False, 0)
# swRefPlaneReferenceConstraints_Distance = 8
offset_feat = model.FeatureManager.InsertRefPlane(8, offset_m, 0, 0.0, 0, 0.0)
offset_feat.Select2(False, 0)
sketch = model.SketchManager.InsertSketch(True)
```

See [`build_yoke_female_artifact.py`](../getting-started/tutorial-parts/build_yoke_female_artifact.py)
for a full working implementation.

---

## 10. `ThroughAll` vs `ThroughAllBoth` for mid-plane sketches

**Symptom:** A cut extruded from a mid-plane sketch (e.g. Top plane at Y=0) only cuts
in one direction, leaving half the material untouched.

**Root cause:** `swEndCondThroughAll` (value `1`) cuts only in Direction 1 from the sketch
plane. When the sketch is at Y=0 and the body extends from Y=-10 to Y=+10, Direction 1 goes
to Y=+10 but Direction 2 is not cut.

**Fix:** Pass `end_condition="ThroughAllBoth"`, or `"ThroughAll"` with
`both_directions=True`:

```python
await adapter.create_cut_extrude(
    ExtrusionParameters(end_condition="ThroughAllBoth")
)
```

The adapter builds this as a double-ended cut (`Sd=False`, `T1=T2=swEndCondThroughAll`).
A single-ended `FeatureCut4` with `T1=swEndCondThroughAllBoth` (value `9`) returns no
feature on SolidWorks 2026 for a valid closed sketch, so the adapter only tries it as a
fallback.

---

## 11. `GetType()` resolves as a property, not a method, on a freshly-fetched `ActiveDoc`

**Symptom:** `TypeError: 'int' object is not callable` when calling `document.GetType()` —
but the *identical* call on a document just returned by `OpenDoc6`/`NewDocument` works fine.
If this exception is caught by a broad `except Exception: return default` (e.g. this
codebase's `_attempt` helper), the failure is silent: the caller just sees `doc_type == 0`
and takes the wrong branch (e.g. treating an Assembly as unrecognized).

**Root cause:** Late-bound COM dispatch resolves an unknown member name speculatively —
sometimes as a callable method wrapper, sometimes by eagerly invoking it and returning the
*value* (property semantics). Which one you get depends on whether the specific dispatch
object has been flagged for its real interface via `sw_type_info.flag_doc`/`flag_methods`
(`_FlagAsMethod`). A document object returned directly by `OpenDoc6` in this codebase's
adapter is flagged immediately after open. A document re-fetched via `swApp.ActiveDoc` in a
later call (e.g. a resync-before-traversal step) is a **new, unflagged** dispatch wrapping
the same underlying document — `GetType` on it resolves as a property, and calling it with
`()` tries to call the returned `int`.

**Fix:** Never call a zero-arg accessor on a document/feature/component with bare
parentheses unless you know it has just been flagged. Route through the existing
`_get_attr_or_call(obj, "MethodName")` helper, which handles both property and method
resolution:

```python
doc_type = adapter._attempt(
    lambda: int(adapter._get_attr_or_call(document, "GetType") or 0), default=0
)
```

Found and fixed 2026-08-11 while verifying assembly-aware `list_features`
(`_FeatureSelectionService.list_features` in `pywin32_adapter.py`) against a live
SolidWorks session — see `openspec/changes/archive/2026-10-30-assembly-aware-list-features/`.

## 12. `IComponent2.GetModelDoc2` raises "Member not found" unless `IComponent2` is flagged first

**Symptom:** `pywintypes.com_error: (-2147352573, 'Member not found.', None, None)` when
calling `component.GetModelDoc2()` on an `IComponent2` object returned by
`IAssemblyDoc.GetComponents`, even though `getattr(component, "GetModelDoc2", None)`
returns something that looks callable.

**Root cause:** Same late-binding ambiguity as #11 and #5, but manifesting as a COM error
instead of a Python `TypeError`: dynamic dispatch returns a speculative callable wrapper for
an attribute name it hasn't resolved a real DISPID for yet, and that wrapper only fails once
actually invoked. `IComponent2` is never flagged anywhere else in the traversal — components
come from `GetComponents`, not from `flag_doc` (which only knows about document-level
interfaces: `IPartDoc`/`IAssemblyDoc`/`IDrawingDoc`).

**Fix:** Flag the component for `IComponent2` before calling any of its methods:

```python
sw_type_info.flag_methods(component, "IComponent2")
resolved_doc = adapter._get_attr_or_call(component, "GetModelDoc2")
```

Found and fixed 2026-08-11 alongside #11, in the same live-verification pass. Before this
fix, every component in a real assembly resolved as `UnresolvedComponent` — the traversal
logic itself was correct (confirmed by unit tests against mock COM fakes), but nothing had
ever exercised it against a real, unflagged `IComponent2` dispatch until then. A reminder
that mock-adapter tests validate the *shape* of a fix, not COM binding behavior itself.

---

## 13. `ToolsCheckInterference2` cannot report a result under late binding

**Symptom:** the call either raises, or succeeds while telling you nothing — both
out-parameters come back `None` on an assembly that visibly interferes.

**Root cause:** `IAssemblyDoc::ToolsCheckInterference2` is declared `Sub` — it returns
nothing — and reports through two `ByRef` out-parameters, `PComp` and `PFace`. Under
pywin32 late binding there is no call form that populates them. Every variant, measured
against a two-component assembly built from the same part twice:

| Call form | Result |
|---|---|
| `pythoncom.Missing` for both out-params | `TypeError: Objects of type 'PyOleMissing' can not be converted to a COM VARIANT` |
| three arguments, out-params omitted | `com_error: (-2147352561, 'Parameter not optional.', None, None)` |
| plain Python `None` for both | `com_error: (-2147352571, 'Type mismatch.', None, 4)` |
| `VARIANT(VT_BYREF \| VT_ARRAY \| VT_DISPATCH, None)` | `com_error: (-2147352571, 'Type mismatch.', None, 4)` |
| component array as `LpComponents` | `com_error: (-2147417851, 'The server threw an exception.', None, None)` |
| `VARIANT(VT_BYREF \| VT_VARIANT, None)` for both | **accepted** — returns `None`, and `PComp.value` / `PFace.value` are both `None`, for an interfering *and* a non-interfering assembly alike |

The last row is the dangerous one: nothing raises, so it reads as a clean result.

**The mistake this invites:** treating the return value as a count.

```python
# WRONG — ToolsCheckInterference2 is a Sub; there is no return value to read.
raw = model.ToolsCheckInterference2(0, None, coincident, missing, missing)
count = int(raw[0]) if raw else 0     # -> 0, i.e. "no interference", always
```

An inspection routine that always answers "nothing found" is worse than one that
refuses, because a caller has no way to tell the two apart.

**Fix:** use the interference-detection manager instead. `GetInterferenceCount` is an
ordinary return value, so `0` is a measurement rather than a swallowed failure:

```python
manager = sw_type_info.flagged(
    assembly.InterferenceDetectionManager, "IInterferenceDetectionMgr"
)
manager.TreatCoincidenceAsInterference = False
manager.IncludeMultibodyPartInterferences = True
try:
    count = int(manager.GetInterferenceCount() or 0)
    interferences = manager.GetInterferences() if count else None
finally:
    manager.Done()      # leaves the assembly out of interference-display mode
```

Measured on the same two assemblies: two coincident copies of a 32000 mm³ block gave
`GetInterferenceCount() -> 1` and `GetInterferences()` a 1-tuple; moving one copy 100 mm
away gave `0` and `None`.

Call `Done()` from a `finally` — a failed read otherwise leaves the assembly in
interference-display mode.

Found 2026-08-14 while implementing `check_interference` against a live SolidWorks 2025
session (gen_py wrapper `83A33D31-…x0x33x0`).

---

## 14. `IInterference.Components` is a property, not a method

**Symptom:** `AttributeError: GetInterferences.GetComponents`, or
`com_error: (-2147352562, 'Invalid number of parameters.', None, None)` from
`IGetComponents`.

**Root cause:** `IInterference` exposes its components as the **property**
`Components`. There is no `GetComponents()` on the interface at all, and
`IGetComponents(n)` — which the type library declares as taking a component count —
rejects that argument. Same late-binding member ambiguity as #5, reached from the
opposite direction.

**Fix:**

```python
item = sw_type_info.flagged(raw_interference, "IInterference")

volume_m3 = item.Volume                 # property, cubic metres
component_count = item.GetComponentCount()   # method, takes ()
components = item.Components            # property — no (), and not GetComponents()

for component in components:
    name = sw_type_info.flagged(component, "IComponent2").Name2
```

`Volume` is worth reading: it is the overlap volume in cubic metres and makes an
independent check possible. Two exactly coincident copies of a 32000 mm³ part reported
`3.2000000000000005e-05` m³ — the whole part volume, as it must be.

Found 2026-08-14 alongside #13.

---

## 15. Default template slots are 8, 9 and 10 — slots 0–3 are empty

**Symptom:** `NewDocument` fails, or a new-document helper reports "failed to create"
with no further detail.

**Root cause:** `ISldWorks::GetUserPreferenceStringValue` returns an empty string for the
low slot numbers on SW 2025. Code that reads slot `0` or `1` for a template path passes
`""` straight into `NewDocument`, and every operation downstream of it fails at the first
step. Measured on SW 2025:

| Slot | Value |
|---|---|
| 0, 1, 2, 3 | `''` (empty) |
| 6 | `…\SOLIDWORKS 2025\templates\` (directory) |
| 7 | `…\lang\english\sheetformat` (directory) |
| **8** | `…\templates\Part.prtdot` |
| **9** | `…\templates\Assembly.asmdot` |
| **10** | `…\templates\Drawing.drwdot` |

**Fix:** probe the document-specific slot first and fall back, and check the extension
and that the file exists rather than trusting the first non-empty string:

```python
for index in (10, 1, 0, 2, 3):        # drawing; use (8, …) part, (9, …) assembly
    template = app.GetUserPreferenceStringValue(index)
    if template and template.lower().endswith(".drwdot") and os.path.exists(template):
        break
else:
    raise Exception("No drawing template configured in SolidWorks")
```

A fallback of the form `GetUserPreferenceStringValue(0).replace("Part", "Drawing")` is
worth calling out as a trap: on SW 2025 slot 0 is empty, so the replace runs on `""` and
produces `""`, and the failure surfaces far from its cause.

Found 2026-08-14 while implementing drawing-view placement against live SolidWorks 2025.

---

## 16. `AddComponent5` places nothing unless the component document is already loaded

**Symptom:** the call returns a component object, the assembly is unchanged, and nothing
raises.

**Root cause:** two independent failures that look identical.

1. The component document must be open in memory before it can be inserted. `OpenDoc6`
   has to run first.
2. `OpenDoc6`'s `errors`/`warnings` out-parameters must be **byref VARIANTs**. Passing
   `pythoncom.Missing` makes it return `None`, the document stays unloaded, and every
   `AddComponent` overload then does nothing — while still handing back a component
   object, so the return value looks like success. (Runbook item 1 in `CLAUDE.md` at the
   repository root recommends `pythoncom.Missing` for `OpenDoc6`; that works for opening a
   document to read it, but not on this path.)

A third cause produces the same silence: SolidWorks refuses to insert a part with no
solid body, again without raising.

**Fix:** load first with byref out-params, then verify by component count rather than by
the return value:

```python
def _byref_int():
    return win32com.client.VARIANT(pythoncom.VT_BYREF | pythoncom.VT_I4, 0)

opened = app.OpenDoc6(path, doc_type, 1, "", _byref_int(), _byref_int())
if not opened:
    raise Exception(f"Could not load {path!r} — OpenDoc6 returned nothing.")

before = len(assembly.GetComponents(True) or ())
assembly.AddComponent5(path, 0, "", False, "", x_m, y_m, z_m)
after = len(assembly.GetComponents(True) or ())
if after <= before:
    raise Exception("Component was not inserted — check the part has a solid body.")
```

Found 2026-08-14 while implementing assembly component insertion against live
SolidWorks 2025.

---

## 17. Use `AddMate5` on SW 2025, not `AddMate3`

**Symptom:** older mate examples and third-party plans call `IAssemblyDoc::AddMate3`.

**What works:** `AddMate5` — 15 arguments, with `ErrorStatus` as a byref out-parameter
(use the same `_byref_int()` helper as #16). Verified live on SW 2025 by confirming the
mate moved geometry, not by its return value: snapshot every component's
`IComponent2::Transform2` before and after and compare. SolidWorks accepts a mate it then
ignores, so the return value alone does not tell you whether anything moved.

Found 2026-08-14 while implementing assembly mates against live SolidWorks 2025.

---

## 18. `InsertModelAnnotations3` inserts nothing — resolved

**Status: resolved 2026-10-17 on SW 2025.** Live-verified working sequence (used by
`insert_model_dimensions` in `adapters/solidworks/documentation.py`), per view:

1. `IDrawingDoc::ActivateView(name)`, `ClearSelection2(True)`
2. `SelectByID2(name, "DRAWINGVIEW", 0, 0, 0, False, 0, <VT_DISPATCH null>, 0)` (see #1)
3. `InsertModelAnnotations3(0 /* FromEntireModel */, 32768 | 131072 /* MarkedForDrawing |
   HoleWizardLocations */, False /* AllViews */, False, False, False /* UsePlacementInSketch */)`

`UsePlacementInSketch=False` is the ingredient: with it `True` SolidWorks copies sketch
positions, which on a drawing view lands every dimension *inside* the view outline, on
the part. Judge success from `IView::GetDisplayDimensionCount()` before/after, never from
the return value. Calling per view also imports the same model dimension into several
views; delete repeats (see #30) so each dimension appears once.

The original investigation, kept for reference:

**Symptom:** `IDrawingDoc::InsertModelAnnotations3` returns `None` and no dimensions
appear, on a drawing view of a part that carries a real sketch dimension.
`IView::GetDisplayDimensionCount()` stays `0`.

**What was tried**, all on SW 2025, all returning `None`:

- `Types` as `swInsertDimensions` (8) and as `swInsertDimensionsMarkedForDrawing` (32768),
  and the two OR'd together
- `AllViews` both `True` and `False`
- with the view selected via `SelectByID2(name, "DRAWINGVIEW", …)` — using a
  `VT_DISPATCH` null callout per #1, which is what makes the selection return `True` —
  and then activated with `ActivateView`, following the sequence in the official example
- against both a `*Front` and a `*Top` view, in case the dimension's sketch plane could
  not be shown in the chosen view
- against a part with an explicit sketch dimension added through
  `ISketchManager`, not just an undimensioned profile
- after `ForceRebuild3(True)`
- called raw rather than through a helper that swallows exceptions, confirming it
  genuinely returns `None` rather than raising

**Do not** infer a count from the return value if you get one: the method returns an
**array of inserted `IAnnotation` objects**, so `int(result)` is meaningless and
`len(result)` is the count. A reference implementation read it as an integer and
therefore always computed `0`.

Found 2026-08-14 while implementing drawing annotation against live SolidWorks 2025.

---

## 19. `IModelDoc2.FeatureChamferType` is a silent no-op — feature-count change is not proof of success

**Symptom:** The call returns cleanly (no exception, `VT_VOID`), a real feature named
e.g. `"Chamfer1"` of type `"Chamfer"` appears in the tree, unsuppressed, no error code —
but the model's geometry is byte-identical. No material was actually removed.

**Root cause:** `IModelDoc2.FeatureChamferType(ChamferType, Width, Angle, Flip, OtherDist,
VertexChamDist1, VertexChamDist2, VertexChamDist3)` (DISPID 65888) matches its documented
signature exactly — parameter count, order, and COM types (`VT_I2`, `VT_R8`, `VT_BOOL`) all
check out against the live type library. The edge selection beforehand is also confirmed
correct (`SelectionManager.GetSelectedObjectCount2(-1) == 1` immediately before the call).
The call still does not cut anything. This was confirmed live on SW major 34 (SW2026);
whether it's broken on every "2025+" build or just this one is unknown.

This is a sharper version of pitfall #6/#7's "int, not IFeature" problem: those return an
int you can at least check for `0`/failure. `FeatureChamferType` returns nothing to check
at all, so **"the call didn't raise and the feature count went up" is not evidence the
operation did what it claims.** A reference implementation used exactly that heuristic
(`count_after > count_before`) and reported "success" on every call, always with zero
volume removed.

**Fix:** Use `IFeatureManager.InsertFeatureChamfer` (pitfall #2) unconditionally — do not
version-branch to `FeatureChamferType` at all. Verified on the same SW major 34 install to
actually remove material:

```python
feature = model.FeatureManager.InsertFeatureChamfer(
    1,           # Options
    1,           # ChamferType = equal distance
    width_m,
    math.pi / 4,
    0.0, 0.0, 0.0, 0.0,
)
if not feature:
    raise Exception("InsertFeatureChamfer returned None")
```

**How this was actually confirmed** — feature-tree inspection was not enough; the
diagnostic that caught it compared `IModelDoc2.Extension.CreateMassProperty().Volume`
immediately before and after the call:

```python
mp_before = await adapter.get_mass_properties()
# ... make the FeatureChamferType call ...
mp_after = await adapter.get_mass_properties()
assert mp_after.data.volume < mp_before.data.volume  # was NOT true for FeatureChamferType
```

**General lesson:** for any feature-creation call whose only observable signal is "did the
feature count change" or "did it raise," verify with a geometry-level check (mass
properties volume, or a screenshot) at least once against real SolidWorks before trusting
it. A feature appearing in the tree is necessary but not sufficient evidence the operation
actually did anything.

Found 2026-09-18 while adding a live regression test for the `add_chamfer` MCP tool
against the M4 heat-set-insert coupon (see `tests/live/test_live_sw_add_chamfer_tool.py`).

---

## 20. `SelectByID2` coordinate-based EDGE selection can silently resolve to the *wrong* edge at a shared face boundary — select the FACE instead

**Symptom:** `SelectByID2("", "EDGE", x, y, z, ...)` returns `True` (a "successful" selection),
and the resulting chamfer/fillet reports success with a real volume change — but it's the
*wrong* edge. Worse than pitfall #19: there is no error, no zero-volume tell, nothing to
catch by checking "did the operation report success."

**Root cause:** A point that sits exactly on the boundary shared by two entities — e.g. a
hole's rim edge, which lies exactly in the plane of the flat face it opens into — is
ambiguous input to SolidWorks' nearest-entity resolution. On one part, at one rebuild state,
it may resolve to the hole's circular rim; after literally any other feature is added
earlier in the tree (changing internal tessellation/entity ordering), the exact same
coordinate can resolve to a different, unrelated edge instead (confirmed live: a block's
30mm straight outer edge, ~12mm away in-plane from the intended hole).

**How this was actually caught** — not by checking success/failure, and not by checking
"was some volume removed" (a wrong-edge chamfer still removes real volume). It required
computing the *expected* volume for the specific edge being targeted and comparing:

```python
# Expected volume removed chamfering a circular edge of radius r by width w:
expected_hole_rim = math.pi * (((r + w) ** 3 - r**3) / 3.0 - r * r * w)   # ≈ 2.29 mm³ for r=2.75, w=0.5

# Expected volume removed chamfering ONE straight edge of length L by width w:
expected_straight_edge = 0.5 * w * w * L                                   # = 3.75 mm³ for L=30, w=0.5

# Measured delta matched expected_straight_edge almost exactly (3.7500 mm³) —
# proof the "hole rim" coordinate had actually chamfered the block's outer
# edge instead, despite SelectByID2 returning True and a real Chamfer1
# feature with plausible-looking volume appearing in the tree.
```

A generic feature-defintion inspection (`IFeature.GetDefinition()`) returned `None` for
this feature type under late binding and wasn't useful here — the geometric volume
comparison was the only thing that actually caught it.

**Fix:** For any edge that sits on a shared/ambiguous boundary (a hole's rim flush with a
face, two coplanar edges, etc.), select the **face** instead of hunting for the edge by
coordinate. `InsertFeatureChamfer`/`FeatureFillet3` accept a face selection and apply to
every edge bounding that face — for a hole, that's exactly its one rim edge; for a larger
face, it's every edge on its boundary in one call. A point well inside a face's interior
has no equivalent boundary ambiguity:

```python
model.Extension.SelectByID2("", "FACE", x, y, z, False, 0, null_callout, 0)
feature = model.FeatureManager.InsertFeatureChamfer(1, 1, width_m, math.pi / 4, 0.0, 0.0, 0.0, 0.0)
```

This project's adapter (`_parse_edge_spec` in `features.py`) now supports a `"face:x,y,z"`
prefix in `add_chamfer`/`add_fillet`'s `edge_names` for exactly this reason — prefer it
over a coordinate that lands on a shared boundary.

**General lesson:** "the operation reported success and did something plausible" is still
not proof it did the *intended* thing when the target was selected by nearest-point
coordinate. If the edge/face could plausibly be confused with a neighbor (shared boundary,
similar size, similar location), verify against a geometry-derived expected value, not just
a before/after delta.

Found 2026-09-18, same investigation as pitfall #19, after fixing that bug and finding this
second, independent one immediately behind it.

---

## 21. `SaveBitmapWithVariableSize` captures whatever MDI window is frontmost, not the COM object it's called on

**Symptom:** `export_image` reports success and writes a real image file, but the picture is
of a *different* open SolidWorks document than the one the adapter targeted — e.g. the
user's unrelated real project, captured instead of the script's own test part.

**Root cause:** `IModelDoc2::SaveBitmapWithVariableSize` / `IModelView2::SaveBitmapWithVariableSize`
render the currently-visible MDI child window inside the SW frame, not necessarily the
document identified by the COM object the method is invoked on. `swApp.Frame.SetFocus()`
only focuses the top-level SW application window — it does nothing to select *which* of
several open document tabs/windows is the active one. If the user has clicked into a
different document in the SW UI between when the adapter captured its `currentModel`
reference and when `export_image` actually runs, the bitmap comes from whatever they were
last looking at, silently, with no error.

**Fix:** explicitly activate the target document's own window with `ISldWorks::ActivateDoc3`
before capturing, using its title (not path):

```python
title = target_doc.GetTitle()
swApp.ActivateDoc3(title, False, 0, byref_long_out_param)
swApp.Frame.SetFocus()
# ... then capture (SaveBMP; SaveBitmapWithVariableSize does not exist, see #34)
```

`export_image` in `pywin32_adapter.py` now does this unconditionally before every capture.

**General lesson:** a COM method called "on" a specific document object is not guaranteed to
operate on that document if the underlying operation is actually frame/window-scoped rather
than document-scoped. When in doubt, activate the document explicitly first rather than
trusting that holding a reference to it is enough.

Found 2026-09-18, flagged during the add_chamfer live demo (screenshot twice showed the
user's real project instead of the test coupon) but not fixed at the time; fixed in a
follow-up pass the same day.

---

## 22. `add_fillet`/`add_chamfer` unconditionally cleared the user's live UI selection, even with `edge_names=[]`

**Symptom:** The user hand-selects several edges in the SolidWorks UI (e.g. the outer edges
of a block plus a hole rim) and asks for a fillet on "the edges I have selected" — the
resulting fillet only covers one of them (typically whichever edge SW's own no-selection
fallback happened to land on), not the full set the user picked.

**Root cause:** `_add_fillet_impl`/`_add_chamfer_impl` called
`adapter.currentModel.ClearSelection2(True)` *unconditionally* at the top of the operation,
before checking whether `edge_names` was even non-empty. `edge_names=[]` is documented as
"use the current selection / fillet all edges", but the unconditional clear wiped out
exactly the selection that meant "use the current selection" — by the time `FeatureFillet3`
ran, nothing was selected at all, so SW fell back to its own all-edges (or first-found-edge)
behavior instead of the user's actual picks.

**Fix:** only clear and rebuild the selection when `edge_names` is non-empty — i.e. when the
caller is explicitly naming edges/faces to select. An empty list now leaves whatever is
already selected in the live UI completely untouched:

```python
if edge_names:
    model.ClearSelection2(True)
    for name in edge_names:
        ...  # SelectByID2 / _select_edge_by_coord as before
# else: fall through to FeatureFillet3/InsertFeatureChamfer on the existing selection
```

Combined with `get_selected_entities` (added the same day — see the selection mixin), this
gives a coordinate-free path for "operate on exactly what the user selected": read the
selection to show the agent what's there, then call `add_fillet(radius, edge_names=[])`
without ever re-selecting anything, sidestepping the coordinate-ambiguity bugs in #20
entirely for this case.

**General lesson:** a "no-op" input value (empty list, `None`, etc.) can still trigger a
side-effecting call earlier in the function. Audit unconditional setup/teardown calls
(`ClearSelection2`, `EditRebuild3`, etc.) against every branch that follows, not just the
branch you're currently changing.

Found and fixed 2026-09-18.

---

## 23. `get_mass_properties`'s `ForceRebuild3` call silently clears the live UI selection

**Symptom:** A workflow that reads the current selection, measures something (e.g. mass
properties, for a before/after volume comparison), then acts on "the current selection"
(e.g. `add_fillet(edge_names=[])`, see pitfall #22) ends up creating an empty/near-empty
feature — the measurement step ran *between* reading the selection and using it, and wiped
it out.

**Root cause:** `get_mass_properties`'s `_get()` closure (`solidworks/io.py`) starts with
`adapter.currentModel.ForceRebuild3(False)`. Forcing a model rebuild is a well-known
selection-clearing operation in SolidWorks — the tessellation/topology being regenerated
invalidates any transient entity selection, so `ForceRebuild3` silently deselects everything
in the live UI as a side effect of "just measuring."

**Fix:** don't call `get_mass_properties` (or anything else that rebuilds the model) between
reading a selection you intend to reuse and acting on it. If you need a before/after volume
comparison around a selection-consuming operation, take the "before" measurement *first*,
before ever reading the selection with `get_selected_entities`, not immediately before the
feature call.

**General lesson:** a "read-only sounding" diagnostic call (measuring mass properties) can
still mutate transient UI state (selection) as an incidental side effect of a step it needs
internally (forcing a rebuild for accurate measurements). When chaining "read selection →
act on selection," audit every call placed in between for rebuild/regenerate semantics, not
just calls that obviously write geometry.

Found 2026-09-18 while live-verifying the pitfall #22 fix: a `get_mass_properties` call placed
between reading a 4-edge UI selection and calling `add_fillet(edge_names=[])` cleared the
selection, and the resulting fillet reported "success" with a real feature name but removed
0.0000 mm³ — the same silent-success shape as pitfall #19, but here caused by test-script
ordering rather than a product bug in `add_fillet` itself.

---

## 24. `IEntity.Select4` needs a real `SelectData` — `None` is a type mismatch

**Symptom:** `edge.Select4(False, None)` raises `(-2147352571, 'Type mismatch.', None, 2)`
and nothing is selected.

**Root cause:** the second parameter is an `ISelectData` dispatch. Python `None`
marshals as `VT_NULL`, which SolidWorks rejects — the same family as pitfall #1
(`SelectByID2`'s `Callout`).

**Fix:** create one from the selection manager and reuse it for every entity:

```python
sel_mgr = model.SelectionManager            # flag CreateSelectData / GetSelectedObjectCount2
data = sel_mgr.CreateSelectData()
model.ClearSelection2(True)                 # unless appending
for edge in face.GetEdges():                # flag Select4 on each edge
    edge.Select4(True, data)                # True = append to the set being built
```

Also note, from the same investigation: every `IBody2`/`IFace2`/`IEdge`/`ICurve`
dispatch must be method-flagged (pitfall #5) — unflagged, `GetEdges`/`GetArea`/
`IsPlane` return their *value* (`'tuple' object is not callable`) and `GetSurface`
is `Member not found`. `IFace2.Normal` is a property and is `[0, 0, 0]` for
non-planar faces; a full-circle edge (hole rim) has no start/end vertex, so describe it
with `ICurve.CircleParams` (`[cx, cy, cz, ax, ay, az, radius]`, metres).

Found 2026-10-13 building `select_face_edges` (#106).

---

## 25. Array/bool out-parameters (`GetWhatsWrong`, `GetErrorCode2`) need byref VARIANTs

**Symptom:** `ext.GetWhatsWrong()` and `feature.GetErrorCode2()` raise
`'Parameter not optional.'`; passing `pythoncom.Missing` raises
`Objects of type 'PyOleMissing' can not be converted to a COM VARIANT`.

**Fix:** pass byref VARIANTs and read `.value` afterwards (works under forced late
binding — no early-bound wrapper needed, and `makepy` cannot auto-generate one for these
objects anyway):

```python
from win32com.client import VARIANT
import pythoncom

feats, codes, warns = (VARIANT(pythoncom.VT_BYREF | pythoncom.VT_VARIANT, None) for _ in range(3))
ext.GetWhatsWrong(feats, codes, warns)        # feats.value: tuple of IFeature, codes.value: swFeatureError_e
is_warning = VARIANT(pythoncom.VT_BYREF | pythoncom.VT_BOOL, False)
code = feature.GetErrorCode2(is_warning)      # is_warning.value: bool
```

`_byref_variant()` / `_byref_bool()` in `solidworks/io.py` build these (with a
non-pywin32 fallback). `swFeatureError_e` values are generated from `swconst.tlb` by
`scripts/gen_sw_feature_errors.py` — never hand-type them (see #60).

**Gotchas observed:** an extrude whose sketch was emptied reports code `1`
(`swFeatureErrorUnknown`), so the code alone is often unhelpful — `rebuild_model` falls
back to the feature type and checks parent sketches for zero segments. And setting a
fillet's radius dimension to an impossible value (30 / 200 mm on a 10 mm block) via
`SetSystemValue3` + `EditRebuild3` produced **no** reported rebuild error at all.

Found 2026-10-13 building `rebuild_model` diagnostics (#106).

---

## 26. SolidWorks 2026 SP04 (3DEXPERIENCE) crashes in its idle-time CommandManager refresh

- **Signature:** SolidWorks dies during or right after an ordinary call
  (`CreateLine`, `CloseDoc`, ...); the client gets RPC `0x800706BE`. The
  journal (`%APPDATA%\SolidWorks\SOLIDWORKS 2026\swxJRNL.BAK` after a
  restart) ends with a stack trace in SolidWorks' own idle loop:
  `CAmApp::OnIdle` -> `swCMBar::SetAnalysisPreparationTabVisibility` ->
  `uiBlockMan_c::isPartialModify` -> `uiModelDoc_c::conditionalBlockCmd`.
  Windows Error Reporting records nothing.
- **Not our code:** `main` crashes identically, and a COM trace showed the
  feature branch sending byte-identical calls. Not a leak (memory/GDI flat).
- **When:** nearly every crash landed 2-5 minutes after SolidWorks launched,
  while 3DEXPERIENCE finishes signing in and re-lays-out its role-based
  CommandManager tabs, combined with back-to-back API calls.
- **What works (2026-10-20):** the full live regression file ran clean on a
  warmed-up session at 1 s per call, 2.5 s per document open/create/close and
  8 s between tests. `_handle_com_operation` now pauses after every operation
  (`SOLIDWORKS_MCP_COM_SETTLE_SECONDS`, default 0.25;
  `SOLIDWORKS_MCP_DOC_SETTLE_SECONDS`, default 1.0). The live suite applies the
  slower values and waits until SolidWorks is `SW_TEST_WARMUP_SECONDS` (480)
  old before its first test.
- **Did not help:** `ISldWorks.CommandInProgress` (crashed sooner),
  `SketchManager.AddToDB`, leaving sketch-edit mode before `CloseDoc`,
  unloading the 3DEXPERIENCE add-ins, resetting SolidWorks settings, hidden
  background mode (`DocumentVisible(False)` stops sketch creation entirely),
  and restarting SolidWorks every N documents (the 3DEXPERIENCE edition will
  not relaunch from `sldworks.exe` directly).
- **Harness rule:** after a crash, `connect()` would COM-launch a bare
  `SLDWORKS.exe -Embedding` per test and crash it again. The live fixtures now
  stop the run when SolidWorks is not running. Use `-x` for live runs.

## 27. `ICustomPropertyManager::Get6` raises "Parameter not optional"; `GetNames` is a property

Under late binding `Get6(name, False)` raises `(-2147352561, 'Parameter not optional.')`
because of its four out-parameters, and `Get5`/`Get4`/`GetAll3` do the same. `Get(name)`
returns the stored text. `GetNames` comes back as a tuple *property*, so calling it raises
`'tuple' object is not callable`; read it with `_get_attr_or_call`.

## 28. `IDimension::FullName` includes the document: `D1@Sketch1@Part1.Part`

The trailing `@<document title>` is not part of the name `IModelDoc2::Parameter` (behind
`set_dimension`) accepts. Strip the last segment when it contains a `.`.

## 29. `swFileLocationsMaterialDatabases` lists only the custom material folders

`GetUserPreferenceStringValue(28)` returned `""` on a SW 2025 install whose libraries
exist, and only `C:\ProgramData\SolidWorks\SOLIDWORKS 2026\Custom Materials`
(one material) on SW 2026: it lists the folders the user added, never the built-in
library. Always read the built-in folder as well: `<GetExecutablePath() folder>\lang\<GetCurrentLanguage()>\sldmaterials`
(`GetExecutablePath` may include the `.exe`; take its folder). The `.sldmat` files are
UTF-16 XML: `<classification name>` elements holding `<material name>` children.

## 30. `IAnnotation::Select3` selects nothing under late binding

`Select3(False, <VT_DISPATCH null>)` returns `False` and `Select3(False, None)` raises a
type mismatch. To delete a drawing dimension, take
`IDisplayDimension::GetNameForSelection()` (e.g. `D1@Sketch1@Part1-2@Drawing View2`),
`SelectByID2(that, "DIMENSION", …)`, then `IModelDocExtension::DeleteSelection2(0)`.

---

## 31. `IView.Position = (x, y)` silently moves the view to x ≈ 1e-310

**Symptom:** Setting a drawing view's `Position` from a Python tuple returns cleanly, but
reading it back gives `(6.95e-310, y)`: x is garbage, so the view lands off the left edge
of the sheet. Any layout code that trusts the assignment then "fixes" overlaps by
shrinking the scale, forever.

**Fix:** pass an explicit `win32com.client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_R8,
[x, y])`, then read `Position` back to confirm. The same applies to `IView.ScaleRatio`.
Live-verified on SW 2025 (`_double_array` / `_set_view_position` in
`adapters/solidworks/drawing_standard.py`).

---

## 32. New drawings can block every COM call behind a "Sheet Format/Size" dialog

When the drawing template has no sheet format, `NewDocument` opens a modal *Sheet
Format/Size* dialog and every later COM call hangs until a person dismisses it. Turn off
`swDrawingShowSheetFormatDialog` (user-preference toggle **353**) around `create_drawing`,
restore it after, then apply a format with `IDrawingDoc::SetupSheet5`. Find the `.slddrt`
through `swFileLocationsSheetFormat` (string preference 7); on a default install the files
live under `C:\ProgramData\SOLIDWORKS\SOLIDWORKS <year>\lang\<language>\sheetformat`,
not under the install folder.

---

## 33. `CreateMassProperty().Volume` is empty while a sketch or plane is selected

`IModelDocExtension::CreateMassProperty` computes for the current selection. With a
sketch selected (the state every extrude, revolve and cut runs in) its `Volume` came back
unreadable both before and after the feature on SW 2026, so a before/after comparison
saw nothing. `get_mass_properties` hides this with `ForceRebuild3`, which clears the
selection (#23). To read a part's volume without touching the selection, sum
`IBody2::GetMassProperties(density)[3]` (m³) over `IPartDoc::GetBodies2(swSolidBody,
False)`. `GetBodies2` answers null, not an empty array, on a part with no bodies yet:
treat null without an exception as zero bodies.

`IBody2::GetExtremePoint(dx, dy, dz, x, y, z)` with byref-double out-params worked as
written under late binding, giving exact sizes on a Ø20 cylinder where `GetPartBox`
agreed. Both live-verified 2026-10-30 (`get_model_geometry_summary` in
`adapters/solidworks/io.py`, `tests/live/test_live_sw_verify_model.py`).

---

## 34. Coordinate picks, face fillets, and image size: three silent no-ops

**`SelectByID2("", "EDGE", x, y, z, ...)` picks along the view direction.** It is a
screen pick through the point, not "the edge nearest the point": on a 12 mm plate seen
from the front, the midpoint of an edge at z=-6 selected the matching edge at z=+6 in
front of it. A 28-edge fillet missed 4 back edges this way, reporting success. Coordinate
specs are now resolved by walking `IPartDoc::GetBodies2` → `IBody2::GetEdges` /
`GetFaces` and taking the entity with the smallest distance from the point to
`IEdge::GetClosestPointOn` / `IFace2::GetClosestPointOn` (first three values), then
`IEntity::Select4(append, SelectData)` with `SelectData.Mark` set. A point more than
0.5 mm from every edge is refused instead of picking a neighbour. Vertices are not walked:
a corner lies on its edges at distance 0, so the walk would pick an edge (opposite corners
of a 40×20×12 block measured 44.72 mm, edge to edge, instead of 46.19 mm). A `VERTEX`
spec keeps the `SelectByID2` pick.

**`IModelDoc2::FeatureFillet3` (SW 2025+) returns non-zero for a selected face but builds
nothing**: no feature, no volume change. Select the face's edges (`IFace2::GetEdges`)
instead. Its return code proves nothing either way, so `add_fillet` checks that
`GetFeatureCount` grew and that the volume changed.

**`SaveBitmapWithVariableSize` does not exist** in the SW 2026 type library, and neither
does `IModelView::ZoomToFit`; `export_image` silently fell through to `SaveAs3`, which
always writes the window's size. `IModelDoc2::SaveBMP(path, width, height)` renders at a
given size but keeps the window's framing, so render at the window's aspect
(`IModelView.FrameWidth` / `FrameHeight`) and pad out to the requested size. Zoom is
`IModelDoc2::ViewZoomtofit2` (lower-case "tofit"; `ViewZoomToFit2` is not in the method
map, so late binding treats it as a property read).

`SolidWorksFeaturesMixin.add_fillet`, `_BodyEntityPicker` in `adapters/solidworks/features.py`
and `_save_screenshot_sized` in `pywin32_adapter.py`. Live-verified on SW 2026,
2026-10-31.

---

## 35. One-way `FeatureCut4`: `Sd` means "single direction", and the normal may point away

**Symptom:** a blind or Through All `create_cut_extrude` returns no feature and no COM
error.

**What the arguments do** (probed live on SW 2026, 2026-11-01, one fresh part per case):

- `Sd` (1st argument) is "single direction". `True` cuts Direction 1 only. `False`
  also cuts Direction 2 with `T2`/`D2`; with `D2=0` that second side has zero depth.
- Direction 1 follows the sketch plane's normal; `Dir` (3rd argument) reverses it.

| Ø5.5 × 6 mm hole, Top Plane sketch under a block extruded up from Top | Result |
|---|---|
| `Sd=False`, `D2=0` (what the adapter sent on SW 2025+ since 69d3dbd) | no feature |
| `Sd=True`, `Dir=False` | no feature: the normal points away from the block |
| `Sd=True`, `Dir=True` | cuts exactly 142.55 mm³ |
| `Sd=True`, then `Sd=False` on the same sketch | no feature (a failed call does not spoil the retry; `Sd=False` just never works here) |

From a sketch on a plane through the middle of a body (Front Plane of a mid-plane
block), `Sd=True` cuts in either direction and `Sd=False` with `D2=0` returns nothing.

**Why it looked fine before:** on main the `FeatureCut4` call failed and the
`FeatureCut3` fallback passed `D2 = depth` with `Sd=False`, a double-ended cut whose
second side happened to go into the block. Fixing that fallback's arguments (#192)
removed the accident and exposed the real problem.

**Fix:** a one-way cut is single-ended (`Sd=True`) with the requested `Dir`; if that
builds nothing, retry once with `Dir` reversed, reselecting the sketch first. The
result's `parameters.direction_flipped` (and the tool reply's
`cut_extrude.direction_flipped`) says when that happened. When neither direction
builds anything, the error says what was tried and is classified `feature_not_built`.
The SW version picks only `OptimizeGeometry`, never `Sd`.

`_create_cut_extrude_impl` in `adapters/solidworks/features.py`; issue #193.

---

## 36. Sheet metal: the obsolete calls build nothing, and every bend allowance must be real

**Symptom:** a sheet metal call returns `None` (or `False`) with no COM error.

**What works** (probed live on SW 2025, 2026-11-09; `spikes/sheet_metal/`,
`adapters/solidworks/sheet_metal.py`):

- **Base flange:** `IFeatureManager.CreateDefinition(swFmBaseFlange = 34)`, then
  `IBaseFlangeFeatureData.Initialize(...)`, set `Thickness`/`BendRadius` (and
  `D1EndConditionDistance` for an open profile), then `CreateFeature` with the sketch
  selected. The obsolete `InsertSheetMetalBaseFlange2` builds nothing.
- **Custom bend allowance:** every `ICustomBendAllowance` argument must be a real object
  from `CreateCustomBendAllowance()`. Python `None` is `Type mismatch` (same family as
  #11); a `VT_DISPATCH` null is accepted but builds nothing.
- **Bend calculation** (`swBendAllowanceTypes_e`: bend table 1, K-factor 2, bend
  allowance 3, bend deduction 4; probed 2026-11-11, `probe_bend_calculation*.py`):
  - At creation, set `Type` and its value (`KFactor`, `BendAllowance` and
    `BendDeduction` in metres, or `BendTableFile`) on the allowance passed to
    `IBaseFlangeFeatureData.Initialize` with OverrideDefaultBendAllowance = True. On
    a 50 × 30 mm L, 2 mm, R2, K 0.4 / BA 3.0 / BD 3.5 gave flat lengths of
    76.398 / 75.000 / 76.500 mm, as calculated by hand.
  - **Changing it later:** `ISheetMetalFeatureData.SetCustomBendAllowance` +
    `ModifyDefinition` (with `AccessSelections(model, typed null)`; Python `None` is
    a type mismatch) returns True and changes no bend. Its properties
    (`BendAllowanceType`, `BendAllowance`) and the Base-Flange's own allowance object,
    edited in place, don't stick either. What works: the same
    `SetCustomBendAllowance` + `ModifyDefinition` on **every bend sub-feature**
    (`SketchBend` for base flange bends, `OneBend` for flanges and hems).
  - The Sheet-Metal edit still matters: it updates the **Base-Flange's** allowance,
    while the Sheet-Metal feature's copy keeps its first value. So read a part's
    calculation from the Base-Flange.
  - **Flange and hem calls take an explicit allowance**, which overrides the part's.
    A K 0.5 allowance on a bend-deduction part added 0.21 mm to the flat (88.21
    instead of 88.00 mm), so the adapter passes a copy of the part's own.
- **Gauge tables:** set `UseGaugeTable`, `GaugeTablePath` and `ThicknessTableName`
  on `IBaseFlangeFeatureData`; `GetTableThicknesses()` returns the gauge *names*,
  and `TableThickness`/`TableRadius` the chosen gauge's values in metres.
  - A name the table doesn't list silently falls back to the first gauge, so check
    the name first.
  - Leaving the bend data to the table (OverrideDefaultBendAllowance = False, type 6)
    left the part unflattenable. So the adapter passes the table's `TableKFactor`
    (-1 when the table has none) or the caller's calculation.
  - The aluminium metric sample, Gauge 14: 2 mm, R2, K 0.5, flat 76.712 mm.
- **Bend tables:** SOLIDWORKS' `metric sample.btl` flattens (73.00 mm on the L
  above). `metric base bend table.xlsx` builds, but the part won't flatten.
- **Edge flange:** `CreateDefinition(swFmEdgeFlange)` never takes edges (`AddEdges`
  returns an error code; `GetEdgeCount()` stays 0). What builds: `IModelDoc2.
  InsertSketchForEdgeFlange(edge, angle, False)`, edit that sketch, `SketchUseEdge` on
  the edge plus three lines for the profile, then
  `IFeatureManager.InsertSheetMetalEdgeFlange2([edge], [sketch], ...)`. An *empty*
  profile builds a feature that adds no material. Set the exact length afterwards
  with `IEdgeFlangeFeatureData.OffsetDistance` + `ModifyDefinition` (measured to the
  outer virtual sharp by default).
- **Edge flanges that meet at a corner** (the three closing a channel end) must be
  *one* feature: pass every edge and its own profile sketch in the two arrays of a
  single `InsertSheetMetalEdgeFlange2` call, and SOLIDWORKS mitres the corners. One
  feature per edge builds without error but the flanges overlap (a 12.8 × 12.8 mm
  square per corner on a 1.2 mm, R1 channel). Set the corner gap
  with `IEdgeFlangeFeatureData.GapDistance` and "Trim side bends" with
  `UsePositionTrimSideBends` in the same `ModifyDefinition` as `OffsetDistance`; both
  read back as set (probed 2026-11-11, `probe_multi_edge_flange.py`). Which way a
  flange folds follows the edge you pick: the inner edge of a face folds it into
  the part, the outer edge out of it.
- **The mitre extends the flanges over the bends between their edges.** Closing a
  channel end that way weighed 1.06 g more than the sheet metal benchmark answer key (about
  92 mm³ per corner). The intended feature is a **Miter Flange**: a profile line on
  a plane perpendicular to the first edge, through its end vertex
  (`InsertRefPlane(2 perpendicular, 0, 4 coincident, 0, 0, 0)` with the edge under
  mark 0 and the vertex under mark 1), then the profile sketch selected under
  **mark 4** and every edge of the chain, bend arcs included, under **mark 1**, then
  `IFeatureManager.InsertSheetMetalMiterFlange(useDefaultRadius, radius, ripGap,
  ..., trimSideBends, flangePos, 0, 0, pcba)`. It matched the key exactly (2577.18 mm³ per end;
  `probe_miter_flange.py`).
- **Sketch coordinates from model points:** `ISketch.ModelToSketchTransform` is a
  property (flagging it as a method breaks it), and `IMathUtility.CreatePoint`
  needs a `VT_ARRAY | VT_R8` VARIANT: a plain Python list gave the same wrong
  point for every input.
- In a sheet metal part the Flat-Pattern feature always stays last, so
  `FeatureByPositionReverse(0)` is never the sketch or plane you just made; walk
  back to the newest feature of the type you want.
- `swInsertEdgeFlangeTrimSideBend = 32` (an `InsertSheetMetalEdgeFlange2` option)
  and `UsePositionTrimSideBends` set afterwards give the same result (13 mm³ less
  per channel end). `swInsertEdgeFlangeFlipDir = 2` built nothing on either edge
  of a channel end.
- **Flange length reference:** outer and inner virtual sharp work at creation (a
  15 mm flange on a 2 mm, R2 plate rises 15 and 17 mm), with one edge or several
  in one feature. The bend-tangent reference (`swFlangeDimTypeBendTangentArc = 3`)
  builds nothing at creation, and setting `OffsetDimType = 3` through
  `ModifyDefinition` returns True but changes nothing; the adapter converts a
  tangent length L to the outer virtual sharp, L + (r + t)·tan(angle / 2)
  (`probe_flange_length_reference.py`, 2026-11-11). An earlier note here said the
  inner reference changed nothing: that was read off a mitred channel end, not
  measured.
- **One edge flange feature over several edges measures to the inner virtual
  sharp**, whatever `OffsetDimType` says at creation or through `ModifyDefinition`
  (outer and inner gave the same flange at 45°, 90° and 120°; sheet metal benchmark run and
  `probe_flange_faults.py`, 2026-11-12). The adapter converts an outer length L to
  L - t·tan(angle / 2) to the inner sharp. Separate flanges honour the reference.
- **Every flange invalidates edges looked up before it:** the second of two
  separate flanges built from edges found up front fails in
  `InsertSketchForEdgeFlange` (it returns null). Look each edge up just before
  its flange.
- **Removing a flange:** select it and `IModelDocExtension.DeleteSelection2(2)`
  (`swDelete_Absorbed`; `swDelete_Children` is 1) deletes the profile sketches it
  absorbed too.
- **`AccessSelections` must be released** (`ReleaseSelectionAccess`) when the
  edit does not end in a successful `ModifyDefinition`: a dangling access leaves
  the part rolled back with 0 bodies, `rebuild_model` clean and mass properties
  empty. `FeatureManager.EditRollback(1, "")` (`swMoveRollbackBarToEnd`) recovers
  it.
- The sheet metal benchmark run reported "Property `OffsetDistance` can not be set" on a 45°
  flange. It did not recur in 32 combinations (45°/120°, one feature or not,
  outer/inner, default or 1 mm radius, folded or flat), so its trigger is unknown.
- **Hem:** `InsertSheetMetalHem2` with the edge selected; a zero radius builds nothing
  even for a closed hem. **`swHemPositionTypes_e` is Inside = 0, Outside = 1**: the
  adapter first sent 1 for inside (so every hem was built outside, its fold
  1.7 mm beyond the edge on a 1.2 mm, gap 1 hem) and 2 for outside, which is not a
  value and built nothing (fixed 2026-11-11 by the sheet metal benchmark Q6 mass). The old note
  here read: an *outside* hem built nothing on a plain plate edge where
  *inside* worked.
- **A hem narrower than its edge** ("Edit hem width"): solved with a split line,
  see #49. `IHemFeatureData` has no offsets. Each hem owns a width sketch (its first sub-feature, one line held by a
  `swConstraintType_USEEDGE` relation). `SetCoords` on its ends returns False while
  that relation stands; deleting it, then moving the ends, redrawing the line,
  splitting it (`SplitOpenSegment`) and deleting the end pieces, or re-tying it
  collinear to the hem's own edge (via `AccessSelections`) all leave the hem
  building nothing (`GetErrorCode2` 1) on SW 2025. sheet metal benchmark Q6 needs a 2 mm inset:
  full-width hems give 138.41 g against the key's 138.13 ± 0.50.
- **Flatten/fold:** `SetBendState` only works on old-style parts; unsuppress/suppress
  the `FlatPattern` feature. `GetBendState` then reads 2 (flattened) and 1 ("sharps")
  after folding, not 3.
- `InsertConvertToSheetMetal2` on a plain block returned `False`; not solved yet.

---

## 37. Face geometry reads: surface normals point the "wrong" way, ids outlive dispatches

Measured live on SOLIDWORKS 2025 (33.5.0) for `list_faces`
(`spikes/list_faces/probe_face_reads.py`, `probe_persist_ids.py`), on a plate
with two holes, a boss and a countersink (7 planes, 3 cylinders, 1 cone).

- **`ISurface.EvaluateAtPoint(x, y, z)`** (metres, a point on the surface)
  returns 11 doubles; `[0:3]` is the **surface** normal, `[3:9]` the two
  principal directions, `[9:11]` the principal curvatures (a 4 mm cylinder
  gives 250 = 1/0.004 m).
- **Outward normal = `-n` when `IFace2.FaceInSurfaceSense()` is `True`, `+n`
  when it is `False`** — the opposite of what the API help suggests. It agreed
  with the live-proven `IFace2.Normal` on all 7 planes and classified both
  holes (material outside the cylinder) and the boss correctly.
- **`IFace2.GetTessTriangles(True)`** (not `GetTessellationTriangles`, which
  does not exist) returns 9 doubles per triangle (three xyz vertices, metres);
  `GetTessTriangleCount()` sizes it. A triangle's centroid can sit up to
  ~0.03 mm off a curved face; `GetClosestPointOn` projects it back.
- **`ISurface.CylinderParams`** = `[axis point xyz, axis xyz, radius]`;
  **`ConeParams`** = `[axis point xyz, axis xyz, radius at that point,
  half-angle (radians)]` - no apex. **`PlaneParams`** carries the *surface*
  normal (same sense caveat as above).
- **`IEdge.GetTwoAdjacentFaces2()`** returns faces that compare equal to the
  ones from `IBody2.GetFaces()` with `a._oleobj_ == b._oleobj_` (pywin32 compares
  `IUnknown` pointers), so adjacency needs no geometric matching.
- **Face dispatches go stale after `ForceRebuild3`**: calls on them return
  `None` and they no longer compare equal to freshly fetched faces. Re-fetch
  after any rebuild.
- **`IModelDocExtension.GetPersistReference3(face)`** returns a 389-byte
  `memoryview` (`bytes(...)` it). The bytes are identical on repeated calls and
  after a rebuild, and every face's are distinct.
  **`GetObjectByPersistReference3(VARIANT(VT_ARRAY | VT_UI1, pid),
  VARIANT(VT_BYREF | VT_I4, 0))`** resolves it: status 0 and the same face
  (after a rebuild too). For a face whose feature was deleted it returns
  `None` with status **1 (`Invalid`)**, not 4 (`Deleted`); arbitrary bytes give
  the same. Treat any non-zero status or `None` as "gone or not from this
  part" - never fall back to another face.

---

## 38. SOLIDWORKS Simulation: pressure only in Pa, reverse by negating, material name unreadable

Measured live on SOLIDWORKS 2025 (33.5.0, Student Edition) for the static
simulation tools (`spikes/simulation/probe_static_loads.py`,
`probe_pressure_material.py`, `probe_pressure_reverse.py`), on a
10 x 10 x 100 mm steel bar fixed at one end. Simulation is a separate COM
library (`Simulation\cosworks.tlb`) reached with
`swApp.GetAddInObject("SldWorks.Simulation").CosmosWorks`; phase 0's rules
(`spikes/simulation/FINDINGS.md`) apply: ByRef outs as `VARIANT(VT_BYREF|...)`,
entity arrays as `VARIANT(VT_ARRAY | VT_VARIANT, ...)`, null refs as
`VARIANT(VT_DISPATCH, None)`.

- **`ICWPressure.Unit` does not stick.** Setting it to 3 (N/mm2,
  `swsStrengthUnit_e`) reads back 0 (Pa), inside or outside
  `PressureBeginEdit`/`PressureEndEdit`. Give `Value` in **Pa**.
- **`ReverseDirection` / `ReverseDirection2` do nothing** (they read back
  true; the result is unchanged). A **negative** pressure or normal-force value
  reverses the load. A positive normal force or pressure pushes **into** the
  face.
- **Force along a plane's normal:** `AddForce3(0, 0, 2, ..., Ucode=4, 0.0,
  Comps=[0, 0, F], ..., faces, VARIANT(VT_DISPATCH, plane IFeature), ...)`;
  the plane's `IFeature` from `FeatureByName` works as `RefGeom`. Positive F
  acts along the plane's normal (Top Plane: +Y).
- **`ICWStudyManager.ActiveStudy`** is an index (-1 with no study), writable.
- **Telling fixtures from loads:** objects from `GetLoadsAndRestraints(i,
  err)` expose only their own type property - `RestraintType`, `ForceType` or
  `PressureType`; the others raise `AttributeError`.
- **`GetMinMaxFactorOfSafety(BAllBodies, Entities, NComponent, NShellOptions,
  err)`**: `NComponent` is the failure criterion
  (`swsFOS_NonCompositeCriterion_e`, 4 = Automatic); returns `[min, max]`.
- **The study's material name cannot be read:** `ICWSolidBody.GetDefaultMaterial()
  .MaterialName` is "User Defined" even after `SetLibraryMaterial`, and
  `ICWMaterial.GetPropertyByName` returned properties that did not match the
  material in use. `SetLibraryMaterial` does not touch the part's material;
  read that with `IPartDoc.GetMaterialPropertyName2("", VARIANT(VT_BYREF |
  VT_BSTR, ""))` (returns the name, the database comes back in the ByRef).
- `ICWMesh.MeshState` is 0 before meshing, 1 after; `ICWStudy.Results` is
  `None` before a run.
- **Rebuild before `CreateNewStudy3`.** A body built through the API is not
  seen by Simulation until the part is rebuilt: `CreateNewStudy3` returns
  error 1 (`swsNewStudyErrorNoSolidBody`) otherwise. `create_study` calls
  `ForceRebuild3(False)` first.
- **`ICWSolidBody.SetLibraryMaterial` is unreliable from the API.** On parts
  built through the adapter it threw `RPC_E_SERVERFAULT` at random (the same
  call passing and failing on identical parts, six retries a second apart all
  failing). What is reliable: set the **part's** material
  (`SetMaterialPropertyName2`) - a study created *afterwards* inherits it
  (AISI 1020 gave 0.0049863 mm vs F L / E A = 0.0050 mm). A study created
  *before* does not pick a later part material up (`RunAnalysis` returns 19,
  `MaterialNotDefined`). `set_study_material` therefore sets the part and
  re-creates an empty study (`DeleteStudy` + `CreateNewStudy3`); only a study
  that already has fixtures or loads tries `SetLibraryMaterial`. Re-creating
  also drops mesh controls, beam settings and fatigue events, which a count of
  fixtures and loads does not show: check for them first and refuse.
- **A long session can degrade Simulation.** After many studies and documents
  in one SOLIDWORKS session (about a day of probes), `SetLibraryMaterial` and
  `GetDefaultMaterial` began throwing `RPC_E_SERVERFAULT` and other objects
  reported "disconnected from its clients" - calls that had worked earlier in
  the same session. Restart SOLIDWORKS before trusting a live failure there.

Added 2026-11-11 for the simulation benchmark options (hinge, remote load, H-adaptive, solid
mesh; benchmark question SIM1 and `tests/live/test_live_sw_simulation_benchmark.py`):

- **Fixture types** (`swsRestraintType_e`): roller/slider = 3 on planar faces,
  fixed hinge = 4 on cylindrical faces, through the same `AddRestraint`.
- **Remote load:** `ICWLoadsAndRestraintsManager.AddRemoteLoad(0 (direct load),
  faces, 0 (mm), x, y, z, err)`, then `RemoteLoadBeginEdit`, `ConnectionType`
  (0 rigid, 1 distributed), `SetReferenceCoordinateSystem2(True,
  VARIANT(VT_DISPATCH, None))` (global), `LocationUnit = 0`,
  `SetLocationValues(x, y, z)`, `ForceUnit = 0` (N),
  `SetForceOrTranslationValues2(True, True, fx, True, fy, True, fz)`,
  `RemoteLoadEndEdit` (0 = OK). The `Get*` readbacks return None; check the
  solve instead: `ICWResults.GetReactionForcesAndMoments(0, null, 0, err)`
  returns **nine values per node** (node, Fx, Fy, Fz, then five more), and the
  summed forces balance the load ((0, -100, 0) N gave exactly (0, 100, 0)).
- **H-adaptive:** `StaticStudyOptions.AdaptiveMethodType = 1` on a new study
  (defaults read back: target accuracy 2, bias 0.5, 3 loops). It needs the
  standard mesher (`ICWMesh.MesherType = 0`). **Reading `StaticStudyOptions`
  once the study has a mesh throws `RPC_E_SERVERFAULT` inside SOLIDWORKS**, and
  the next `RunAnalysis` then took minutes; the adapter reads the options only
  while there is no current mesh. An H-adaptive solve of a slender rod
  (Ø10 x 100 mm, 10 k final nodes) took 20 minutes; SIM1's sheet part solved
  in seconds.
- **Sheet metal is always a shell** (`ICWShellManager.ShellCount` 1); the API
  has no "treat as solid". A Parasolid round trip gives a plain solid part
  with the same volume: `Extension.SaveAs(path.x_t, 0, 1, null, err, warn)`,
  `GetImportFileData`, `LoadFile4(path, "r", data or VARIANT(VT_DISPATCH,
  None), err)`, then re-apply the material (`create_solid_copy`).
- The number of adaptive loops is not exposed; `ICWMesh.NodeCount` after the
  run is the final loop's mesh.

---

## 39. Sheet metal closed corner: select end faces, edit the data afterwards

Measured live on SOLIDWORKS 2025 (2026-11-11 sheet metal benchmark run,
`spikes/sheet_metal/benchmark/closed_corner.py`; 2026-11-12 `add_closed_corner`).

- `IModelDoc2.InsertSheetMetalClosedCorner()` takes no arguments: select the
  flange **end faces to extend** first (`IEntity.Select4`, mark 0). It returns
  nothing useful; count features to see whether it built a `CornerFeat`.
- It builds with SOLIDWORKS' defaults (overlap, 0.2 mm). Set the rest through
  `IClosedCornerFeatureData`: `CornerType` (1 butt, 2 overlap, 3 underlap),
  `GapDistance` (m), `OverlapUnderlapRatio`, `OpenBendRegion`, between
  `AccessSelections` and `ModifyDefinition`. Release the selections in a
  `finally` if the edit is not committed: a raise in between leaves the part
  rolled back with no body.
- It builds only between **separate** flange features. On one mitred edge
  flange there is no end face to extend, and an end face with no neighbouring
  flange builds nothing.
- `butt` trims the neighbouring flange as well as extending the chosen one; on
  a 2 mm box corner a 0.1 mm butt corner *lowered* the volume by 24 mm³, while
  overlap and underlap each added about 51 mm³. Check face positions, not the
  volume change, when testing a corner.

## 40. Sketched bend positions, and why a jog is two sketched bends

Measured live on SOLIDWORKS 2025, 2026-11-12, on a 100 x 40 x 2 mm plate (R2,
K 0.5) bent along x = 0 (`add_sketched_bend`, `add_jog`).

- `IFeatureManager.InsertSheetMetal3dBend(angle, use_default_radius, radius,
  flip, position, allowance)` builds an `SM3dBend` with the line's sketch
  selected by name (`SelectByID2(name, "SKETCH")`) and the fixed face at a
  point (`SelectByID2("", "FACE")`), both mark 0. The allowance must be a real
  `ICustomBendAllowance` (pitfall #36).
- `position`: 0 bend centreline (leg's outer face at x = 1.644), 1 material
  inside (x = 0), 2 material outside (x = 2), 3 bend outside (x = 4); 4 and 5
  build nothing. `flip` False bends towards the side the sketched face looks at.
- `IModelDoc2.InsertSheetMetalJog` built nothing in ~150 combinations of
  arguments, selection marks and order (2026-11-11). Two sketched bends give
  the same geometry: build the far bend first, flipped, then the near one,
  both at the same position. The lines are `m + BA` apart in the flat, where
  `m = (inside offset - 2R + (2R + T) cos(a)) / sin(a)`; a 10 mm outside jog at
  90° and at 45° both measured 10.000 mm.

## 41. Weldment structural members: groups as a dispatch array, butt corners ignored

Measured live on SOLIDWORKS 2025, 2026-11-13 (`spikes/weldments/`,
`add_structural_member`), on a 500 x 300 mm 3D-sketched frame in ANSI inch
square tube 2 x 2 x 0.25.

- `IFeatureManager.InsertStructuralWeldment5(path, 1, True, groups,
  configuration)` builds the member. `groups` and each
  `IStructuralMemberGroup.Segments` must be a `VARIANT(VT_ARRAY |
  VT_DISPATCH)`. `configuration` is the size (a configuration of the
  `.sldlfp`). Add `InsertWeldmentFeature()` first if `IPartDoc.IsWeldment()`
  is false. The call returns `None` and builds nothing when a group's
  segments branch (three segments at one point).
- `CornerTreatmentType` 1 is end miter, and 2 and 3 are end butt 1 and 2.
  An earlier note said 2 and 3 build what no corner treatment builds. That is
  wrong (#45): they butt the corners, which keeps the same volume.
- `IStructuralMemberFeatureData.AccessSelections(model, component)` and
  `ModifyDefinition(data, model, component)` reject Python `None` for the
  component (type mismatch, as in #11). Pass `VARIANT(VT_DISPATCH, None)`.
- `ISketchManager.InsertSketch(True)` closes a 3D sketch opened with
  `IModelDoc2.Insert3DSketch2(True)`.
- The profile folder is `ISldWorks.GetUserPreferenceStringValue(29)`.
  `ISldWorks.GetConfigurationNames(path)` lists a profile's sizes without
  opening it.

## 42. Weldment Trim/Extend, end cap, gusset: pick after the rebuild, gaps need a bit

Measured live on SOLIDWORKS 2025, 2026-11-13 (`spikes/weldments/probe_trim_cap_gusset.py`,
`probe_trim_gap.py`).

- `InsertWeldmentTrimFeature2(end_cond, options, gap, bodies, boundary)` takes
  the bodies and the boundary (bodies or faces) as `VT_ARRAY | VT_DISPATCH`.
  It needs no selection. `end_cond`: 0 end trim, 1 end miter, 2 end butt 1
  (the body to trim stops at the boundary), 3 end butt 2. The gap is applied
  only with `options` bit 8, and only at miter and butt corners: an end trim
  ignores it. No option value extends a short member. An end trim through a
  member leaves both pieces as separate bodies.
- `InsertGussetFeature3` built nothing in every combination tried (marks 0
  and 1, all location and direction values). `InsertGussetFeature2(...,
  faces)` with the two supporting faces as an array builds on the first try.
  `LocType` 0/1/2 = start/middle/end of the faces' shared edge; `DirType`
  0/1/2 = one side/centred/other side.
- `InsertEndCapFeature3` reads the selected end face (mark 0). Its last
  argument is a Long, 0 outward, 1 inward.
- **Rebuild once, before picking anything.** `ForceRebuild3` after a face or
  body has been picked leaves that entity dead. Passing it to a feature call
  then fails with `RPC_E_SERVERFAULT` ("The server threw an exception"), not
  a clean error.

## 43. Editing a structural member renames it; corner management is not for members

Measured live on SOLIDWORKS 2025, 2026-11-13 (`spikes/weldments/probe_edit_member.py`,
`edit_structural_member`).

- `IStructuralMemberFeatureData` edits through `AccessSelections` (null
  component as a `VT_DISPATCH` VARIANT) and `ModifyDefinition`. These all
  rebuild correctly: `ConfigurationName` (size), `WeldmentProfilePath`
  (profile), and the groups' corner treatment, gaps and `Angle`, written back
  as a `VT_ARRAY | VT_DISPATCH`.
- After a profile or size change, SOLIDWORKS **renames the feature** after the
  new profile: "square tube 2 x 2 x 0.25(1)" becomes "Square tube 3 X 3 X
  0.25(1)". Looking the feature up again by its old name fails, so read it
  back through the same `IFeature`.
- A size or profile change also leaves an **unused copy of the profile
  sketch** at the top of the tree, visible in the graphics. The member gets
  its own new profile sketch as a sub-feature. Delete the copy: the member
  rebuilds with every body.
- `IFeatureManager.GetCornerManagementFolders` returns nothing for members
  built with `InsertStructuralWeldment5`. The corner management interfaces
  (`ICornerTreatmentGroupFolder`, `ICornerTreatmentFeatureData`) serve the
  Structural System feature. On classic members, change one corner with
  Trim/Extend (#42).

## 44. The weldment cut list table needs an empty configuration name

Measured live on SOLIDWORKS 2025, 2026-11-13 (`spikes/weldments/probe_cut_list.py`,
`manage_cut_list`, `insert_weldment_cut_list`).

- `IView.InsertWeldmentTable(use_anchor, x, y, anchor, configuration,
  template)` returns `None` when `configuration` names a configuration, even
  the view's own (`Default<As Machined>`, or `Default`). Pass `""`: the table
  then follows the view's configuration.
- The template is not found from a preference by name. The install's
  `cut list.sldwldtbt` sits in `lang\english`, which preferences 22 and
  33-35 hold on SW 2025. `ISldWorks.GetExecutablePath` returns the short
  install folder (`C:\PROGRA~1\SOLIDW~1\SOLIDW~1`), not the `.exe`.
- With no template, every cut list property is a column, including those set
  on a folder.
- A cut list folder is an `IFeature` (`CutListFolder`): `Name` renames it,
  and the rename survives rebuilds and `UpdateCutList`. `ExcludeFromCutList`
  leaves it out of the table, and its `CustomPropertyManager.Add3(name, 30,
  value, 2)` sets a property. `ICustomPropertyManager.Get6` with by-reference
  strings raises a type mismatch under late binding; read with
  `_read_custom_property`.

---


## 45. Weldment benchmark frames: Trim/Extend's end trim does nothing; plane cuts, Move Face, alignment, butt

Measured live on SOLIDWORKS 2025, 2026-11-13, building the weldment benchmark sample
benchmark frame (`spikes/weldments/probe_benchmark_frame.py`, `probe_leg_trim.py`,
`probe_trim_bisect.py`, `probe_plane_cut.py`, `probe_butt_corners.py`).

- **End trim.** `InsertWeldmentTrimFeature2` end trim (end condition 0) changed no
  member in any case tried, with every option value from 0 to 128: across
  member features, against a face, against bodies. The phase 2 test that
  "passed" had its bar in a later group of the same member feature, which
  trims itself. The butt (2, 3) and miter (1) conditions do work on two
  members whose ends meet. On slanted legs in a frame they did nothing, or
  extended a leg far past the rails.
- **Flat cut of chosen bodies.** First make a plane through a point,
  perpendicular to a helper 3D sketch line, with `InsertRefPlane(2, 0, 4, 0, 0,
  0)`: the line goes under mark 0 and its start point under mark 1, because
  the same points with marks all 0 build nothing. Then select the plane and
  call `InsertCutSurface(flip, 0, True, False, bodies, error)`. The bodies go
  in a `VARIANT(VT_ARRAY | VT_DISPATCH)` and `error` is a `VT_BYREF | VT_I4`.
  With `flip` false, the side the helper line points to is kept.
- **Lengthening a body.** `InsertMoveFace3(0, False, 0, d, None, None, 0, d)`
  (offset) needs the face selected under mark 1. Mark 0 builds nothing, with
  every move type.
- **Profile alignment.** `IStructuralMemberGroup.AlignmentVector` is a sketch
  segment and `AlignAxis` selects the profile axis: 1 = horizontal (the
  default, read back even when unset), 2 = vertical.
- **Butt corners.** `CornerTreatmentType` 2 and 3 butt the corners (#41 is
  corrected). On a closed rectangle they give the same pinwheel.
- **One body's mass.** Set `IMassProperty2.SelectedItems` and call
  `Recalculate()`. Without `Recalculate()`, `Mass` stays the whole part's.
- **3D arcs.** `ISketchManager.Create3PointArc(start, end, point on the arc)`
  works in a 3D sketch, in any plane.
- **Classic trim order.** Corner trim order (the UI's Corner Treatment
  dialog, "all groups trim order 1" for a three-member miter) is not in the
  classic API. `ICornerMember.TrimOrder` is Structure System only.
  `miter_corner` builds the same geometry from Move Face and bisector plane
  cuts.


## 46. Sheet metal Unfold/Fold read the fixed face on mark 1; curved-edge flanges have no route

Measured live on SOLIDWORKS 2025, 2026-11-13 (`spikes/sheet_metal/probe_unfold_fold.py`,
`probe_fold_marks.py`, `probe_curved_flange.py`, `check_curved_flange.py`).

- **Selection.** `IModelDoc2.InsertSheetMetalUnfold()` and `InsertSheetMetalFold()`
  take no arguments and read the selection: the fixed face under mark 1, the
  bends under mark 0.
  - With the fixed face under mark 0, Unfold ignores it and keeps a default
    fixed face.
  - Fold with bends but no fixed face builds nothing.
- **Bends as features.** Select the bend features themselves (`IFeature.Select2(True, 0)`).
  That works for both: after an unfold the bend's faces are flat, so a
  cylinder is no longer there to pick. `IFace2.GetFeature()` of a bend's curved
  face gives its bend feature (`BaseBend1`). The Unfold's
  `IFoldsFeatureData.Bends` lists the bend features it flattened.
- **Proof.** The L channel unfolds to 96 + BA + 46 = 146.712 mm, and a cut made
  while flat folds with it.
- **Curved edge flange.** No route built a flange along a curved edge (the R30
  end of a flat D plate):
  - `InsertSheetMetalEdgeFlange2` with a line profile drawn in the plane
    `InsertSketchForEdgeFlange` makes, which is square to the arc at its end
    points. All 12 tries failed: both ends, up / down / sideways,
    material-inside and bend-outside.
  - A miter flange on the arc alone.
  - A Swept Flange (`CreateDefinition(117)`, `ISweptFlangeFeatureData.Path` /
    `Profile`) with the edge, an edge array, or a converted sketch as the
    path.
  - A miter flange over the tangent chain (line, arc, line) builds, but only on
    the two straight edges: there is no material on the arc.

  `add_edge_flange` keeps refusing curved edges and says why.


## 47. Convert to Sheet Metal returns False when it builds; rips are found, not selected

Measured live on SOLIDWORKS 2025 (the sheet metal benchmark's `spikes/sheet_metal/benchmark/convert_sm.py`,
then `spikes/sheet_metal/probe_convert.py`, 2026-11-13).

- **Selection.** `IFeatureManager.InsertConvertToSheetMetal2(thickness, reverse,
  find_bends, radius, gap, relief_type, relief_ratio, overlap_type,
  overlap_ratio, keep_body)` reads the fixed face under mark 0 and the bend
  edges under mark 1. Do not select rip edges: SOLIDWORKS finds them, and
  selecting any (at any mark) makes the call fail.
- **Return value.** It returns False even when it builds. Judge it by the
  part gaining a `SolidToSheetMetal` feature (`Convert-Solid1`, after
  `Sheet-Metal1`) and keeping its body. Bend edges that are not on the fixed
  face build nothing and change nothing.
- **Corners.** `overlap_type` 0 = open butt, 1 = overlap, 2 = underlap. On a
  100 × 60 × 40 box with 1.5 mm walls, ratio 0.5 and a 0.5 mm gap, the end wall
  reached z = 29.25 with overlap (half the side wall) and 28.0 with underlap.
- **Side.** `reverse` False keeps the sheet inside the selected faces (the box
  keeps its size); True puts it outside (103 × 41.5 × 63).
- The bends are `OneBend` sub-features named `SharpBend1`...


## 48. A forming tool lands where its face was picked; pattern it with a linear pattern

Measured live on SOLIDWORKS 2025, 2026-11-13 (`spikes/sheet_metal/probe_forming.py`).

- **Placement.** `IFeatureManager.InsertFormToolFeature(path, flip,
  rotation_rad, "", False, True, True, True, False)` centres the tool where the
  face was picked. Select the face with `SelectByID2("", "FACE", x, y, z, ...)`;
  `IEntity.Select4` carries no point, and the louver landed near the face's
  middle instead. `SelectByID2` picks along the view direction, so check the
  selected face really passes through the point.
- The feature's type is `FormToolInstance`; `RotationAngle` is readable from
  its definition, but not the tool path. Any `.sldftp` path works; the Design
  Library is under `C:\ProgramData\SOLIDWORKS\SOLIDWORKS <year>\design
  library\forming tools`.
- **Pattern.** `FeatureLinearPattern5(count, spacing_m, 1, 0.01, flip, False,
  "", "", False x12, 0.0, 0.0, False, False)` with the form feature on mark 4
  and a straight edge on mark 1 builds `LPattern1`. Three louvers at 30 mm added
  exactly three louvers' volume. `FlipDir1` False runs from the edge's start
  vertex to its end vertex; True the other way.


## 49. A hem narrower than its edge: split the edge with a split line, hem the middle

Measured live on SOLIDWORKS 2025, 2026-11-14 (`spikes/sheet_metal/probe_hem_width.py`).

- `IHemFeatureData` has no offsets (its members: `Angle`, `BendPosition`,
  `Edges`, `GapDistance`, `Length`, `MiterGap`, `Radius`, `ReverseDirection`,
  `Type`, `UseDefaultBendAllowance`), and the hem's own width sketch cannot be
  edited (the hem notes above). What works: sketch a line across the edge's
  thin end face at each inset, select the sketch on **mark 4** and the face on
  **mark 1**, then `IModelDoc2.InsertSplitLineProject(False, False)`. The edge
  becomes three edges; hem the middle one. With the sketch and the face both
  on mark 0 the call builds nothing and reports nothing.
- Sheet metal benchmark Q6 (2 mm insets on 73.29 mm edges): 836.14 mm3 per hem against
  888.19 full width; 138.129 g against the key's 138.13 (full width 138.41).
  The part still flattens.
- **Mitre gap.** `InsertSheetMetalHem2`'s 8th argument, `DMiterGap` (metres),
  sets it at insert time: closed 6 mm hems on two adjacent plate edges added
  1018.49 mm3 with no gap and 1008.31 with 1 mm. `IHemFeatureData.MiterGap`
  reads it back.


## 50. Edge flange profile edits: redraw the lines; one flange's radius through its data

Measured live on SOLIDWORKS 2025, 2026-11-14 (`spikes/sheet_metal/probe_flange_profile.py`).

- The profile sketch (the flange's `ProfileFeature` sub-feature) holds its
  bottom line on the edge with one relation (type 32, `USEEDGE`). With it,
  `SetCoords` refuses the bottom points (returns False) but moves the top ones.
  Deleting the relation, or deleting the profile's lines and redrawing them
  under `SetAddToDB`, rebuilds fine (unlike a hem's width sketch, #36): 10 / 20
  mm offsets make a 100 mm flange 70 wide, a five-sided outline removes exactly
  its two corner triangles.
- `IEdgeFlangeFeatureData.Edges` (inside `AccessSelections` /
  `ReleaseSelectionAccess`) still returns the full base edge after an offset,
  and `OffsetDistance` still sets the length after the redraw.
- Custom relief: `UseDefaultBendRelief = False`, `AutoReliefType` (1
  rectangular, 2 tear, 3 obround; obround read back as 3), `UseReliefRatio =
  False`, `ReliefWidth`, `ReliefDepth`.
- One flange's radius: `UseDefaultBendRadius = False`, `BendRadius`, and
  `UseDefaultBendAllowance = False` with `SetCustomBendAllowance`. R5 K 0.5 on
  a 40 mm flange of a 60 mm plate flattened to 95.4248 mm, the hand
  calculation; the part's default radius stays.
- `IFeature.GetErrorCode2` takes a by-reference `IsWarning`; called with no
  argument it raises "Parameter not optional".


## 51. A gauge on an existing part; a flat that overlaps itself flattens silently

Measured live on SOLIDWORKS 2025, 2026-11-14 (`spikes/sheet_metal/probe_gauge_flat.py`).

- **Gauge on an existing part:** the Base-Flange's `IBaseFlangeFeatureData`
  (`UseGaugeTable`, `GaugeTablePath`, `ThicknessTableName`, `TableRadius`)
  through `ModifyDefinition`. Gauge 14 of the aluminium metric sample made a 3
  mm part 2 mm, R2, one body. The bends kept the part's own K (0.4, not the
  table's 0.5), so set the table's K on every bend afterwards.
- **`GetTableRadii` needs the gauge name.** Called bare it raises "Parameter
  not optional"; the server's gauge check called it bare inside `_attempt`, so
  a radius the gauge lacks was never refused until this fix.
- **Overlap:** an L-shaped plate with 40 mm flanges on both inner edges of its
  notch flattens with no error: one body, the folded volume, and one top face
  whose area counts the overlap twice. The overlap shows in the outline: the
  largest flat face's outer loop crosses itself, and the crossing edges' side
  faces belong to the two flanges (`IFace2.GetFeature`). Any flanges on both
  inner edges of a notch overlap at its corner, however short.
- `ISurface.PlaneParams` is a property; flagged as a method it is not
  iterable.
- **A flat pattern DXF of a part never saved:** `IPartDoc.ExportToDWG2` with
  an empty model name returns False and writes nothing; with the document's
  title (`GetTitle`, e.g. `Part198`) it writes the DXF. The path of a copy
  saved with `SaveAs3(..., swSaveAsOptions_Copy)` does not work either
  (`spikes/sheet_metal/probe_dxf_unsaved.py`, found by the phase 9 topic check).

## 52. Weldment pierce point, group edits, mitre gaps and End Trim

Measured live on SOLIDWORKS 2025 with the weldment sample benchmark parts,
2026-11-15 (`spikes/weldments/probe_benchmark_pierce.py`,
`probe_benchmark_member_edit.py`, `probe_benchmark_cut_list.py`, `smoke_benchmark_gaps.py`).

- **`LocateProfilePoint` is member-level.** `IStructuralMemberFeatureData.LocateProfilePoint`
  takes an `ISketchPoint` of the member's own profile sub-sketch (the
  ProfileFeature under the member). Each group's `LocateProfilePoint` reads
  `None` and setting it does nothing. One pierce point serves every group.
- **Adding the point:** select the profile sub-sketch, `EditSketch`, set
  `SketchManager.AddToDB = True`, `CreatePoint(u, v, 0)` (metres),
  `InsertSketch(True)`. Without `AddToDB` the point snaps to the nearest
  profile edge. Then set `LocateProfilePoint` and `ModifyDefinition`. A Q17
  leg's centre of mass moved exactly 36 mm (half the 72 mm side).
- **Do not write `data.Groups` back.** On some parts (the benchmark's D3 part) the
  write raises "can not be set"; on others it silently drops groups (two leg
  groups collapsed into one at the centre). `ISetGroups` raises "Invalid
  number of parameters". Changes made to the group objects returned by
  `data.Groups` are committed by `ModifyDefinition` alone.
- **Mitre gap:** SOLIDWORKS' gap within group sets each member back by gap/2
  from the bisecting plane. Reproduce it with one offset plane per member
  (gap/2 toward that member), not one shared cut. A 3 mm gap on a 45° corner
  shortens each centre line by 1.5 / sin 45°. Exact to 0.0001 mm³ on Q9.
- **An end already cut at an angle** (its group's own miter) has no flat end
  face square to the axis. Cut it square just past its deepest end corner,
  then Move Face it out again; the miter then behaves as on a square end.
- **End Trim at a T:** Trim/Extend's end trim changes nothing (#45). Push the
  member's end past the face with Move Face along its axis (longest straight
  edge; a pipe uses its planar end face's normal), then Cut With Surface on a
  plane offset by the gap. Q11's diagonal came out 672 mm² × 463√2 mm exactly.
- **Cut list folders:** every part has a solid body folder; a weldment saved
  with automatic cut list off has no cut list folders until
  `IBodyFolder.SetAutomaticCutList(True)` and `UpdateCutList`. Turning it off
  again keeps them.

## 53. Surfacing: features that return nothing, and marks that matter

Measured live on SOLIDWORKS 2025, 2026-11-20/21 (`spikes/surfacing/probe_*.py`;
the `add-surfacing` change's design.md has every call).

- **The return value lies.** `FeatureExtruRefSurface3`, `InsertLoftRefSurface2`,
  `InsertNetBlend`, `InsertExtendSurface` and `InsertOffsetSurface` built
  their feature and returned `None` (the `IModelDoc2` ones are void). Compare
  the feature tree before and after instead; the surfacing tools do.
- **Some live on `IModelDoc2`, not the feature manager:** `InsertPlanarRefSurface`,
  `InsertLoftRefSurface2`, `InsertExtendSurface`, `InsertOffsetSurface`,
  `InsertDeleteFace2`, `InsertCompositeCurve`, `InsertHelix`,
  `InsertProjectedSketch2`, `InsertCurveFileBegin/Point/End`. Asking the
  feature manager raises `AttributeError: <unknown>.<method>`.
- **Mark 1 or nothing.** Knit (`InsertSewRefSurface`) needs each surface body
  on mark 1, fill (`InsertFillSurface2`) each boundary edge on mark 1, thicken
  (`FeatureBossThicken`) the surface body on mark 1, and a composite curve
  each sketch segment on mark 1. Mark 0 builds nothing and raises nothing.
- **Boundary surface is `InsertNetBlend`** with type 2, direction-1 curves on
  mark 1 and direction-2 on mark 2, after `SetNetBlendCurveData` per curve and
  `SetNetBlendDirectionData` per direction. There is no
  `InsertBoundarySurface`.
- **Trim pieces are picked on screen.** Select the tool, call
  `PreTrimSurface`, then `SelectByID2("", "SURFACEBODY", x, y, z, True, 0,
  null, 0)` on a point of each piece, then `PostTrimSurface`. The pick is a
  screen pick: in a view where the point is hidden or edge-on, SOLIDWORKS
  keeps its default piece and builds nothing or the wrong half. Turn to the
  standard view facing the piece's face first (`ISurface.EvaluateAtPoint`'s
  first three values are the normal). The pick returns False and still
  counts. Selecting the bodies `GetPreTrimmedBodies` returns is ignored, and
  `SelectByRay` selects the original body, not the piece.
- **Knit into a solid needs a second step.** `InsertSewRefSurface`'s
  `TryToFormSolid` is ignored: the knit stays a closed surface. Set
  `UseTryToFormSolid` on its `ISurfaceKnitFeatureData` (after
  `AccessSelections(model, null)`) and `ModifyDefinition(data, model,
  null)`; a 20 mm box became an 8000 mm³ solid. Both nulls must be
  `VT_DISPATCH` nulls.
- **Move Face without references.** `InsertMoveFace3` with
  `TranslationParams` (dx, dy, dz in metres) or `RotationParams` (origin,
  then angles about x, y, z in radians) needs no direction or axis
  selection. A translate by `Distance` with no direction reference builds
  nothing.
- **A face fillet's side is set after it is built.**
  `ISimpleFilletFeatureData2.ReverseFaceNormal(set)` is a property with an
  index: set it with `InvokeTypes(53, 0, 4, (24, 0), ((3, 1), (11, 1)), set,
  value)`. At creation it is ignored; through `GetDefinition`,
  `AccessSelections` and `ModifyDefinition` it works, but which pair gives
  which corner depends on the faces and some pairs fail. `add_surface_fillet`
  tries every pair and keeps the round nearest a point the caller gives.
- **Untrim needs a distance for outer edges.** `InsertUntrimSurface2` with
  `Distance` 0 closes holes (internal edges) but builds nothing for outer
  edges; `Distance` is a percentage of the face's natural size.
- **Face fillets need `ISimpleFilletFeatureData2`.** `FeatureFillet3` refuses
  face fillets since 2020 whatever the options. `SetFaces` takes
  `swSimpleFilletWhichFaces_e` 1 and 2 (0 is the single-radius set).
- **Fillet profiles need the definition for edges too.** `FeatureFillet3`
  makes circular fillets only. For a curvature-continuous or conic edge
  fillet use `ISimpleFilletFeatureData2`: `Initialize(0)`, `Edges` as a
  `VT_ARRAY | VT_DISPATCH` VARIANT, `DefaultRadius`, then
  `CurvatureContinuous = True`, or `ConicTypeForCrossSectionProfile = 1`
  with `DefaultConicRhoOrRadius = rho`. Probed on the surfacing benchmark sample Q2.
- **Sweep guides go on mark 2.** `InsertSweepSurface3` reads the profile on
  mark 1, the path on mark 4 and guides (sketches or model edges) on mark 2.
  `TwistCtrlOption` is `swTwistControlType_e`: 1 keeps the profile's normal
  constant. A test with profile, path and guide all in one plane built a
  degenerate triangle; test guides out of the path's plane. A profile that
  is one line in a 3D sketch has no plane of its own: with a guide the
  sweep stopped after 2 mm of an 80 mm path (166 mm² for 1520). The same
  line in a Right-plane sketch built the full wall.
- **Mirror surface bodies as bodies.** `InsertMirrorFeature2(True, False,
  False, knit, 0)` with each surface body selected on mark 256 and the plane
  on mark 2; `knit` joins the copy to the original.
- **Edge points: use `CurveParamData`, not `Evaluate2`.** On a straight
  edge, `ICurve.Evaluate2` over `GetCurveParams3().UMinValue..UMaxValue`
  read a 0-10 mm line as -5..5 mm. `CurveParamData.StartPoint` and
  `EndPoint` are right; take the length from `ICurve.GetLength3` and points
  along the edge from `ICurve.GetTessPts`.
- **No planar surface from edges plus a sketch line.**
  `InsertPlanarRefSurface` built nothing from model edges plus a sketch line
  that closes their loop (feature or segment selected, either order, mark
  0), nor from a composite curve of them. Close such openings with
  oversized caps and a mutual trim.
- **Sketch pictures.** `ISketch.GetSketchPictures`; `ISketchPicture`
  `GetPixelmapSize`, `GetSize` and `GetOrigin` fill byref VARIANTs;
  `GetPixelmap` returns 4 ints per pixel, row by row from the top;
  `GetPointOnSketchFromPixel(col, row).ArrayData` is sketch metres. Map to
  the part with the inverse of `ISketch.ModelToSketchTransform` (on the Top
  plane sketch y is part -z).

From the full surfacing benchmark (2026-11-23, `surfacing-full-benchmark-gaps`):

- **Ruled surface: edges on mark 4, plane on mark 1, then fix it by
  definition.** `InsertRuledSurfaceFromEdge2` builds nothing with the edges
  on marks 0-2 or with vector input. It ignores its angle, length and flip
  arguments and takes the type 0-based (2 = tapered) while
  `IRuledSurfaceFeatureData.Type` is 1-based (`swRuledSurfaceType_e`). Set
  `Type`, `Distance` and `Angle` afterwards with `AccessSelections` +
  `ModifyDefinition` (it works here); `180 + angle` sends the band to the
  other side of the edge.
- **Delete Hole closes holes that cross a face seam.**
  `IModelDoc2.InsertDeleteHole()` with an edge of each hole selected (mark 0)
  grows the body's own faces across the hole; it returns None but builds.
  `untrim_surface` cannot, because a hole cut across a seam is a notch in
  each face, not a hole.
- **Boundary-surface end conditions cannot be set through the API.**
  The recorder shows how SOLIDWORKS stores them: curve i of direction d is
  selected with mark `d_bit | (i + 1) << 13`, its tangency face with
  `| 256`, its direction-vector plane with `| 128`, then
  `SetNetBlendCurveData(dir, i, swBoundaryBossTangencyType_e, signed draft,
  length, apply_all)` (a negative draft is reversed), `SetNetBlendDirectionData`
  for both directions and `InsertNetBlend2`. Alignment is not recorded.
  From an out-of-process client every variant (late bound, typed wrapper,
  VT_I2 integers) builds the surface without the conditions. Run inside
  SOLIDWORKS (`RunMacro2`) the edge's curvature to face applies but the
  direction vector's draft and length do not. `IBoundaryBossFeatureData`
  getters read real values only after `AccessSelections`, and
  `ModifyDefinition` succeeds only on a surface built in the GUI. Selecting a
  single sketch segment for `InsertNetBlend` crashed SOLIDWORKS 2025 once;
  select whole sketches.
- **Fill options cannot be set either.** `InsertFillSurface2`'s `Options`
  (bit 1 optimize) and `VCurvatureControlType` (`swContactType_e` per edge)
  changed nothing on a clean loop: every combination gave the same patch.
  An apparent difference only appeared when earlier fills shared the loop's
  edges, so test each option on a clean model. `IFillSurfaceFeatureData`
  reads after `AccessSelections` (`GetPatchBoundary`, `GetCurvatureControl`
  takes the edge), and `ModifyDefinition` accepts `SetCurvatureControl` and
  `OptimizeSurface`, but the fill then loses its body.
- **Cavity volume.** `IModeler.CreateBodyFromBox3`'s first point is the
  centre of the box's **base** face; the box rises `height` along the axis.
  Intersect with `IBody2.Operations2(15901, box, byref int)`. Suppressing the
  Shell (to get the unshelled solid) silently does nothing while a feature
  editor is open in SOLIDWORKS; check `IsSuppressed` afterwards.
- **`ISketchSegment.ConstructionGeometry` is a property** (read it without
  calling). A revolve's `GetFirstDisplayDimension` chain repeats its
  sketch's dimensions.

## 54. Beam studies: joints, per-length loads, gravity axes and the solver's modal box

Measured live on SOLIDWORKS 2025, 2026-11-14 and 2026-12-02, on a weldment
pipe cantilever with solid support blocks
(`spikes/simulation/probe_beam_benchmarks.py`).

- **Never select a simulation element.** `SelectByID2(..., "SIMELEMENT", ...)`
  on a weldment member's joint hangs SOLIDWORKS in process (3 of 3), with or
  without a redraw, on a new or saved part. No API call lists or returns
  joints, and `AddRestraint` refuses a beam's end edges (err 16) and its
  sketch end point (err 17). Support and point-load a frame through solid
  blocks it touches instead.
- **Recalculate joints, or nothing is connected.** A new static study
  treats a weldment member as a beam, but a beam end touching a solid face
  is not connected until `BeamManager.GetJointGroup` → `JointsBeginEdit`,
  `IncludeAllSelectedBeam = True`,
  `IncludeTreatAsJointForClearanceLessThan = True` (put-only),
  `CalculateJoints()`, `JointsEndEdit()`.
- **An unconnected study blocks `RunAnalysis`.** The solver (`star.exe`)
  opens a modal "Excessive displacements detected" Yes / No / Cancel box and
  `RunAnalysis` waits on it until someone answers. Clicking No finishes the
  solve with ~10¹¹ mm displacements and 0 N reactions.
- **The per-length flag of `AddForce3` applies a total.** 2000 with the flag
  set gave 2000 N on a 1.5 m beam. Multiply N/m by the beam length and apply
  the total.
- **Gravity values are in the reference plane's axes.**
  `SetGravitationalAcclerationValues(0, 0, -9.81)` with Top Plane pulls down
  model Y; `(0, -9.81, 0)` pulls along model +Z.
- **`GetBeamMinMaxStress` components.** 1 is bending (M·c/I exact), 3 the
  worst case (matched both bending and P/A); 0 matched P/A under axial load
  but also read ±192 MPa under pure bending, so do not label it as axial
  stress alone. Beam axial area is the profile's, not volume / length.
- **Keep the solid component alive while converting.** A
  `CWSolidBody` whose `ICWSolidComponent` (from
  `SolidManager.GetComponentAt`) has been released throws
  RPC_E_SERVERFAULT on `ConvertToBeamBody`. A helper that returns only the
  bodies and drops the components (as `SimulationSession.solid_bodies`
  does) breaks it; hold the components until the conversion is done.
- **Name a beam by its body.** `BeamManager.GetBeamBodyByName(<CWSolidBody.SolidBodyName>)`
  returns the beam for a body that is one and None otherwise; the study's
  SolidManager lists every body whatever its treatment. Defaults on a
  1.5 sch 40 pipe: torsional constant 257 976 mm⁴ (2I), shear factors
  0.505629.
- **Conversions.** `CWBeamBody.ConvertToSolidBody()` returns None and works;
  `CWSolidBody.ConvertToBeamBody()` returns 0. `DeleteStudy` on a study with
  fixtures hangs: close the scratch part without saving instead.
- **Recalculating joints discards the mesh.** Run the joint step before
  `CreateMesh`, never between it and `RunAnalysis`: in that order
  `RunAnalysis` returns 23 (MeshNotFound).
- **A force on beams.** `AddForce3` with SelectionType 2, RefDirType 2 (a
  plane), Ucode 4 and Comps `[0, 0, F, 0, 0, 0]` on the beam's part body
  (`IBody2`) puts F newtons along the plane's normal on the whole beam
  (3000 N on a 1.5 m cantilever reacted 3000.01 N).
- **Do not edit a gravity load you listed.** On the `ICWGravity` that
  `GetLoadsAndRestraints` returns (`Type` 4), `GravityBeginEdit` works but
  `SetReferenceEntity` throws RPC_E_SERVERFAULT, bare or as a VARIANT.
  Replace it: `DeleteLoadsAndRestraints(<Name>)`, then `AddGravity`.
  `GetGravitationalAcclerationValues(x, y, z)` reads the stored vector back
  as a tuple.
- **A truss end does not bond to a solid face.** A beam end touching a solid
  block connects once joints are recalculated; a truss end does not. A cable
  (truss) hung from a fixed block was a mechanism, and the iterative solver
  ran for 2.5 hours at an empty progress bar without the modal box. Make
  such a member a slender beam (its bending stiffness is negligible); keep
  trusses for members whose both ends meet other beams.
- **A straight member's length.** `IBody2.GetMassProperties(1.0)` gives the
  moments at the centre of mass (6-11: XX, YY, ZZ, XY, ZX, YZ); the long
  axis has the smallest moment. Its extent between two `GetExtremePoint`
  calls along ±axis read 1500.0 mm on a 1500 mm pipe. The sign of the
  products is undocumented: try both and keep the longer extent.

## 55. Frequency and buckling studies: creation, result tuples, pre-stress

Measured live on SOLIDWORKS 2025, 2026-12-02
(`spikes/simulation/probe_frequency_buckling.py`), on a 20 x 20 x 400 mm
steel bar and a 1500 mm pipe beam on solid blocks.

- **Create by type.** `CreateNewStudy3(name, 1 frequency | 2 buckling, 0,
  err)`. Options: `FrequencyStudyOptions.NoOfFrequencies` (default 5,
  `Options` 0 = by count) and `BucklingStudyOptions.BucklingModes`
  (default 1); both read back once set.
- **Re-creating a study loses its type.** A helper that deletes and
  re-creates a study with `CreateNewStudy3(name, 0, 0)` (to make an empty
  study inherit the part's material) turns a frequency study into a static
  one, silently: the next "frequency" solve is a static solve. Pass the old
  `AnalysisType` and re-apply the options.
- **Result tuples are flat.** `GetResonantFrequencies(err)`: (mode, rad/s,
  Hz, period s) per mode. `GetMassParticipation(err)`: (mode, x, y, z) per
  mode. `GetBucklingLoadFactors(err)`: (mode, factor) per mode. Each
  returns None on the other study type. `GetMaximumAvailableSteps()` is
  the mode count.
- **Loads pre-stress a frequency study.** They are not ignored: 1000 N of
  compression lowered the bar's f₁ from 104.80 to 103.67 Hz, against
  f₁ √(1 − P/P꜀ᵣ) = 103.58 Hz.
- **No modal box in the cases tried.** Buckling under tension solves with
  negative factors; buckling without a load returns 30 (InvalidLBC) at
  once.
- **Accuracy with the default high-quality mesh:** bar f₁ +0.03 % and Euler
  factor +0.02 %; pipe beam on solid blocks: column factor -1.8 %,
  cantilever f₁ -0.5 %.

## 56. Assembly studies: component faces, contacts, bolts and pins

Measured live on SOLIDWORKS 2025, 2026-12-03
(`spikes/simulation/probe_assembly_simulation.py`), on small assemblies of
saved parts inserted at offsets.

- **Component faces work.** Faces from `FaceEdgeSelector.component_faces`
  (geometry in the part's own coordinates) are accepted by `AddRestraint`,
  `AddForce3`, `CreateContactSet` and `AddPinConnector`.
- **`SetGlobalContact` does not change the solve.** `GetGlobalContact`
  (two out-parameters) reads the new type back, but the components stay
  bonded: a pin carried 3 N of 1000 N and a bolt 11 N until local contact
  sets were added. Use `CreateContactSet`.
- **Contact-set codes.** `CreateContactSet` takes 0 no penetration, 1
  bonded, 2 free (3: err 11); `ContactSetType` reads them back as 0, 1, 3.
  In frequency and buckling studies a no-penetration set solves as bonded.
- **Bolts take hole rim edges.** `AddBoltConnector(0, head, nut, err)` with
  the hole cylinders gives err 11 (select edge); the circular edges of the
  holes where head and nut sit work. Set `BoltShankDiameterValue` and
  `PreLoadForceValue` inside `BoltConnectorBeginEdit` / `EndEdit`.
- **A bolt preload is a torque by default.** Set `PreLoadForceType = 0`
  (`swsPreloadForce_e` axial; 1 is torque) and `BoltUnit = 0` (SI) before
  `PreLoadForceValue`. Left alone, 1000 reads as 1000 N·m and a 4 mm bolt
  solves to about 1.25 MN axial (nut factor 0.2), while the getters still
  echo 1000.
- **Two bolt dialogs block `RunAnalysis`.** A zero preload ("Pre-load in at
  least one bolt connector is zero") and no local contact between the
  bolted parts ("Contact is not defined for bolt connectors"), each a
  Yes / No box. A positive preload and a contact set avoid both.
- **`GetConnectorForces2(1, name, 0, err)`**: 16 values per location -
  shear x, y, z, resultant; axial x, y, z, signed; bending x, y, z,
  resultant; torque x, y, z, signed; units 0 = N and N·m (1 = lbf).
- **Pins take the hole cylinders.** `AddPinConnector(faces_a, faces_b,
  err)`; `IncludeTypeWithKey = True` keys it (it then carries torque).
- **Connectors live among the loads.** The loads-and-restraints manager lists
  bolts (`Type` 36) and pins (`Type` 34) beside fixtures and loads; skip them
  when counting loads.
- **Materials per component:** `SetLibraryMaterialToAllBodiesByCompName(
  comp, "SOLIDWORKS Materials", name)` returns 0 and sticks.
- **Reactions** keep the part layout (nine values per node); summed, they
  balance the load on an assembly too.
- **A solve can fail once after an earlier failed solve.** Twice, the first
  solve after a failed one stopped on "Surface-to-surface bond: Source
  surface/edge is not defined properly", then "<study> : Failed"; once the
  dialogs were dismissed `RunAnalysis` still returned 0, with no results.
  The same setup then solved in 1.5 s, nine times in a row. Check
  `Results` after `RunAnalysis`, and run the study again.
- **`insert_component` places the part's centre** (bounding box) at the given
  point, not its origin: a 50 mm bar inserted at x = 0 spans -25 to 25.

## 57. Study setup: torque axes, symmetry, deleting, mesh controls, point results

Measured live on SOLIDWORKS 2025, 2026-12-03
(`spikes/simulation/probe_setup_controls.py`), one case per process.

- **A torque needs a reference axis.** `AddForce3(2, 0, 2, ...)` with the
  torque in `TorqueNFVal` (N·m by default) and a reference axis feature as
  `RefGeom` works; the cylindrical face as `RefGeom` fails with error 10
  (`CannotApplyForce`) under `RefDirType` 0 or 2.
- **Symmetry is restraint type 2** on a planar cut face; a half model
  matched the whole bar to 0.03 %.
- **`AddBearingLoad` can crash SOLIDWORKS.** With `Nothing` as the
  coordinate system it returns error 3 (`CoordinateSystemEmpty`); with a
  coordinate-system feature made by `InsertCoordinateSystem` it killed the
  process (RPC failure). Do not call it.
- **The setup listing.** `GetLoadsAndRestraints(i)` gives `Type` 2 for a
  fixture and 3 for a load; `RestraintType` / `ForceType` tell the kind
  (symmetry 2, torque 2). A torque's `EntityCount` counts its axis too.
- **Deletes report nothing.** `DeleteLoadsAndRestraints(name)` and
  `ICWMesh.DeleteMeshControl(name)` return `None`, also for a name that does
  not exist. Look the name up first and read the listing back after.
- **Mesh controls.** `ApplyMeshControl(entities, err)` returns the control
  at the global element size, ratio 1.4, `Units` 0 (mm). Set
  `ElementSize` and `Ratio` between `MeshControlBeginEdit` and
  `MeshControlEndEdit` (returns 0); the next mesh applies it. A 0.5 mm
  control on an 8 mm hole doubled the elements and moved the peak stress
  from 10 % low to 1.2 % of the hand value.
- **Results at points.** `GetDisplacementAtPoints` returns `None` whatever
  the point format. Instead, `ICWMesh.GetNodeDataFromEntity(body, count)`
  gives flat `[node, x, y, z]` in metres (no `GetNodeLocation` needed; it
  raises "Parameter not optional"), and `GetDisplacementForEntities` /
  `GetStressForEntities2(True, ...)` on the same body give flat
  `[node, value]` pairs. A component is accepted as the entity and gives
  its own nodes only.
- **Node coordinates are model coordinates.** On an assembly the nodes come
  in assembly space; map a component's part point with its
  `Transform2.ArrayData` (nine rotation values, then the translation in
  metres) before searching.
- **A surface point can be more than 1 mm from every node.** On a 4 mm mesh
  a point on a shaft's surface was 1.007 mm from its nearest node; the
  server's on-model limit is the larger of 1 mm and the global element size.
- **Adding a mesh control makes the mesh stale.** After `ApplyMeshControl`
  the study's `MeshState` is no longer current, so the next solve remeshes;
  `mesh_study` first to see the element count.
- **`Select4` on a cylindrical face, then `InsertAxis2(True)`** makes a
  reference axis along it (the last feature, `Axis1`); a torque takes that
  axis as `RefGeom`. A positive torque turned right-handed about the
  cylinder surface's axis direction.
- **A solve that never returns, then `NewDocument` failing,** means the
  SOLIDWORKS session itself went bad (2026-12-03): the same calls ran in
  2 s after a restart.

## 58. Part features: selection marks, Hole Wizard values, combine and split

Measured live on SOLIDWORKS 2025, 2026-12-04
(`spikes/features/probe_part_features.py`); every volume matched the hand
value exactly.

- **Shell and rib return nothing.** `IModelDoc2.InsertFeatureShell` and
  `IFeatureManager.InsertRib` build the feature but return `None`: check
  the feature count and the volume. Shell takes the removed faces at mark 0;
  rib takes its sketch by name at mark 0.
- **Draft marks:** neutral face at mark 1, faces to draft at mark 2.
  `FlipDir` False widened a block upwards from its bottom face; True
  narrowed it.
- **Linear pattern marks:** seed features at mark 4, direction 1 at mark 1,
  direction 2 at mark 2; `DName` empty for an edge, the plane's or axis's
  name otherwise. Patterning a cut works (a circular pattern of one does
  not). A reference axis can point the "wrong" way: the instances then land
  off the part and the pattern changes nothing until `FlipDir` is set.
- **Hole Wizard `HoleWizard5`:** the face picked with `SelectByID2("",
  "FACE", x, y, z, ..., mark 0)`; the hole goes at that point. Sizes are
  SOLIDWORKS' own strings: `Ø10.0` for an ISO drill size, `M6x1.0` for an
  ISO tapped hole, `M6` for a counterbore or countersink. For a tapped hole
  `Value1` is the thread depth and `Value6` the drill angle in radians; left
  at 0 the thread silently becomes 2 in. A tapped hole is cut at the thread
  diameter to the thread depth. Its cosmetic thread is set afterwards:
  `IWizardHoleFeatureData2.CosmeticThreadType = 1` between
  `AccessSelections(model, null)` and `ModifyDefinition(data, model, null)`,
  both nulls `VT_DISPATCH`.
- **Cosmetic threads hang under the feature they sit on:** the top-level
  feature count does not change; check the returned feature and its
  `ThreadCallout`. The minor diameter comes from the standard, not the
  argument.
- **`InsertCombineFeature`:** 15903 add, 15902 cut, 15901 common. Subtract
  takes the main body plus `ToolVar`; add and common need a `VT_DISPATCH`
  null main body and every body in `ToolVar`, or they return nothing.
- **Split:** the plane at mark 1, `PreSplitBody()` gives the pieces, then
  `PostSplitBody2(pieces, False, origins, paths, "")` with one null origin
  and one empty path *per piece*. Empty arrays, `Empty` or `None` return
  nothing and split nothing.
- **A blind simple hole needs `Value2`** (its drill angle, radians): with
  every `Value` 0 a 10 x 12 mm hole cut 10 134 mm3. A blind simple hole
  reads back no diameter or depth.
- **A tapped thread must stop short of the hole:** a thread as deep as the
  hole (M6, 12 mm, 12 mm) built a feature that cut nothing. A tapped hole is
  cut at the thread diameter to the thread depth, then the tap drill, then
  the drill point.
- **More hole centres:** the hole's first sub-feature is its position
  sketch. Select it, `EditSketch`, map each model point with
  `ModelToSketchTransform` (`IMathUtility.CreatePoint` and
  `MultiplyTransform`, both flagged as methods), `CreatePoint`, then
  `InsertSketch(True)` and `EditRebuild3`. The picked point lands about
  0.1 mm off, so set its coordinates too (`ISketchPoint.SetCoords`).
- **Bodies by point:** `IFace2.GetBody()` must be flagged as a method under
  late binding, or it reads nothing.
- **A plane that misses the part still splits:** `PreSplitBody` returns the
  whole body and `PostSplitBody2` builds a Split that changes nothing. Judge
  the split by the body count.

## 59. Configurations, dimensions per configuration, and equations

- **`AddConfiguration2(name, "", "", 0, "", "", True)`** copies the
  active configuration and activates the new one; option 128
  (`DontActivate`) adds it without switching. The copy keeps every
  dimension value (the volume is unchanged).
- **`ShowConfiguration2(name)`** returns True, or False for an unknown
  name. **`DeleteConfiguration2(name)`** returns False (and deletes
  nothing) for the active configuration, the last one and an unknown name.
- **`IDimension.SetSystemValue3(value, which, names)`** (1 this, 2 all,
  3 named, names a `VT_ARRAY|VT_BSTR`) applies as asked and returns 0, but
  it also returns 0 for an unknown name: check names first.
- **Do not read back with `GetSystemValue3(3, [name])`.** It returns 0.0
  for a configuration that needs a rebuild (any configuration a scope-2 set
  touched) and for an unknown name, while the value is really there. Read
  in a configuration by activating it, reading `SystemValue`, and switching
  back.
- **Equations: use `IEquationMgr.Add2(index, text, True)`**, not `Add3`.
  `Add3` and `SetEquationAndConfigurationOption` return -1 under late
  binding with every `ConfigNames` form tried (None, a list, `VT_BSTR` and
  `VT_VARIANT` arrays, `VT_EMPTY`) and for every scope, so equations are
  added for all configurations only. `Add2` returns the new index
  (-1 appends, 0 inserts at the front) or -1 for an unknown name, bad
  syntax or a circular equation, and then adds nothing.
- **Edit by putting the indexed `Equation` property:**
  `eq._oleobj_.Invoke(dispid, 0, DISPATCH_PROPERTYPUT, 0, i, text)`. A bad
  text is dropped silently (the old text stays): read `Equation(i)` back.
- **`Value(i)` is in model units** (25.0 for a 25 mm depth). `Delete(i)`
  returns -1 for a bad index. `EvaluateAll` returns -1 even when every
  equation is fine, and `Status` echoes the last call's result: neither is
  a check. `EditRebuild3` alone makes dimensions follow.
- `GetCount` must be flagged as a method, or it reads as a bound method.
- Two things SOLIDWORKS does not refuse cleanly, so the tools check them
  first: a second equation for a name that already has one, and deleting a
  global variable other equations still use (that leaves them broken).
  `add_equation` also compares the count before and after a refused `Add2`
  and deletes any entry left behind.

## 60. Drawing views, dimensions, sheet setup and the title block

Measured on SOLIDWORKS 2025 with a 60 x 40 x 10 mm plate and a 10 mm hole
(`spikes/drawings/probe_drawing_details.py`):

- **Model to sheet:** `IView.ModelToViewTransform.ArrayData` is
  `[R (9), t (3), scale, ...]` and a model point maps as
  `sheet = t + scale * (p . R)` (row vector), in metres. `IMathPoint`
  `MultiplyTransform` raises "Member not found" under late binding: do the
  arithmetic. It holds for model and projected views; a **detail view's
  transform (and its `Position`) has its own origin**, not the sheet's.
- **A new drawing from the default template is 2:1 with no sheet format**
  (`GetProperties2` `[0, 13, 2, 1, ...]`), and a placed view follows the
  sheet's scale until it is given its own (#74).
- **`GetOutline` carries a margin** of about 4.3 mm on each side at 1:1 and
  2:1 but about 5.9 mm at 1:2 (it is not fixed), and a parent's outline
  grows once a section line is drawn in it: size a view from its model box
  mapped through the transform, not from its outline.
- **Section:** `ActivateView(parent)`, `SketchManager.CreateLine` in sheet
  metres across the view (the line stays selected), then
  `CreateSectionViewAt5(x, y, 0, label, 0, None, 0)`; the view's `Type` is 2,
  `GetBaseView` the parent.
- **Detail:** `CreateCircleByRadius` in sheet metres (radius = model radius
  times the parent's scale), then `CreateDetailViewAt4(x, y, 0, 0, s1, s2,
  label, 0, True, False, False, 0)`; `Type` 3, name "Detail View B (2 : 1)".
  Its outline is not the circle's size: check a detail by its scale.
- **Projected:** `ActivateView(parent)` and select it with
  `SelectByID2(name, "DRAWINGVIEW", 0, 0, 0, False, 0, <VT_DISPATCH null>,
  0)` before each `CreateUnfoldedViewAt3(x, y, 0, False)`; the side is where
  the point lies. `Type` 4. Without re-selecting, a second call returns None.
- **Picking view geometry by a model point:** `IView.GetVisibleEntities2(
  <VT_DISPATCH null>, 1)` lists the view's edges; the one whose
  `IEdge.GetClosestPointOn(x, y, z)` (model metres) is nearest the point is
  exact (0.0 mm on the plate), and `IView.SelectEntity(edge, append)` selects
  it. `SelectByID2("", "EDGE", sheet_x, sheet_y, ...)` at the mapped point
  also works but misses a point exactly on an outer edge. **A detail view
  lists no visible entities, and `SelectByID2` finds nothing in it in sheet
  or its own coordinates**: dimension in the parent view.
- **Dimensions:** with the edges selected, `IModelDoc2.AddDimension2(x, y,
  0)` (sheet metres for the text): two parallel edges give their distance (`Type2` 2), a circle its
  diameter (`Type2` 6, prefix `<MOD-DIAM>`). `IModelDocExtension.AddDimension`
  returned None. Read `GetDimension2(0).SystemValue` (metres, radians);
  `Value` is in document units, so it is mm only in a mm document. A point
  off the part selects nothing.
- **`AutoDimension(1, 1, 1, 1, 1)`** with the view active returns 1 and adds
  baseline dimensions (30, 20, 40 on the plate).
- **`AddHoleCallout2(x, y, 0)`** on a selected hole edge works on a plain cut
  ("<MOD-DIAM>" + value + " THRU") and a Hole Wizard hole
  ("<MOD-DIAM> 10.00 THRU ALL"); read `GetText(1)` and `GetText(2)`.
- **Sheet:** `SetupSheet5(name, size, size, s1, s2, first_angle, "", 0, 0,
  "Default", True)` with the format code equal to the paper size code loads
  that standard format (A4 = 6, A3 = 8, `a3 - landscape.slddrt`); format 0
  loads the A-size format whatever the paper. Custom (12) needs a format
  file. Read back with `ISheet.GetProperties2()` (flagged as a method):
  `[size, format, s1, s2, first_angle, width_m, height_m, ...]`.
- **Note text height:** `IAnnotation.GetTextFormat(0)`, set `CharHeight`
  (metres) on it and hand it back with `SetTextFormat(0, False, format)`.
  `INote.SetTextFormat` takes two arguments, the second the format object: a
  height passed there fails.
- **Title block (standard formats):** notes read the drawing's `$PRP:`
  `DrawnBy`, `DrawnDate`, `CheckedBy`, `CheckedDate`, `EngineeringApproval`,
  `EngAppDate`, `CompanyName`, `Revision` (and others), and the model's
  `$PRPSHEET:` `Description` (the title), `Material`, `Finish`, `Weight`;
  the drawing number shows the file name. Drawing properties written with
  `CustomPropertyManager("").Add3(name, 30, value, 2)` show after a rebuild.
- **Inspection:** `GetFirstView` is the sheet; `GetNextView` walks views.
  `IView.GetDisplayDimensions()` and the `GetFirstAnnotation3` /
  `GetNext3` chain (dimension 4, center mark 13) read every annotation.

## 61. Sketch trim, extend and convert entities

Measured on SOLIDWORKS 2025 on a Top Plane sketch
(`spikes/sketch_edits/probe_sketch_edits.py`):

- **Select the entity first, then pass a sketch point.** `SketchTrim(option,
  x, y, 0)` and `SketchExtend(x, y, 0)` do nothing with nothing selected; the
  point is in sketch metres (not model coordinates).
- **Don't trust the return.** `SketchTrim(0, ...)` (closest) returned False
  although it trimmed. Read the sketch back (`GetSketchSegments`).
- **A piece with nothing to trim back to is deleted**, the whole entity.
- **Corner (1):** both entities selected, the point between them: they are
  trimmed or extended to meet.
- **Convert:** select a face, then `SketchUseEdge3(False, False)`. The probe
  selected it by a model point (`SelectByID2("", "FACE", ...)`), but that pick
  takes whatever is in front of the point in the view (#34), so the tool finds
  the face or edge by its geometry and selects it with `Select4`. Converting an
  edge that lies on an existing line adds an overlapping duplicate that breaks
  the profile.
- Segments: `ISketch.GetSketchSegments`, `GetType` (0 line, 1 arc),
  `GetLength`, `GetStartPoint2` / `GetEndPoint2` (sketch metres). Converted
  segments are not in the adapter's entity registry until registered.

## 62. Auxiliary views and balloons

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_balloons_auxiliary.py`):

- **Auxiliary view:** activate the parent, select the edge through the view
  (`GetVisibleEntities2` + `IView.SelectEntity`, as for dimensions), then
  `CreateAuxiliaryViewAt2(x, y, 0, False, label, True, flip)`. It makes a
  type-5 view whose `GetBaseView` is the parent; SOLIDWORKS snaps it onto
  the edge's normal whatever point is given. The view is turned to lie
  square to the edge, so `GetOutline` is the axis-aligned box round it: for
  a 70.71 x 10 mm view at 45 degrees, 57.07 mm square (less the margin).
- **Balloons:** `CreateAutoBalloonOptions()` (`Layout` 1 square, 2 circle,
  3 top, 4 bottom, 5 right, 6 left; `IgnoreMultiple`), then with the view
  activated and selected (`SelectByID2(name, "DRAWINGVIEW", ...)`)
  `AutoBalloon5(options)`. Its return is a tuple of notes; read the view
  instead: its notes with `INote.IsBomBalloon()` true, `GetText()` the item
  number. No BOM table is needed. A second call on the same view adds none.

## 63. Revolved, swept and lofted cuts

Measured on SOLIDWORKS 2025 (`spikes/cut_features/probe_cut_features.py`),
each against a hand volume:

- **Revolved cut:** select the sketch (with its own centreline) under mark
  0, then `FeatureRevolve2(SingleDir, True, False, True, Reverse, False, 0,
  0, angle1_rad, angle2_rad, False, False, 0.0, 0.0, 0, 0.0, 0.0, True,
  False, True)`. Unlike the boss revolve on 2025, it returns the feature. The
  boss revolve returns nothing whether or not it built, so `create_revolve`
  compares `GetFeatureCount` before and after and reads the new feature with
  `FeatureByPositionReverse(0)`.
- **Swept cut:** profile under mark 1, path under mark 4 (appended), then
  `InsertCutSwept5` (22 arguments). For a circle with no profile sketch,
  select only the path and pass `CircularProfile` true with the diameter in
  metres (arguments 20 and 21).
- **Lofted cut:** profiles under mark 1 in order (the rest appended), then
  `IFeatureManager.InsertCutBlend` (12 arguments).
- A cut that misses the part may still return a feature: judge it by the
  volume, and delete it when nothing was removed.
- `create_reference_plane` needs the full plane name (`Front Plane`).

## 64. Sketch fillet, chamfer and split

Measured on SOLIDWORKS 2025 (`spikes/sketch_edits/probe_sketch_corners.py`):

- **Fillet:** select both entities, then `ISketchManager.CreateFillet(radius_m,
  1)`; it returns the arc and cuts both entities back.
- **Chamfer:** select both entities, then `CreateChamfer(type, d1, d2)`: type
  0 takes a distance and an angle in **radians**, type 1 two distances. `d1`
  (and the angle) go to the **second-selected** entity and `d2` to the first,
  whatever order you meant: select the "other" entity first.
- **Split:** `SplitOpenSegment(x, y, 0)` in sketch metres needs no
  selection and returns the two pieces.
- Lines drawn one by one with shared end points meet at a corner; no
  coincident relation is needed for the fillet or chamfer.

## 65. Listing, editing and deleting mates

Measured on SOLIDWORKS 2025 (`spikes/assembly/probe_mates.py`):

- **The mates** are the sub-features of the `MateGroup` feature
  (`GetFirstSubFeature` / `GetNextSubFeature`); `GetSpecificFeature2` gives
  `IMate2` (`Type`, `Alignment`, `Flipped`, `MateEntity(i)` whose
  `ReferenceComponent.Name2` names the component).
- **The value** of a distance or angle mate is
  `IMate2.DisplayDimension.GetDimension2(0)` (`SystemValue` in metres or
  radians). `SetSystemValue3(value, 2, None)` then `EditRebuild3` moves the
  components.
- **Flip:** set `IMate2.Flipped` and rebuild, for a distance or angle
  mate. A coincident, concentric, parallel or tangent mate ignores
  `Flipped` (a robot-arm build on SW 2025: a concentric flip reported
  success and moved nothing): turn it over by its alignment instead,
  `feature.GetDefinition()` (`I<Kind>MateFeatureData`), set `MateAlignment`
  (0 aligned, 1 anti-aligned), `feature.ModifyDefinition(data, model,
  None)`.
- An angle change rotates the component about its own origin: judge a move
  by the whole `Transform2`, not the origin.
- `IsSuppressed2(1, None)` returns a tuple (one flag per configuration).
- Deleting a mate through `delete_feature` works but reports no feature
  removed: the feature count it compares leaves mates out. Read the mate
  group back instead.
- `list_components` does not keep insertion order: find the free component
  from what a mate moved, not from its position in the list.

## 66. Drawing sheets

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_sheets.py`):

- **Add:** `IDrawingDoc.NewSheet4(name, paper, paper, s1, s2, first_angle,
  "", 0, 0, "Default", 0, 0, 0, 0, 0, 0)` loads the paper's standard
  format and makes the new sheet current; the next view lands on it. With
  no name it is `Sheet<n>`; a name in use returns False and adds nothing.
- **List:** `GetSheetNames()`; `Sheet(name)` gives `ISheet`
  (`GetProperties2`, `GetViews`). `IDrawingDoc.GetViews()` returns every
  sheet's views, so the view tools see all sheets.
- **Delete:** select the sheet (`SelectByID2(name, "SHEET", ...)`), then
  `IModelDocExtension.DeleteSelection2(0)`. `EditDelete` deletes nothing.
  Deleting the only sheet makes SOLIDWORKS add a new empty `Sheet<n>`, so
  refuse it.
- Placing a view resets the sheet's scale (as on the first sheet): set the
  scale after the views.

## 67. Revision tables

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_revisions.py`):

- **Insert:** `ISheet.InsertRevisionTable2(True, 0, 0, 1, template, 1,
  True)` with `<install>\lang\english\standard revision block.sldrevtbt`;
  `ISheet.RevisionTable` finds it afterwards. Two header rows: the title,
  then ZONE, REV., DESCRIPTION, DATE, APPROVED.
- **Add:** `IRevisionTableAnnotation.AddRevision(letter)` appends a row with
  today's date and returns an id (`GetRowNumberForId`); an empty letter
  takes the next one. A letter already used is accepted again: check first.
- **Cells:** `ITableAnnotation.Text(row, col)` reads; writing needs a
  property put on `Text` (`_oleobj_.Invoke(..., DISPATCH_PROPERTYPUT, 0,
  row, col, text)`).
- `CurrentRevision` is unreliable (read `C` with rows A, B, B): use the last
  row.

## 68. Importing STEP, IGES and Parasolid

Measured on SOLIDWORKS 2025 (`spikes/import/probe_import.py`):

- `ISldWorks.LoadFile4(path, "r", GetImportFileData(path), errors)` opens a
  STEP or IGES file as a part with real geometry (an exported 24 000 mm³
  block came back as one body of 24 000 mm³). The document is titled after
  the file and has no path until saved.
- For Parasolid `GetImportFileData` returns None; passing None raises a
  type mismatch, a null dispatch (`VARIANT(VT_DISPATCH, None)`) works.
- 3D Interconnect (user preference toggle 691) did not stop `LoadFile4`
  importing geometry, but it is turned off for the import (a native import,
  not a link) and restored.
- The `OpenDoc6` trap in `src/utils/convert_step_to_sldprt.py`
  (`swFileRequiresRepairError`) does not apply to `LoadFile4`.

## 69. Design tables

Measured on SOLIDWORKS 2025 with Excel licensed
(`spikes/design_tables/probe_design_tables.py`):

- **Write the embedded worksheet.** `InsertFamilyTableNew`, then
  `GetDesignTable().EditTable2(False)`; `IDesignTable.Worksheet` is the Excel
  worksheet (row 2: parameter names from column B; rows 3+: a configuration
  in column A, values in mm). `CloseFamilyTable` and `EditRebuild3` make a
  configuration per row. `SetEntryText` cell by cell, and
  `InsertFamilyTableOpen` with a workbook written by Excel, both leave the
  table without values or configurations.
- **Never remove a row**: SOLIDWORKS asks in a modal "Delete
  Configurations?" dialog and the call hangs until someone answers.
- **Read back** with `GetEntryText(row, col)` (row 0 the header from column
  1). `GetHeaderText` returns garbage.
- **Delete**: `DeleteDesignTable()` does nothing; select the
  `DesignTableFeature` (under `Tables`) and `DeleteSelection2(0)`. The
  configurations keep their values. `GetDesignTable()` returns a stale
  object afterwards (`Attach` False): check the feature tree.
- With Excel's licence expired, `SetEntryText` raises Excel's licence
  error; the tools report `excel_unavailable` when no worksheet opens.

## 70. Parasolid and 3MF export

Measured on SOLIDWORKS 2025 (`spikes/export/probe_export_formats.py`):

- `SaveAs3(path, 0, Silent)` writes `.x_t`, `.x_b`, `.3mf` (and `.sat`) by
  the extension, but **returns 0 even when the file is written**: judge the
  export by the file.
- A text Parasolid file starts with the `**PARASOLID` banner; both
  encodings import back with `LoadFile4` (#68).
- A 3MF file is a zip with `3D/3dmodel.model` (`unit="millimeter"`), the
  mesh (`vertex`, `triangle`) and a thumbnail.

## 71. Exploded views

Measured on SOLIDWORKS 2025 (`spikes/assembly/probe_explode.py`):

- `IConfiguration.AddExplodeStep2` fails (error 2) until
  `IAssemblyDoc.CreateExplodedView()` has made the view; that call also
  adds an automatic step ("Chain1") that moves parts: delete it with
  `DeleteExplodeStep("Chain1")`. Don't rely on `CreateExplodedView`'s
  return either way.
- Select the components under **mark 1** and a direction entity (an
  assembly plane) under **mark 2**; with mark 0 for both the step fails
  (error 3).
- `ExplDirIndex` picks an axis of the selected entity: **2 is a plane's
  normal** (Right Plane +x, Top Plane +y, Front Plane +z); 0 is the plane's
  own x axis (Right Plane's is model -z). `ReverseDir` flips it.
- `ShowExploded2(show, "Exploded View1")` works; with an empty view name it
  returns False and does nothing. `IsExploded` follows it, and component
  `Transform2` follows the exploded positions.
- `IExplodeStep.GetComponentXform()`'s translation is the step's move.

## 72. Surface finish symbols

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_surface_finish.py`):

- Select the edge first (as for dimensions), then
  `IModelDocExtension.InsertSurfaceFinishSymbol3(type, 0, x, y, 0, 0, 0,
  allowance, other, method, sampling, max_ra, min_ra, spacing)`: the symbol
  attaches to the edge. With nothing selected it lands unattached at the
  view's origin, whatever x and y say.
- `ISFSymbol.GetSymbol()` is the type (0 basic, 1 machining required, 2
  machining prohibited); `GetText(i)`: 1 allowance, 2 method, 3 sampling
  length, 5 maximum roughness, 6 minimum roughness.

## 73. Sketch text

Measured on SOLIDWORKS 2025 (`spikes/sketch_text/probe_sketch_text.py`):

- `IModelDoc2.InsertSketchText(x, y, 0, text, 0, 0, 0, 100, 100)` (not
  `ISketchManager`) in an open sketch returns an `ISketchText`: `Text`,
  `GetCoordinates()` in metres, `GetEdges()` the outline.
- Height and font live on `GetTextFormat()` (3.175 mm Century Gothic by
  default): set `CharHeight` (metres), `TypeFaceName`, `Bold`, `Italic` on
  that object and call `SetTextFormat(False, format)` once.
- Any font name is accepted and read back as given; Windows draws a
  substitute for an unknown one.
- A `ForceRebuild3` between closing the text sketch and extruding it made
  the extrusion fail; extrude straight away.

## 74. Moving, aligning and scaling drawing views

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_view_layout.py`):

- Write `IView.Position` and `IView.ScaleRatio` as a typed array:
  `ole.Invoke(ole.GetIDsOfNames("Position"), 0, DISPATCH_PROPERTYPUT, 0,
  VARIANT(VT_ARRAY | VT_R8, [x, y]))`. A plain tuple through late binding
  lands shifted ((0.100, 0.160) became (0, 0.100)) with no error.
- `GetAlignment()`: 1 a parent with projections, 2 a projected view, 0
  free. Moving a parent carries its projections; a projected view only
  moves along its free axis until `RemoveAlignment()`.
- `AlignWithView(1, base)` aligns horizontally, `AlignWithView(3, base)`
  vertically; `AlignHorizontalTo(name)` does nothing.
- A view's own scale needs `UseSheetScale = False` before `ScaleRatio`;
  `UseSheetScale = True` puts it back.

## 75. Mass properties of one assembly component

Measured on SOLIDWORKS 2025 (`spikes/assembly/probe_component_mass.py`):

- The assembly's `Extension.CreateMassProperty2()` with `SelectedItems`
  set to `[component]` (`VT_ARRAY | VT_DISPATCH`) and `Recalculate()` reads
  that component, centre of mass in assembly coordinates.
- The selection sticks: a `CreateMassProperty2` made later, even in a
  later call, still measures the last `SelectedItems`. Measure the whole
  assembly with every component selected, never with nothing selected.
  `get_component_mass_properties` and `get_body_mass_properties` end with
  every component or body selected, so a later reading finds the whole model.
- `IComponent2.GetBodies3(0)` raises "Parameter not optional" under late
  binding.

## 76. Part, body and face colours

Measured on SOLIDWORKS 2025 (`spikes/appearance/probe_appearance.py`):

- `IModelDoc2.MaterialPropertyValues`, `IBody2.MaterialPropertyValues2`
  and `IFace2.MaterialPropertyValues` are nine numbers 0 to 1: RGB,
  ambient, diffuse, specular, shininess, transparency, emission.
- Write them as a typed `VT_ARRAY | VT_R8` (as in #74): a plain tuple
  through late binding stores all zeros, silently.
- A body or face with no colour of its own reads `None`;
  `IBody2.RemoveMaterialProperty(1, None)` /
  `IFace2.RemoveMaterialProperty2(1, None)` take it off.
- `IPartDoc.GetBodies2` returns the bodies in a different order after a
  rebuild: pick a body by a point on it.

## 77. Listing and replacing file references

Measured on SOLIDWORKS 2025 (`spikes/references/probe_references.py`):

- `ISldWorks.GetDocumentDependencies2(path, traverse, search, read_only)`
  reads a file on disk (open or not) as a flat tuple `(name, path, ...)`.
  It returns the stored path even when that file is gone: check the disk.
- `ISldWorks.ReplaceReferencedDocument(document, old, new)` works only on a
  closed document; it returns False when the document is open or does not
  reference `old`, with no other sign.

## 78. Printing without dialogs

Measured on SOLIDWORKS 2025 (`spikes/print/probe_print.py`):

- `IModelDocExtension.PrintOut4(printer, file, spec)` with
  `GetPrintSpecification()` prints with no dialog, but by default only the
  current sheet. `ResetPrintRange()` then `AddPrintRange(first, last)`;
  only the last range added counts.
- An unknown printer name raises nothing and the job goes to the default
  printer: check the name against `win32print.EnumPrinters` first.
- A printer on the `PORTPROMPT:` port (Microsoft Print to PDF) asks where
  to save unless `PrintOut4` gets a file name.

## 79. Notes on the 3D model

Measured on SOLIDWORKS 2025 (`spikes/annotations/probe_model_notes.py`):

- `IModelDoc2.InsertNote(text)` in a part makes a note in "Unassigned
  Items"; with a face selected first it gets a leader to the face.
  `IAnnotation.SetPosition(x, y, z)` takes model metres (an attached note
  stays in its face's plane).
- `IEntity.Select4(False, None)` is a type mismatch: pass a null
  `VT_DISPATCH` (as #11).
- To delete one, `IAnnotation.Select2(False, 0)` then
  `Extension.DeleteSelection2(0)`; `Select3(False, null)` does not select.

## 80. Intersection curves

Measured on SOLIDWORKS 2025 (`spikes/sketch_edits/probe_intersection.py`):

- `IModelDoc2.Sketch3DIntersections()` adds, to the open sketch, the curves
  where its plane cuts the selected faces.
- With the sketch open, `SelectByID2("", "FACE", x, y, z, ...)` at points on
  the sketch plane picked one face of four. Resolve the faces to `IFace2`
  handles by point and select them with `IEntity.Select4(append, null)`.

## 81. Component patterns and mirrors

Measured on SOLIDWORKS 2025 (`spikes/assembly/probe_component_pattern.py`,
`probe_mirror_component.py`):

- `FeatureLinearPattern5` / `FeatureCircularPattern5` in an assembly
  pattern the components selected with **mark 1** along / round the edge
  selected with **mark 2**; the other way round they return None. The
  direction follows the edge's sense (`FlipDir1` reverses it).
- `IAssemblyDoc.MirrorComponents3(plane_feature, [comp], [0], False, [],
  False, None, 0, "", "", 0, False, False, False)` makes a copy; its origin
  is turned, so compare centres of mass, not origins.
- `insert_component` takes millimetres.

## 82. 3-point arcs, and the dome that builds nothing

Measured on SOLIDWORKS 2025 (`spikes/sketch_edits/probe_3point_arc.py`,
`spikes/features/probe_dome.py`):

- `ISketchManager.Create3PointArc(start, end, through)` (sketch metres)
  draws the arc; with three points on one line it still returns an object
  and adds nothing, so check the points and read the length back.
- `IModelDoc2.InsertDome(height, reverse, elliptic)` with a planar face
  selected returns None, adds no feature and leaves the volume unchanged,
  elliptic or reversed. `IFeatureManager` has no `InsertDome` and
  `swFeatureNameID_e` has no dome: there is no route to a dome.

## 83. Steady-state thermal studies

Measured on SOLIDWORKS 2025 (`spikes/simulation/probe_thermal.py`):

- `CreateNewStudy3(name, 3, 0, err)` makes a thermal study (steady state by
  default). It needs no fixture.
- `AddTemperature / AddHeatPower / AddHeatFlux / AddConvection(faces, err)`
  return the load; set its value between `<Kind>BeginEdit()` and
  `<Kind>EndEdit()`: temperature `Unit = 2` (Celsius) then
  `TemperatureValue`; `HPValue` W; `HFValue` W/m^2;
  `ConvectionCoefficient` W/m^2.K and `BulkAmbientTemperature` in **kelvin**.
- `GetMinMaxThermal(component, 1, null, 2, err)`: steady-state results are
  **step 1**; step 0 returns None with error 2.

## 84. Flow Simulation: the documented API, and rebuild before solving

Measured on SOLIDWORKS 2025 with Flow Simulation 2025
(`spikes/simulation/probe_flow.py`):

- `GetAddInObject("FloWorks.App")` returns an object with no names
  reachable from Python, and it refuses `IAppApi`. Use the documented API:
  `Dispatch("NIKCommonApi2.BaseApiObject")`,
  `LoadProductAPI2("Flow Simulation", "2025")`, `Attach2RunningObject()`,
  `ActiveDocument()`. **Keep the API object alive** while using what it
  returned: once it is released, the document handle fails with
  RPC_E_DISCONNECTED (-2147417848).
- Its members are late-bound methods or properties: call `Attach2RunningObject()`,
  `EnumFeatures()`, `GetGoalName()`; read `Name`, `Type`, `Value`.
- Parameters are found by `Type` in `IParametrizedFeature.EnumParameters()`
  (41 the condition type, 19 velocity, 18 volume flow, 17 mass flow, 9
  environment pressure, 24 static, 25 total; SI). Faces:
  select them, then `ITopologyBasedFeature.UpdateReferenciesFromSelection(0)`
  (1, `nikFTR_face`, takes nothing).
- `SetValueToCalculate` on a volume or mass flow goal returns 4: they are
  totals with no average.
- `Solve2(True, True, True, False)` returns False at once when the
  template's computational domain does not fit the part: in the UI, Run asks
  to reset the domain and the mesh. `ModelDoc.Rebuild(True, True, False,
  True, False)` first resets both, and then it solves without a dialog.

## 85. Flow Simulation results anywhere: read the file in a child process

Measured on Flow Simulation 2025 (`spikes/simulation/probe_flow_results.py`):

- The project's result handler gives `GetParameterMinMax(marker)` and
  `GetLocationofParameterMaximum(marker)` (`(code, x, y, z)` in metres) but
  `CreateParametersEvaluatorAtPoint(...).Evaluate2(marker)` reads
  `(True, 0.0)` everywhere. A handler from
  `BaseApiObject.LoadFDAResultFile(path, True)` reads points correctly. The
  `...4` variants want the parameter UUID
  (`GetVisualizationParameters().GetParamByMarkerId(m).UUID`), not the
  marker. Points in a wall or outside the part raise on creating the
  evaluator.
- `FDAProject.EnumFDAResultFiles()` lists the files with their iterations:
  `r_000000.fld` (0, the start) and `1.fld` (the solve).
- **Listing result files (`FDAProject.EnumFDAResultFiles()`) or loading one
  starts the viewer's native logger, which writes to the process's standard
  output** ("initializing global objects" ... "releasing global objects",
  from a logging thread); redirecting file descriptor 1 does not catch it
  all. In an MCP server on stdio that corrupts the protocol, so the server
  does both in a child process. Loading the API, attaching, building a
  project, solving and reading goals print nothing.
- The fluid comes from the template: the global initial conditions have no
  fluid parameters, and a fluid subdomain lists only the project's fluids.

## 86. Flow Simulation heat transfer: material first, then conduction

Measured on Flow Simulation 2025 (`spikes/simulation/probe_flow_heat.py`):

- `FDAProject.EnableHeatTransferInSolids = True` alone makes the solve
  fail: "You have heat conduction in solid but no solid substances was
  defined". Set the default solid material first.
- `FDAProject.DefaultSolidMaterial` is **its own parameter list** (it has
  `EnumParameters()` but no `GetInterface`). Parameter 32 takes an
  engineering-database path with `SetStringValue`
  (`Pre-Defined\Metals\Aluminum`); an unknown path returns 2 and the old
  one stays. `GetStringValue()` returns `(0, path)`.
- An opening's fluid temperature is boundary parameter 10 (K).
- A surface heat source is feature 3: kind 42 (0 W in 21; 1 W/m^2 in 22).
- In one process, a Flow Simulation API object goes stale when another one
  is released: attach afresh for each operation (the tools do).

## 87. Flow Simulation external flow: a template, the ambient, force goals

Measured on Flow Simulation 2025
(`spikes/simulation/probe_flow_external_drag.py`):

- No documented call switches a project to external analysis, and
  `ExportParametersToFile` holds no analysis type. Make the project once in
  the wizard (External, the fluid), Project > Create Template, and create
  projects from that template.
- The free stream is the global initial conditions (`GetInterface(
  "IParametrizedFeature")`): 9 pressure, 10 temperature, 11-13 velocity.
- Force goals: `SetParameter(10/11/12)` for X/Y/Z, 37 total;
  `SetValueToCalculate` returns 4 on them (totals).
- `GlobalMeshSettings` parameter 7 is the global level (`SetLongValue`).
- A sphere at Re 99 read about 10 % less drag than Schiller-Naumann at
  levels 3 and 5 alike.

## 88. Flow Simulation lids, and what the API cannot do

Measured on SOLIDWORKS 2025 / Flow Simulation 2025
(`spikes/simulation/probe_flow_lids.py`, `probe_flow_rotating_wall.py`):

- A lid is a sketch on the face around the opening with the face's **outer**
  loop copied (`SketchUseEdge3`), extruded outward. Copying only the
  opening's loop makes a disc that touches the part along a line: a second
  body. Open the sketch with `ISketchManager.InsertSketch(True)`;
  `IModelDoc2.InsertSketch` takes other arguments.
- Rotating regions need a region body disabled in Component Control, and the
  documented API has no component control.
- A real wall (boundary type 12) accepts wall angular velocity (27) and
  translation (11-13) and reads them back, but the solve ignores them: the
  wall-motion switch is not exposed. Fans and porous media are not feature
  types at all.

## 89. Transient thermal studies: solution type 0 and an initial temperature

Measured on SOLIDWORKS 2025 (`spikes/simulation/probe_thermal_transient.py`):

- `ICWThermalStudyOptions.SolutionType` 0 is transient (1, the default, is
  steady state); `TotalTime` and `TimeIncrement` are seconds.
- The starting temperature is an `AddTemperature` on the solid bodies with
  `TemperatureType` 0 (`swsTemperatureTypeInital`, spelled so) set inside
  `TemperatureBeginEdit` / `TemperatureEndEdit`. Left at 1 (fixed), a
  temperature on the whole body makes `RunAnalysis` return 3.
- `GetMaximumAvailableSteps` is the step count; `GetMinMaxThermal` reads
  steps 1 to that (0 and beyond are error 2).
  `GetTimeOrFrequencyAtEachStep2` errors (4) on a thermal study: a step's
  time is the step times the increment.
- The solver is backward Euler: a lumped cool-down reads
  T_amb + dT0 / (1 + dt / tau)^n, not the exact exponential.
- The Simulation enums and members are not in the SOLIDWORKS type library:
  read `Simulation\cosworks.tlb` with `pythoncom.LoadTypeLib`.

## 90. Fatigue studies: events on a static study, library S-N curves only

Measured on SOLIDWORKS 2025 (`spikes/simulation/probe_fatigue.py`):

- `CreateNewStudy3(name, 7, 0, err)` is a constant-amplitude fatigue study.
  `FatigueStudyOptions.AddFatigueEventForConstantAmplitude(static, scale, 1,
  err)` ties an event to the static study's step 1; set `Cycles`,
  `LoadingType` (0 fully reversed, 1 zero based, 2 ratio with
  `LoadingRatio`) between `FatigueEventBeginEdit` / `FatigueEventEndEdit`.
- The fatigue study is not meshed: it uses the static study's mesh and
  results. Do not read its `StaticStudyOptions`.
- `RunAnalysis` 9 (NoSNCurve) when the material has no S-N curve. Only
  7075-T6 (SN), Ductile Iron (SN) and Gray Cast Iron (SN) have one in the
  library (`materialcurve type="19"` in the .sldmat). Giving a curve through
  the API is not possible: `ICWSolidBody.GetSolidBodyMaterial` throws
  RPC_E_SERVERFAULT.
- `GetMinMaxFatigue(component, err)`: 0 life, 1 damage in percent, 2 load
  factor. A life past the curve reads the curve's last cycles.
- `FatigueStrengthReductionFactor` works (Kf 0.8 reads the curve at
  S / 0.8). `MeanStressCorrectionOption` reads back but the solve ignores it.

## 91. Motion Analysis: study type 4, direction references, results by timeline

Measured on SOLIDWORKS 2025 (`spikes/simulation/probe_motion*.py`):

- `IModelDocExtension.GetMotionStudyManager()`; `IMotionStudy.StudyType`
  4 is Motion Analysis. It reads back 1 (Animation) without SOLIDWORKS
  Motion.
- `CreateDefinition(74)` is gravity (`Axis` 0/1/2, `ReverseDirection` True
  for the negative way; the default is -Z). `CreateDefinition(78)` is a
  rotary motor: set `Location` and `DirectionReference` to the same
  cylindrical face, or `CreateFeature` returns None.
  `ConstantSpeedMotor(speed)` takes rad/s. A motor on a fixed component
  makes `CreateFeature` return the gravity feature: check the feature count.
- No call to delete a motion feature has been found, so a reused study's
  gravity stays. `create_motion_study` looks for it first (`GetTypeName2`
  "AEMGravity", from the API help, not measured), keeps it when it is the one
  asked for and refuses otherwise, rather than add a second one.
- `GetResults(4)` is `ICosmosMotionStudyResults`; it and
  `IMotionStudyResults` live in `swmotionstudy.tlb`, outside the gen_py
  wrapper. Late binding gives "Unknown name", and the plot axis data take
  no settings (they read back 0). Read positions instead: `SetTime(t)`, then
  each component's `Transform2.ArrayData` (rotation 0-8, origin in metres
  9-11).
- Motion Analysis outputs 25 frames per second (`ceil(25 x duration)`
  frames). `SetTime` goes to the frame at or before `t`. Nudge `t` a little
  past the frame time.
- `SetTime` returns False when the timeline is already at that time (seen
  restoring the end time after a trace). Read `GetTime()` to decide.
- `CreateDefinition(79)` is a linear spring: `SetEndPoints(face_a,
  face_b)`, `SpringConstant` in N/m, `FreeLength` in m. The free length
  defaults to 0 through the API (the UI uses the current gap), so always
  set it.
- `CreateDefinition(75)` is a force: `ActionLocation` and `ActionDirection`
  the same flat face (along its outward normal; `ReverseDirection` flips
  it), `ActionType` 0, `ForceFunctionType` 0, `FunctionConstantValue` in N.
  `CreateDefinition(76)` is a torque (the same data, on a cylindrical face,
  N.m); `CreateDefinition(83)` a linear damper (`SetEndPoints`,
  `DampingConstant` in N.s/m).
- `CreateFeature` can return an older feature (the spring, when adding a
  damper): take a new feature's name from `GetMotionFeatures`, the name that
  was not there before.

## 92. Break views, crops and centerlines

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_break_crop.py`,
`probe_centerlines.py`, `probe_breaks_module.py`):

- `IView.InsertBreak3(orientation, pos1, pos2, style, intensity, False)`:
  orientation 2 is vertical lines, 1 horizontal; style 1-5 (0 returns
  None). The positions are sheet metres from the view's centre
  (`IView.Position`), not absolute sheet or model coordinates. Then select
  the view and call `IDrawingDoc.BreakView`; `IsBroken` reads True and the
  outline shrinks by the removed sheet length less a 10 mm gap.
- Crop: sketch a closed profile in the active view (the view's sketch
  coordinates and model lengths, #110, not sheet coordinates), select it,
  `IView.Crop2(False, False, 0)`; `IsCropped` reads True. The view's
  `GetOutline` does not change, so neither says where the crop landed.
- Centerlines: select the view, `IDrawingDoc.InsertCenterLine2`;
  `IView.GetCenterLineCount` counts them. `ICenterLine` has no coordinates.

## 93. Weld symbols, datum targets and layers

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_weld_datum_layers.py`):

- With an edge selected, `IModelDoc2.InsertWeldSymbol3()` returns an
  `IWeldSymbol`. `SetText(top, left, symbol, right, stagger, contour)`
  takes symbol codes from `gtol.sym` (`<AWLD-FILL>`); `GetText` 1-3 read the
  texts above the reference line (top True), 5-7 below.
- `SetFieldWeld` takes `swWeldSymbolField_e` (1 none, 2 flag up, 3 down),
  not a bool: True stores 1, so the flag silently goes missing.
- `InsertDatumTargetSymbol(...)` on a selected edge returns True and adds to
  `IView.GetDatumTargetSymCount`; the items of `GetDatumTargetSyms` do not
  read back late bound.
- `GetLayerManager().AddLayer(name, desc, colour, style, width)` returns 1
  even when the name exists: check `GetLayerList` first. Colours are
  COLORREF (r + 256 g + 65536 b).

## 94. More export formats: which ones SaveAs3 writes silently

Measured on SOLIDWORKS 2025 (`spikes/export/probe_more_formats.py`), a
part, `SaveAs3(path, 0, Silent)`:

- Written silently: `.sat` (ACIS text, version on line 2), `.amf` (XML mesh
  with its unit), `.ifc` (IFC2X3), `.vda` (VDA-FS 2.0).
- Not written: `.obj` and a part's `.dxf` (return 256, no file).
- Modal dialogs, even with the silent option: `.wrl` (VRML: which bodies
  to export) and `.eprt` (eDrawings: which configurations). They block
  SOLIDWORKS until someone clicks, so never call them through the API.

## 95. DXF/DWG import: sheet-keyed properties

Measured on SOLIDWORKS 2025 (`spikes/import/probe_dxf.py`):

- `GetImportFileData(path)` returns an `IImportDxfDwgData`. `ImportMethod`
  and `LengthUnit` (and `ImportDimensions`, `AddSketchConstraints`) take a
  sheet name: late-bound assignment fails ("can not be set") and reading
  gives a bound method. Put them with `Invoke(dispid, 0, PROPERTYPUT, 0,
  "", value)`: DISPID 1 `ImportMethod`, 2 `LengthUnit`. Defaults: 1 (into a
  drawing), -1.
- `ImportMethod` 2 (part sketch), `LengthUnit` 0 (mm), then `LoadFile4(path,
  "", data, err)`: a new part with a sketch "Model", no dialog.
- The new sketch is not selected: select it before `FeatureExtrusion`.

## 96. Scale, sheet order, general tables

Measured on SOLIDWORKS 2025 (`spikes/drawings/probe_table_sheets_scale.py`):

- `IFeatureManager.InsertScale(type, uniform, x, y, z)`: type 0 about the
  centroid, 1 the origin. The volume scales by x y z.
- `IDrawingDoc.Sheet(name).SetName(new)` renames.
  `IDrawingDoc.ReorderSheets(names)` returns False for a plain Python list:
  pass `VARIANT(VT_ARRAY | VT_BSTR, names)`.
- `IModelDocExtension.InsertGeneralTableAnnotation(True, x, y, 1, "", rows,
  cols)` makes the table (sheet metres, anchor top left, no template).
  `ITableAnnotation.Text(row, col)` takes arguments: put and read it with
  `Invoke(131108, ...)`.

## 97. Derived configurations, display states, auto-explode

Measured on SOLIDWORKS 2025
(`spikes/configurations/probe_derived_display_explode.py`):

- `IConfigurationManager.AddConfiguration2(name, comment, "", 0, parent,
  description, True)` with a parent name makes a derived configuration:
  `IsDerived()` True, `GetParent().Name` the parent, `Comment` the comment.
  It is activated like any new configuration.
- `IConfiguration.GetDisplayStates()` lists the active one first. A new
  configuration shows its parent's display state
  (`<Default>_Display State 1`). `CreateDisplayState(name)` adds one and
  makes it active; `RenameDisplayState(old, new)` and
  `ApplyDisplayState(name)` return True. `IModelView.GetDisplayState()`
  raised "Parameter not optional": read the active one from
  `GetDisplayStates` instead.
- `IAssemblyDoc.AutoExplode()` returned True and added one step "Chain1"
  whose `ExplodeDistance` and transform read zero, yet one of two boxes
  mated 30 mm apart moved 33.2 mm along z. Read the move from the
  components' `Transform2`, not the step.

## 98. Wrap needs marks 4 and 1; flex does nothing

Measured on SOLIDWORKS 2025 (`spikes/features/probe_wrap.py`,
`probe_flex.py`):

- `IFeatureManager.InsertWrapFeature2(type, thickness_m, reverse, 0, 10)`
  wants the sketch under mark 4 and the face under mark 1; marks 0/0 and
  1/2 return None. Type 0 embosses, 1 debosses, 2 scribes. A scribe sent a
  thickness of 0 is not built: send any positive value.
- Top Plane's sketch y is model -z: a square drawn at sketch y -35 to -25
  lands over z 25 to 35. A sketch that does not project onto the face
  either returns None or builds a wrap that changes nothing.
- `InsertFlexFeature(...)` (bending, twisting, tapering, stretching, with
  the body selected under mark 1) returned a Flex feature for most inputs,
  but the bar's volume and box never changed, and the API has no flex
  feature-data interface to inspect or edit it. Treat flex as having no
  API route.

## 99. Mass overrides: set through the options, clear the mass at 0

Measured on SOLIDWORKS 2025 (`spikes/mass/probe_mass_override.py`), a
40 x 30 x 20 mm block:

- `IMassProperty2.GetOverrideOptions()` gives an
  `IMassPropertyOverrideOptions`. Set `OverrideMass = True` and
  `SetOverrideMassValue(kg)`, `OverrideCenterOfMass = True` and
  `SetOverrideCenterOfMassValue(VT_ARRAY | VT_R8 metres, "")`, then
  `IMassProperty2.SetOverrideOptions(options, 1, None)` (1 = this
  configuration). Every later `CreateMassProperty2` reads the new mass and
  centre; the volume does not change.
- The centre as a plain Python list raises "Parameter not optional";
  `GetOverrideCenterOfMassValue()` raises the same under late binding, so
  read the centre from `CenterOfMass` instead.
- Clearing: `OverrideMass = False` on its own does not stick (the flag reads
  back True). Set the mass value to 0 first. The computed centre of mass
  only comes back after `ForceRebuild3`.
- `SetOverrideOptions(None, ...)` is a type mismatch, and
  `IModelDocExtension.CreateMassProperty` (the old interface) is "Member not
  found" under late binding when it is not flagged as a method.
  `get_mass_properties` flags it, and falls back to
  `IModelDoc2.GetMassProperties`, whose products of inertia come in the order
  XY, ZX, YZ.

## 100. Bounding box: a by-reference status, sizes in configuration properties

Measured on SOLIDWORKS 2025 (`spikes/references/probe_bounding_box.py`):

- `IFeatureManager.InsertGlobalBoundingBox(type, hidden, surfaces, status)`
  is a type mismatch with a plain `0` for `status`: pass a by-reference long
  (`io._byref_int()`).
- Type 1 is the best fit. Type 0 fits square to the plane selected first;
  with nothing selected it returns None with status 1 (type 2 the same).
- The feature ("Bounding Box", `BoundingBoxProfileFeat`) writes "Total
  Bounding Box Length", "Width", "Thickness" and "Volume" into the active
  configuration's custom properties (not the file's), linked to the
  feature; `Get6` gives nothing under late binding, `Get4` with
  by-reference strings gives the evaluated numbers. `IFeature.GetBox` is
  "Parameter not optional".
- A 40 x 10 x 5 mm bar turned 30 degrees on Front read 40 x 10 x 5 best fit
  and 39.64 x 28.66 x 5 square to Top Plane. A part holds one box: a second
  insert returns None with status 0.

## 101. Removing a material is setting an empty name

Measured on SOLIDWORKS 2025 (`spikes/materials/probe_remove_material.py`):
there is no `IPartDoc.DeleteMaterialProperty` in the type library, but
`IPartDoc.SetMaterialPropertyName2(config, "", "")` takes the material off
(for every configuration with `config` ""), with or without a library
name. A 187.2 g Plain Carbon Steel block then reads 24 g (1000 kg/m^3) and
`GetMaterialPropertyName2` returns "". An empty library with a real name
leaves the material on.

## 102. A 3D section view: read it back with an empty view name

Measured on SOLIDWORKS 2025 (`spikes/display/probe_section_view.py`):
`IModelViewManager.CreateSectionViewData()` gives an `ISectionViewData`; set
`FirstPlane` to a plane feature (`FeatureByName`), `FirstOffset` in metres
and `FirstReverseDirection`, then `CreateSectionView(data)` returns True and
cuts the view (pictures from `export_image` show it). `GetSectionViewData`
needs an argument: `""` reads the active section (plane, offset, direction),
a view name gives None, none at all is "Parameter not optional". After
`RemoveSectionView()` it gives None. The model is not changed.

## 103. Exploded views belong to a configuration; nothing reads the current one

Measured on SOLIDWORKS 2025 (`spikes/assembly/probe_explode_configurations.py`):

- `IAssemblyDoc.GetExplodedViewNames2(config)` lists one configuration's
  views (`None` when it has none; a new configuration starts with none), and
  `GetExplodedViewConfigurationName(view)` names a view's configuration.
- One configuration can hold several views. `CreateExplodedView()` adds
  "Exploded View<n>" (numbered across the assembly) to the active
  configuration, makes it current and gives it a "Chain1" step.
- `IConfiguration.GetNumberOfExplodeSteps` / `GetExplodeStep` /
  `AddExplodeStep2` work on the **current** view. `ShowExploded2(True,
  name)` switches it; with a view of **another** configuration it returns
  False and does nothing: `ShowConfiguration2` first.
  `ShowExploded2(False, name)` collapses only the current view.
- Exploded views are not features (`FeatureByName` gives None) and no call
  reads which view is current, so remember the one you made or showed.
- `IConfigurationManager.AddConfiguration2` works on an assembly as on a
  part.

## 104. The on-screen view: Orientation3, Scale2 and DisplayMode

Measured on SOLIDWORKS 2025 (`spikes/display/probe_view.py`):

- The zoom member is `ViewZoomtofit2` (lower-case "tofit"; see
  `export_image`).
- After `ShowNamedView2("", n)` (1 front … 9 trimetric),
  `IModelView.Orientation3.ArrayData[:9]` is a fixed rotation per view
  (front the identity); its third column (`[2]`, `[5]`, `[8]`) points
  toward the viewer: top (0, 1, 0), right (1, 0, 0).
- `IModelView.Scale2` resets to 1.0 on a named view; `ViewZoomtofit2`
  sets it (4.49 for a 40 x 30 x 20 mm block), and a second fit gives the
  same value. It can be written.
- `IModelView.DisplayMode` takes 1 wireframe, 2 hidden lines removed, 3
  hidden lines visible, 4 shaded, 5 shaded with edges; 6 and 7 are
  silently ignored, so read it back.

## 105. Custom materials: a library in a configured folder, read back

Measured on SOLIDWORKS 2025 (`spikes/materials/probe_custom_material.py`):

- No API creates a material. Write a `<material>` element (SI values:
  `DENS` kg/m^3, `EX`/`GXY`/`SIGYLD`/`SIGXT` Pa, `KX` W/(m K), `C`
  J/(kg K), `ALPX` 1/K) into a `.sldmat` library (UTF-16 XML).
- `SetMaterialPropertyName2(config, database, name)` resolves `database`
  by file name among the libraries in `swFileLocationsMaterialDatabases`
  folders. A full path is cut to its file name, so a library elsewhere is
  silently ignored: write into a configured custom folder.
- A new library there is found at once, and the file is re-read on each
  assignment: rewritten from 2000 to 4000 kg/m^3, a 24 cm^3 block went from
  48 g to 96 g with no restart.
- On a long-running session the call raised "The server threw an exception"
  every time, including when the material applied (or was removed). Ignore
  the exception and decide from `GetMaterialPropertyName2`.
- Never write the user's own `Custom Materials.sldmat` or the built-in
  libraries: `create_material` writes only files carrying its marker
  comment.

## 106. Ray intersections: flat VARIANT arrays, nine numbers per hit

Measured on SOLIDWORKS 2025 (`spikes/geometry/probe_rays.py`):

- `IModelDocExtension.RayIntersections(bodies, points, vectors, options,
  hit_radius, offset, high_precision)` needs the bodies as
  `VT_ARRAY | VT_DISPATCH` and the origins and directions as flat
  `VT_ARRAY | VT_R8` (metres, three per ray). It returns only the hit count;
  read the hits from `IModelDoc2.GetRayIntersectionsPoints()` and the hit
  faces from `GetRayIntersectionsTopology()`.
- Each hit is `[body, ray, type, x, y, z]`, plus `nx, ny, nz` (the face's
  outward normal) with option 1; option 2 fills the topology (else it is a
  list of `None`); option 4 adds 16 (entering material) or 32 (leaving) to
  `type`, whose low bits are 1 face, 2 edge, 4 vertex.
- Every hit along the ray comes back, not just the first; a ray starting
  inside the body gets a leaving hit first. Hit radius, offset and high
  precision changed nothing on a block.

## 107. Library appearances: render materials, byref ids, one target per delete

Measured on SOLIDWORKS 2025 (`spikes/appearance/probe_render_material.py`):

- `IModelDocExtension.CreateRenderMaterial(p2m)` returns an
  `IRenderMaterial` even for a file that does not exist: check the file
  first.
- `AddEntity` takes the model (the whole part), a body or a face; then
  `AddDisplayStateSpecificRenderMaterial(material, 1, None, id1, id2)` with
  the ids as byref `VT_I4` variants applies it to this display state.
- `GetRenderMaterials2(1, None)` reads them back (`FileName`,
  `GetEntities`). The same file applied to two targets is one render
  material with two entities.
- `DeleteDisplayStateSpecificRenderMaterial` needs `VT_ARRAY | VT_I4` ids;
  with the ids from `GetMaterialIds` it removes one target per call, so
  delete and read back until the appearance is gone.

## 108. Face normals for draft: GetTessNorms, and a chord is not the face

Measured on SOLIDWORKS 2025 (`spikes/geometry/probe_draft.py`):

- `IFace2.GetTessNorms()` gives three numbers per tessellation vertex, in
  the order `GetTessTriangles(True)` gives the vertices, and they point out
  of the body (they match `IFace2.Normal` on planes, and reverse with
  `FaceInSurfaceSense`). A planar face yields one distinct normal; a
  5 degree drafted cone 49, all 5 degrees off the pull.
- The surface normal from `ISurface.EvaluateAtPoint` is the surface's own
  direction; flipping it by `FaceInSurfaceSense` the obvious way gave the
  inward normal on every face of the probe block. Prefer the tessellation
  normals.
- `create_extrusion`'s `draft_angle` did not draft the probe extrusion: the call
  passed the angle (`Dang1`) but left the draft switch before it (`Dchk1`) False,
  and SolidWorks ignores the angle then. The switch is now set, for extrusions
  and cuts, and the draft is read back from the feature
  (`IExtrudeFeatureData2.GetDraftWhileExtruding`): a feature built without it is
  removed and is an error. The API help contradicts itself on which way
  `Ddir1` False leans the walls, so the reply's `draft_outward` gives what
  `GetDraftOutward` reads. Measured on 2025 SP5: False leans them inward, for
  a boss and for a cut (a 20 mm square, 20 mm deep, at 5 degrees is 6681.8 mm3
  instead of 8000). A thin wall leans on both faces and stops where they meet.
  `add_draft` lets you choose the way.
- A tessellation triangle's centroid lies on a chord: on a hole it sits in
  the void, so a ray cast from it "inside the material" starts in the hole
  and its first hit enters the far wall. Move the point onto the face with
  `IFace2.GetClosestPointOn` first.

## Adapter wiring traps — not COM, same silent-failure shape

These are not SolidWorks issues, but they fail the same way: the code imports, the tests
pass, and the thing you wrote never runs.

### A method written at module scope in a mixin file is unreachable

`adapters/solidworks/io.py` defines `SolidWorksIOMixin`. A method accidentally left at
module scope — one indentation level out — still imports cleanly, still passes every
mock-adapter test, and still satisfies "does this capability exist on every layer" checks.
But `PyWin32Adapter` then resolves the name to `SolidWorksAdapter`'s "not implemented"
default, so every call returns that error and the COM implementation never executes.

Nothing in a normal test run catches this. Assert the owning class directly:

```python
owner = next(
    (klass.__name__ for klass in PyWin32Adapter.__mro__ if name in vars(klass)),
    None,
)
assert owner == "SolidWorksIOMixin"
```

### `_attempt(..., default=X)` hides the difference between "returned nothing" and "raised"

The adapter's `_attempt` helper swallows the exception and hands back the default, so a
`None` result has two very different meanings. When diagnosing a COM call that "returns
`None`", call it raw and catch explicitly before drawing any conclusion:

```python
try:
    raw = drawing.InsertModelAnnotations3(0, 8, True, True, False, False)
    print("returned", type(raw).__name__, raw)
except Exception as exc:
    print("raised", type(exc).__name__, exc)
```

Both investigations behind #13 and #18 came close to the wrong conclusion because a
swallowed `TypeError` was indistinguishable from a genuine empty result.

---

## 109. Deleting a BOM table and turning a mate over

Measured on SOLIDWORKS 2025:

- **A BOM table will not select through its annotation:**
  `IAnnotation.Select3(False, <null dispatch>)` returns False. Select its
  feature instead, `IBomTableAnnotation.BomFeature` (flag it
  `IBomFeature`) `.GetFeature().Select2(False, 0)`, then
  `IModelDocExtension.DeleteSelection2(0)`.
- **`IFeature.ModifyDefinition(data, model, component)`** for a mate: the
  component is an `IComponent2`, so `None` fails (pitfall #11); pass
  `VARIANT(VT_DISPATCH, None)`. With that, setting `MateAlignment` on a
  coincident mate's definition turns the free component over, and setting it
  back puts it exactly where it was.

## 110. A drawing view's sketch: origin at the view's Position, at its scale

Measured on SOLIDWORKS 2025 (a plate drawn at 1:1, 1:2 and 2:3):

- With a view active (`ActivateView`), `SketchManager.CreateLine` and
  `CreateCircleByRadius` take the view's sketch coordinates: a point `p`
  shows on the sheet at `IView.Position + scale * p`. Convert a sheet point
  with `(sheet - Position) / scale`; a length is a model length (a detail
  circle of radius `r` mm is sketched with `r`, not `r * scale`).
- A section line that misses the part still makes a section view, showing
  the part's side, so a section's size proves nothing about where it cut.
  Count its edges instead: `IView.GetVisibleEntityCount2(<null dispatch>, 1)`
  (a `None` component is a type mismatch).

## 111. A study object goes stale when another study is fetched

Measured on SOLIDWORKS 2025 (a saved bar with studies A and B):

- Fetch A with `ICWStudyManager.GetStudy(0)`, then fetch B with
  `GetStudy(1)`: the A object you hold is now stale. Meshing through it
  left A unmeshed and `RunAnalysis` returned 23, `MeshNotFound`; after a
  solve, `A.Results.GetMinMaxDisplacement` gave `None` with error 1,
  `swsResultsErrorDatabaseNotAvailable`. Fetching A again just before use
  works, and the active study does not matter.
- So a lookup that walks every study to match a name must fetch the match
  again before returning it (`SimulationSession.study` does).
- `ICWStudyManager.ActiveStudy` can be set, but it does not fix a stale
  object and leaves the window's study tab out of step. Switching the tab
  (`IMotionStudy.Activate` on the study's tab) can make SOLIDWORKS draw
  its default plots during the solve; one such run stopped on a modal
  "Unable to create the plot" box.
- Solving two studies of an **unsaved** part, one after the other, stopped
  on a modal "A sharing violation occurred while accessing an unnamed file"
  box (and SOLIDWORKS closed when the hung client was killed). Save the
  part before solving more than one study.

## 112. Rebuild state is `Extension.NeedsRebuild2`, not `GetRebuildStatus`

IModelDoc2 has no `GetRebuildStatus`; calling it raises `AttributeError`,
and a caller that swallows the error reports the rebuild state as unknown.
Read the `IModelDocExtension.NeedsRebuild2` **property** (no parentheses):
`swModelRebuildStatus_e` 0 = fully rebuilt, 1 = a feature needs a rebuild,
2 = a frozen feature does. Measured on a block: 0 after the extrude; 1
after the depth's `SystemValue` was changed with no rebuild; 0 again after
`EditRebuild3`.

## 113. What makes reads slow: reactions, whole-body arrays, up-front flags

Measured on a 10 x 10 x 100 mm bar at 1 mm (131 863 nodes) and a 309 275-node
part, SOLIDWORKS 2025:

- **`ICWResults.GetReactionForcesAndMoments(0, null, 0, err)`** took 20.5 s
  on the bar: nine values for every node (1 186 767). The time is spent in
  SOLIDWORKS: `GetReactionForcesAndMomentsWithSelections` with only the
  fixture's face took the same 20.4 s and still returned every node, and a
  second call is not cached. Every other read in `get_study_results` was
  under 0.4 s (`GetMinMaxFactorOfSafety` 0.29 s whatever the criterion).
- **Whole-body arrays:** `GetNodeDataFromEntity`, `GetDisplacementForEntities`
  and `GetStressForEntities2` on a body cost about 1.3 s each per 130 000
  nodes. The same calls accept a face (`IFace2`): 4 973 nodes, 0.3 s, with the
  same node and values. `IFace2.GetClosestPointOn(x, y, z)` (metres) finds
  the face nearest a point.
- **`_FlagAsMethod` is a round trip per name** (`GetIDsOfNames`, ~2 ms), and
  SOLIDWORKS objects give pywin32 no type info (`GetTypeInfo` fails with
  "Element not found", so `_olerepr_` has no `clsid`): DISPIDs cannot be
  shared between objects of one interface. Flagging all ~100 `IFeature`
  methods per feature spent 4.9 of 5.3 s listing a part's dimensions.
- **A notice can stall a results read:** opening a study's results saved by
  an earlier version once raised a modal "This part was analysed in an
  earlier version. All results and plots are available." box, and
  `ICWStudy.Results` waited for it (25 min, until the test timed out).

## 114. New-document titles, DXF imports, extruding a named sketch, broken equations

SOLIDWORKS 2025, checked live:

- **`IModelDoc2.SetTitle2(name)`** renames a new, never-saved document
  (`GetTitle` then reads it, and it is the file name offered on the first
  save). `create_part` / `create_assembly` used to drop `name`.
- **DXF/DWG import always opens a new document.** `ISldWorks.LoadFile4`
  does, and so does `IFeatureManager.InsertDwgOrDxfFile2(path, data)`: with
  Front Plane selected and every `ImportMethod` (0-3) it returned nothing and
  opened `PartN` or `DrawN - Model` instead of adding a sketch to the active
  part. `import_dxf` therefore closes the empty part `create_part` just made
  and gives the import its title.
- **Extruding a sketch other than the last one:** select it first
  (`SelectByID2(name, "SKETCH", ...)`), then `FeatureExtrusion3`; a sketch
  another feature already uses extrudes again (a shared sketch).
- **A deleted feature breaks the equation that drove it:** the rebuild
  reports only the Equations folder (`EqnFolder`, `swFeatureErrorUnknown`),
  and `IEquationMgr.Value(i)` keeps the old value. `IEquationMgr.Status` and
  `EvaluateAll` give -1 with no row. `IModelDoc2.Parameter(name)` returns
  None for a dimension that no longer exists (and an object, case ignored,
  for one that does), which names the row.

## 115. A dialog SolidWorks opens inside a call blocks only that call

SOLIDWORKS 2025, checked live with `ISldWorks.SendMsgToUser2`:

- **The call that raised a modal dialog does not return until it is
  answered.** The MCP server makes every COM call on one thread, so one such
  call froze every later tool call (a DXF import hung 13 minutes).
- **Other COM clients are still served** while the dialog is up (a second
  process read `GetDocumentCount` at once), so only that call is stuck.
- **A modal dialog is a visible top-level `#32770` window of `SLDWORKS.exe`
  whose owner (the main frame) is disabled.** Its title is usually just
  `SOLIDWORKS`; a task dialog (`DirectUIHWND`) has no readable text, only
  its `Button` captions.
- **One dialog leaves its owner enabled:** "WARNING! Your system is running
  critically low on memory. ... Do you want to continue?" (Yes, No). The
  watch did not see it and the call waited for a person. So a task dialog with
  an OK, or a Yes and a No button counts as a dialog whatever its owner says.
- **`WM_CLOSE` posted to the dialog answers it** (a Yes/No box returns
  `swMbHitNo`, 7). Window calls are not COM, so a helper thread can do this
  without breaking the one-apartment rule.
- The adapter's `DialogWatch` (`adapters/solidworks/dialog_watch.py`) does
  this only for messages it knows that have just an OK button (`NOTICES`,
  `FAILED_SOLVE`; #150). Any other dialog waits for a person, and the call and
  the server with it. The log names it after
  `SOLIDWORKS_MCP_DIALOG_TIMEOUT_SECONDS` (default 15; 0 turns the watch off),
  the result afterwards (`error_type: dialog_waited` when the call fails).

## 116. Component placement: AddComponent places the box centre; Transform2 is row-vector

SOLIDWORKS 2025, checked live:

- **`IAssemblyDoc.AddComponent4/5(path, ..., x, y, z)` places the centre of
  the part's bounding box at (x, y, z), not its origin.** A 40 x 30 x 20 mm
  block drawn from its origin, inserted at (100, 0, 0) mm, had its origin at
  (80, -15, -10).
- **`IComponent2.Transform2.ArrayData`** is 16 doubles: a 3x3 rotation row
  by row, the translation in metres, the scale, three unused. SOLIDWORKS
  transforms row vectors (`p' = p R + t`), so the rows are where the part's
  X, Y and Z axes point: the usual column-vector matrix, transposed. A +90
  degree turn about Z reads `[0, 1, 0, -1, 0, 0, 0, 0, 1, ...]`.
- **Setting `Transform2`** to `IMathUtility.CreateTransform(VT_ARRAY|VT_R8
  of 16)` moves the component, and moves the fixed first component too
  (`SetTransformAndSolve2` does the same). After a rebuild, mates win: a
  block coincident on Front Plane kept its z when asked to move off it.
- Checked by mass: the turned block's centre of mass read (85, 20, 10) mm,
  as the transform predicted. `set_component_transform` /
  `get_component_transform` and `insert_component`'s `rotation`/`anchor`
  use this.

## 117. Limit and lock mates: AddMate5's bounds and IComponent2.Select4

SOLIDWORKS 2025, checked live:

- **A limit mate is `AddMate5` with distinct bounds.** Type 5 (distance) or
  6 (angle), the value in `Distance`/`Angle`, the maximum in
  `DistanceAbsUpperLimit`/`AngleAbsUpperLimit` and the minimum in the lower
  limit (metres, radians). SOLIDWORKS names the feature `LimitDistanceN`
  (`MateLimitDistanceDim`) or `LimitAngleN` (`MateLimitPlanarAngleDim`);
  `IMate2.Type` stays 5 or 6. Bounds equal to the value give a plain mate.
- **`IMate2.MinimumVariation` / `MaximumVariation` are offsets from the
  value**, not the bounds: 30 mm between 10 and 50 reads -0.02 and +0.02.
- **A lock mate is type 16 on the two components themselves**: select each
  with `IComponent2.Select4(append, null dispatch, False)` (pitfall #11: a
  Python `None` for `SelectData` is a type mismatch), then `AddMate5(16,
  ...)`. Moving a locked component with `Transform2` is undone at the
  rebuild.

## 118. Motor motions and the SOLIDWORKS Motion add-in

SOLIDWORKS 2025, checked live:

- **`CreateDefinition(77)` is a linear motor, 78 rotary.** Both are
  `ISimulationMotorFeatureData`; `MotorType` reads 0 (linear) or 1. A linear
  motor on a flat face (`Location` and `DirectionReference` the face) moves
  the part along the face's outward normal.
- **`DistanceMotor(distance, start, duration)`** (radians or metres, seconds)
  sets `MotionType` 1 and `Velocity` 0. The part follows
  `d (3x^2 - 2x^3)`, `x = (t - start) / duration`, then is held: 90 degrees
  from 0.2 s over 0.5 s read 21.750 at 0.36 s and 90 from 0.7 s on.
- **`OscillatingMotor(amplitude, frequency)`** (radians or metres, Hz) sets
  `MotionType` 2. The part swings between its start and the amplitude,
  `amplitude (1 - cos 2 pi f t) / 2`, not plus and minus the amplitude.
- **`RelativeComponent`** takes an `IComponent2`: 60 rpm relative to a disc
  turning at 60 rpm turned 720 degrees in 1 s.
- **Motion Analysis needs the add-in loaded.** Without it `StudyType = 4`
  silently stays 1. `ISldWorks.LoadAddIn(<install folder>\cmotionsw.dll)`
  returns 0 and the study then takes 4. `GetExecutablePath` gives the
  folder, and `GetAddInObject` with the add-in's CLSID still returns None.

## 119. Editing drawing annotations and exploding a drawing view

SOLIDWORKS 2025, checked live:

- **Names come from the views.** `IView.GetFirstAnnotation3` /
  `IAnnotation.GetNext3` walk each view. A note placed on the sheet is in
  the sheet's own view ("Sheet1"); `IAnnotation.GetName` gives
  "DetailItem2", "RD1" and so on. Leave out `OwnerType` 2 (the sheet
  format's items).
- **`INote.SetText(text)`** returns True; `GetText` reads it back.
- **`IAnnotation.SetPosition2(x, y, 0)`** moves a note or a dimension to a
  sheet point in metres; `GetPosition` reads it.
- **`IDisplayDimension.SetText(which, text)`**: 2 prefix, 3 suffix, 4
  callout above, 5 callout below (1, all, reads ''). A dimension added on
  the drawing, and the model dimensions `insert_model_dimensions` brings
  in, are reference dimensions (`DrivenState` 1): change the value in the
  model.
- **Delete:** `IAnnotation.Select2(False, 0)` then
  `IModelDocExtension.DeleteSelection2(0)`.
- **`IView.ShowExploded(True)`** shows an assembly view exploded and
  `IView.IsExploded` reads it. A 100 mm explode step widened a 2:1 view's
  outline by 200 mm; `ShowExploded(False)` brought it back.

## 120. A component's configuration: unknown names are not errors

SOLIDWORKS 2025, checked live:

- `IAssemblyDoc.AddComponent4(path, configName, x, y, z)` inserts the named
  configuration; `IComponent2.ReferencedConfiguration` reads it.
- Writing `ReferencedConfiguration` switches an inserted component after an
  `EditRebuild3` (a block went from 48 000 mm³ in `Long` to 24 000 mm³ in
  `Default`).
- An unknown name is no error either way: the insert goes ahead and the
  switch is ignored, each showing some other configuration. Check the name
  against the file's `GetConfigurationNames` (`IComponent2.GetModelDoc2`
  once inserted) and read the result back.

## 121. Poses per configuration: set the value in one configuration

SOLIDWORKS 2025, checked live (save, close, reopen):

- An assembly configuration keeps its own component placements. A mate
  value set with `IDimension.SetSystemValue3(value, 1, None)` (this
  configuration) or `(value, 3, names)` stays in those configurations, and a
  free component moved with `Transform2` while a configuration is active
  moves in that one only; both came back after reopening.
- `SetSystemValue3(value, 2, None)` (every configuration) gives every
  configuration the same pose. A robot-arm run reported three named poses
  that all reopened in one position; its exact calls were not recorded, and
  setting a value in every configuration has that effect.
- A pose that reads right before saving is no proof: reopen the file and
  read each configuration's `Transform2` again (`verify_configuration_poses`).

## 122. An external equation file: link, then update the values

SOLIDWORKS 2025, checked live on `IEquationMgr`:

- `FilePath = path` then `LinkToFile = True` brings in the file's equations
  the part does not have, but an equation it already has keeps its old
  value. `UpdateValuesFromExternalEquationFile()` (flag it as a method) then
  takes the file's text and values; `EditRebuild3` moves the dimensions.
- A line naming a dimension the part does not have is skipped without an
  error: compare the names in the file with the equations read back.
- A linked part reads the file again when it opens, but its dimensions keep
  their old values until a rebuild.
- An equation added with `Add2` while linked is not written to the file.

## 123. A reference axis off the origin: one 3D-sketch line

SOLIDWORKS 2025: `IModelDoc2.InsertAxis2(True)` with a single sketch line
selected (`SelectByID2("Line1@3DSketch1", "EXTSKETCHSEGMENT", ...)`) makes
an axis along that line, anywhere in space. `IRefAxis.GetRefAxisParams`
(from `Feature.GetSpecificFeature2`) gives its two end points in metres,
the line's own ends. Hide the sketch afterwards (`Select2` the sketch
feature, `BlankSketch`); the axis keeps its place and a rebuild does not
move it.

## 124. Pack and Go through the API lists only the top assembly

SOLIDWORKS 2025: `IModelDocExtension.GetPackAndGo()` (through a comtypes
vtable bridge, and through IDispatch) gave `GetDocumentNamesCount() == 1`
for a saved assembly of one part, even after resolving lightweight
components and reopening; `SavePackAndGo` then copied the assembly alone,
still pointing at the original part. `GetDocumentDependencies2` listed the
part correctly. Build the copy instead: walk `GetDocumentDependencies2`
level by level, copy the files, and `ReplaceReferencedDocument(copy, old,
new)` on each closed copy.

Reading the copy back: while an original with the same file name is open,
`GetDocumentDependencies2` on the copy reports the open original's path,
although the copy holds the new one. Close the originals and it reads the
new path; opening the copy loads the part from the new folder.

## 125. Telling interferences apart: `GetInterferenceBody`

SOLIDWORKS 2025: `IInterference.Components` gives only the component pair,
so many overlaps between the same two components (or inside one multibody
part, where the same component is listed twice) look identical.
`IInterference.GetInterferenceBody()` returns the overlap as a temporary
body in assembly space; `GetBodyBox()` on it (metres) says where each one
is. `IsFastener` and `Volume` are properties. `GetInterferenceCount` once
raised "Internal application error" on a large assembly and worked on the
next call, so the adapter retries it once.

## 126. Restarting SolidWorks: one copy, a stuck exit, and other clients

Measured on SOLIDWORKS 2025 while building `restart_solidworks`:

- `ISldWorks.GetExecutablePath` returns the install folder; the program is
  `SLDWORKS.exe` in it. `GetProcessID` gives the process to wait on.
- A second, hidden `SLDWORKS.exe` can run unseen: a client that calls
  `Dispatch("SldWorks.Application")` while SolidWorks is still loading (and
  not yet in the Running Object Table) starts another copy. When the
  connected copy closed, the other one took the registration, so the new
  SolidWorks could never be reached. `connect()` no longer calls `Dispatch`
  while any `SLDWORKS.exe` runs, and a restart is refused while another
  copy runs.
- `ExitApp` on a copy that had run for two days closed its windows and then
  spun one core for over five minutes without exiting. With nothing unsaved,
  ending the process after 60 s loses nothing.
- Another automation client (an older MCP server process) started a hidden
  SolidWorks within a second of the old one ending. The restart waits two
  seconds, uses such a copy if one appeared (and makes it visible), and only
  otherwise starts the program itself.
- A restart takes about 45 s; `StartupProcessCompleted` turns true when the
  start-up work is done. Window titles drop `.SLDPRT` when Windows hides
  known extensions.

## Operational: heavy documents can crash SolidWorks — throttle the loop

Not a COM API pitfall, but it kills a batch run the same way: silently, mid-loop.

**Symptom:** a batch that opens/exports/closes many parts runs fine for the small ones,
then on a large part (observed ~1.5–1.7 MB `.SLDPRT`, 70+ features) the export fails —

```text
Failed to export STL: ... STL export failed for <path>: SolidWorks wrote nothing ...
```

— and `SLDWORKS.exe` itself dies. Every call after that returns
`(-2147023174, 'The RPC server is unavailable.')` and `get_model_info` comes back
all-`null` / `type: "Unknown"`. Reopening SolidWorks does **not** fix it — the adapter
still holds the dead COM pointer (see runbook item #3); the MCP server has to be
restarted to reconnect.

**Why:** back-to-back open → tessellate/export → close with no pause gives SolidWorks no
time to release memory and finish background work between documents. Heavy parts
(multibody, large feature trees, imported geometry) push it over.

**What to do in a batch loop:**

- **Throttle.** Put a real pause (~10 s worked here) between parts — after `close_model`,
  before the next `load_part`. Small parts don't need it; you won't know which are heavy
  up front, so pace the whole loop.
- **Do the heavy files last** and don't retry-storm — if a big part fails its export,
  record it and move on rather than reopening it immediately.
- **Check the file size first.** A `.SLDPRT` over ~1 MB, or a component list with
  imported/multibody parts, is the risk set — widen the pause or skip in an unattended run.
- **Detect the crash and stop.** After a failed export, one `get_model_info` returning
  `type: "Unknown"` with `null` path means the COM handle is gone. Abort the loop and
  surface it — every remaining iteration will just fail. Do not report the run as
  complete.

Found 2026-09-05 doing per-part STL export from an assembly (issue #91 follow-up).

---

## `RunMacro2` — module name must match, and the `.swp` must be binary

`ISldWorks::RunMacro2(FilePathName, ModuleName, ProcedureName, Options, Error)`:

- **`Error` (5th arg) is `VT_BYREF | VT_I4` out**, not a plain int. Under pywin32 late
  binding a bare `0` raises `DISP_E_TYPEMISMATCH` ('Type mismatch.', arg index 5) before
  SolidWorks ever sees the file. Pass a `VARIANT(VT_BYREF|VT_I4, 0)` and read the code
  back from `.value` (`_byref_long` in `pywin32_adapter.py`).
- **The code it writes back is `swRunMacroError_e`** (not in the type library;
  `_SW_RUN_MACRO_ERROR` maps it). `0` = `NoError`. **`22` = `Invalidindex`** — `RunMacro2`
  could not resolve `ModuleName`/`ProcedureName` in the project.
- **SolidWorks names the module `<stem>1`.** `Tools -> Macro -> New` on `sample_macro.swp`
  creates module **`sample_macro1`**. SW's own doc example does the same
  (`RunMacroSub.swp` -> module `RunMacroSub1`). Passing the file stem as `ModuleName`
  gets you error 22. The real name is in the `.swp`'s plaintext `PROJECT` stream as
  `Module=<name>` — `_parse_vb_module_name` reads it from the raw bytes when the file
  starts with the OLE2 magic `D0 CF 11 E0`.
- **A `.swp` `RunMacro2` can run must be a binary OLE compound file.** A hand-written
  text file (even with the right `Attribute VB_Name` line, even renamed `.swp`) is
  rejected with a modal **`Cannot open <path>`** dialog — which *blocks the COM STA
  thread with no timeout* (a 2+ minute hang was observed). To get a runnable `.swp` you
  currently have to author it inside SolidWorks (`Tools -> Macro -> New`, or Edit + Save
  in the VBA IDE). A text macro does run when it is saved as **`.swb`** (legacy
  SolidWorks Basic: `Sub main()` with `Application.SldWorks`, no `Attribute`
  lines), passing `""` as `ModuleName` (2026-11-23, SW 2025).
  `spikes/surfacing/benchmark/read_swp.py` prints the VBA source of a recorded `.swp`.

Found 2026-09-05 wiring `execute_macro` end-to-end against live SW 2026 (issue #91).

---

## Reference: Where to look things up

| Question | Where to look |
|---|---|
| Which class owns a method? | `gen_py/3.13/83A33D31-*x0x34x0.py` — search `def MethodName` and note the class above it |
| Is a name a method or property? | In gen_py class: `def Name(...)` = method; `"Name": (...)` in `_prop_map_get_` = property |
| What DISPID does a method have? | `InvokeTypes(DISPID, ...)` line in the gen_py method body |
| Does a method return IFeature? | Check return type: `(9, 0)` = VT_DISPATCH (object); `(24, 0)` = VT_I4 (integer) |
| Full COM threading rules | See "COM threading architecture" in [CLAUDE.md](https://github.com/Anoymoboy/SolidworksMCP-python/blob/main/CLAUDE.md) |
| Runbook for live debugging | See "Troubleshooting Runbook" section in [CLAUDE.md](https://github.com/Anoymoboy/SolidworksMCP-python/blob/main/CLAUDE.md) |

## 127. Load SOLIDWORKS Routing at startup

On SolidWorks 2025, `LoadAddIn` during a session can leave Routing partly
loaded. If `GetRouteManager()` returns None, tick SOLIDWORKS Routing and
Start Up in Tools > Add-Ins and restart SolidWorks.

## 128. Bind the Routing interfaces early

Late binding can miscall Routing methods. Load `SWRoutingLib.tlb` beside
SLDWORKS.exe with `LoadTypeLib` and cache `EnsureModule`. Query each
Routing interface by CLSID with IID_IDispatch. Keep the application and
document objects late-bound.

## 129. StartRoute opens two PropertyManagers

After `StartRoute`, call `RunCommand(-2, "")` to accept Route Properties.
Wait a second, repeat for Auto Route and wait again before reading the sketch.

## 130. Start each route line at the previous endpoint

The first `CreateRouteLine` must start at the connector stub endpoint
farther from the origin. Use metres and reuse the previous endpoint
exactly for each following leg. Detached lines do not join the route.

## 131. Routing counts behave like write-only properties

`GetAllRouteSegmentCount`, `GetWiresCount` and `GetCablesCount` raise
"Unable to read write-only property". Enumerate `GetAllRouteSegmentIDs`
and `GetWires` instead. Either can return None. Sum sketch segment
`GetLength()` values because `GetFixedLength` raises "member not found".

## 132. A study's mesh can read "current" after the part changed

After a dimension is changed through the API, `ICWMesh.MeshState` can still
be 1 (exists and current) and `RunAnalysis` then solves the old shape: a
plate thinned from 5 mm to 3 mm came back with the 5 mm stress. Before a
solve, call `ForceRebuild3(False)`, compare the geometry with that noted when
the mesh was made, and call `CreateMesh` again if it differs. Volume, body
count and bounding box are not enough: a hole that only moved keeps all three.
Compare each body's full `GetMassProperties(1.0)` (centre of mass, area and
inertia too), and on an assembly each component's transform. `run_study` does
this. A change that keeps those as well (a bolt circle turned on a round
flange) still needs `mesh_study`.

## 133. Simulation's "Mesh information is not current" box

Each rebuild of a part whose study has an older mesh opens an OK-only box
with that text. It asks nothing, so the dialog watch acknowledges it after
a second (`NOTICES` in `dialog_watch.py`).

## 134. `SaveAs3` to STEP on a drawing returns True and writes nothing

With a drawing active, `SaveAs3("part.step", 0, 2)` reports success and no
file appears. Check `GetType()` first and refuse a drawing for 3D formats.

## 135. `CloseDoc(file name)` can close the unsaved document being saved

`create_part` titles a new document `Bracket`. `CloseDoc("Bracket.SLDPRT")`
before saving to that path matches it and closes it. Use
`GetOpenDocumentByName(full path)` and close only a different document
whose path is that file.

## 136. A mesh made again must be given its settings again

`CreateMesh` takes the element size and tolerance as arguments, and
`ICWMesh.Quality` and `MesherType` are set before it. Meshing a study again
for a changed part with the default size silently replaces a coarse or
draft mesh the caller asked for (a 2 mm draft mesh of 4,692 nodes came back
as a default high-quality one of 14,482). Keep the settings of the last
`mesh_study` and pass them again. `run_study` does this.
`GetDefaultElementSizeAndTolerance` does not follow that size either: check a
mesh control or a probe distance against the kept size, not the default.

## 137. The `a3 - iso` format's DATE column is 10 mm wide

The DRAWN date (`$PRP:"DrawnDate"`) is centred in a column from x = 274.5 mm
to 284.7 mm at 1.5 mm text. `16 Dec 2026` is 11.6 mm wide there and crosses
both rules. An ISO date fits once shrunk a little: fit the note between the
column's rules as the DWG NO. and TITLE are fitted to their boxes.

## 138. `RunAnalysis` can stop on a "sharing violation" box, then crash

Seen now and then on SOLIDWORKS 2025 SP5 (four times in about the first
hundred solves, six more on 2026-12-26): `RunAnalysis` opens a modal "A sharing violation occurred while accessing an unnamed
file" box (see also #111). When the box is closed SOLIDWORKS ends with a
heap corruption (0xc0000374 in ntdll). It happened on a first solve and on
a sixth, with the part saved and unsaved, and twice in three runs while a
screen recorder was writing frames to disk, against once in the rest.

The fault is inside SOLIDWORKS. With the box up, Windows' Restart Manager
named SOLIDWORKS itself as the only program holding the study's files, the
solver had not started yet, and `PerformanceLog.txt` in the results folder was
empty (about 50 bytes after a good solve). Reopening 4,496 newly written files
found none locked by another program, so a virus scanner is unlikely. Nothing
tried prevents it: a saved assembly failed like an unsaved one, and a pause of
1.5 s between meshing and solving did not help (a solver froze, #144, on the
13th solve with the pause; the box came on the 14th without).

While the box is up SOLIDWORKS still answers other calls; it ends when the box
is closed. `run_study` says in its error that this is a known fault. Start
SOLIDWORKS again and the server reconnects, but unsaved work is gone: save the
document before a study, so only the results are lost.

## 139. `HoleWizard5` starts the hole where the face was picked

Select the face from its handle (`IEntity.Select4`) and the selection has no
pick point: the wizard then starts the hole at the model origin's shadow on
the face's plane. Often that still works, and the hole is moved to its
centre afterwards. On a face that shadow misses it can fail: on the side of
a block standing 20 mm above the origin, and on a vise jaw's front face,
`HoleWizard5` returned null and made nothing, for simple and tapped holes
alike, while the same call on the block's top and back faces worked. Put
the first centre in the selection data before selecting (`ISelectData.X`,
`Y` and `Z`, in metres); `add_hole` does.

## 140. `ActivateDoc3` and `CloseDoc`: give the full path, not the title

With file extensions hidden in Windows, `bracket.SLDPRT` and
`bracket.SLDASM` are both titled `bracket`. `ActivateDoc3("bracket")` and
`CloseDoc("bracket")` then act on whichever SolidWorks finds first: a tool
that asked for the assembly got the part, and one that closed the assembly
closed nothing. Both calls take the full path (measured on 2025 SP5), and the
file name with its extension works too. Use `com_utils.open_name(adapter,
doc)`, which gives the path, or the title of a document never saved. Compare
paths, not titles, to tell whether the right document is active.

## 141. `IMassProperty`: read `Mass` before `Volume`

On an object from `CreateMassProperty`, the first value read decides how the
rest are worked out. Read `Volume` first and `Mass` and `GetMomentOfInertia`
come back for a density of 1: 0.00002 kg for a 0.156 kg steel block. Read
`Mass` or `Density` first and every value is right, before and after a
rebuild, but not with the mass overridden (`override_mass_properties`): then
it can still give the density-1 mass. `CreateMassProperty2` and the
`IModelDoc2.GetMassProperties` array were right in all of these, so
`get_mass_properties` reads the array and keeps the object as a fallback.

## 142. A selected body makes the first material assignment do nothing

After `get_body_mass_properties` the measured body stays selected, and the
next `SetMaterialPropertyName2` left the part without its material; the same
call a second time worked. Clear the selection first (`set_material` and
`remove_material` do).

## 143. A force, torque or heat power goes on every selected face in full

`AddForce3` on two faces with 1000 N gives a 2000 N reaction, a torque on two
faces gives twice the twist, and 10 W of heat power on two faces gives the
temperatures of 20 W (2025 SP5). The tools take a total, so they divide it by
the number of faces (`PER_FACE_LOADS` in `simulation.py`). A remote load is
different: 1000 N on two faces reacts with 1000 N.

## 144. The Simulation solver can stop for good; end `STAR.exe`, not SOLIDWORKS

`RunAnalysis` starts `STAR.exe` and waits for it. Twice in one day (2025 SP5,
2026-12-26) it never came back. The second time, on a bolted joint with
contact, the solver had written its files for 19 s and then did nothing but
try to open one file, about 70 times a second: 3 % of one processor, no data
read or written, and no other program holding any of its files. SOLIDWORKS
did not respond meanwhile. Killing the client there had crashed SOLIDWORKS
earlier the same day (#138 is probably the same fault, seen from its dialog).

Ending only `STAR.exe` freed it: SOLIDWORKS responded within three seconds,
with the documents still open, and showed a "study : Failed" box with an OK
button. Once `RunAnalysis` still did not return, for 14 minutes, though
SOLIDWORKS answered every other call and solved the same study for a second
client in 1.3 s. The call was lost, so the watch cancels it
(`CoCancelCall`, after `CoEnableCallCancellation` on the calling thread; it
fails there with 0x80010002) when it has not returned 15 s after the solver
was ended. `run_study` watches for this
(`adapters/solidworks/solver_watch.py`): a solver that uses under a tenth of
one processor, moves under 1 MB and has few page faults for
`SOLIDWORKS_MCP_SOLVER_STALL_SECONDS` (default 60; 0 turns it off) is ended
and the study started once more (`solver_restarted` in the reply). It has to be
the solver of this very call (#150); another one is only named in the log.

Once it did not go well: SOLIDWORKS crashed (access violation in
`cosworks.dll`) at the moment two "Failed" boxes were closed, the new one and
one of an older solve, whose client had been killed and whose assembly had
been closed since. On a fresh SOLIDWORKS the same test passed five
times out of five. So do not stop the server during a solve; if that happened,
restart SOLIDWORKS before the next study.
The rescue is tested on simulated processes only. A live test used to suspend a
real solver; it was removed, since it could hit another client's.

## 145. `CreateSaveBodyFeature` leaves a new assembly active

`IFeatureManager.CreateSaveBodyFeature(Bodies, FilePaths, AssemName, ConsumeBody,
CopyCustomProperty)` writes the part, opens it, and also makes a new assembly,
never saved, that becomes the active document. An empty `AssemName` and a null
string both do so; `None` is refused ("Type mismatch"). Every later call then
works on that assembly: saving a second body failed with "requires an active
part document" (SOLIDWORKS 2025 SP5).

Read the open documents before the call. Afterwards close the assembly and the
written part, if they were not open before, and activate the part again. The
saved body has a new name from then on, that of the feature ("Save Bodies1").

## 146. The remembered document and `ActiveDoc` can be two documents

`currentModel` is the document the session opened, created or activated. A
person can switch, open or close documents in the window at any time and no call
reports it. Some calls work on the document object they are given (`Save3`,
`CloseDoc`) and others on whatever is active (`SaveAs3` exports, pictures,
`ActiveDoc`). One session then saved one part and exported another, with success
both times.

`_handle_com_operation` now compares the two before every operation and refuses
with `document_conflict` before anything is done (`document_identity.py`). Only
the operations in `INDEPENDENT_OPERATIONS` are not checked: those that choose
the document themselves or need none. Leave a new tool out of that list unless
it is one of those. In code that changes the document:

- where the code itself needs `ActiveDoc`, take it once from
  `active_document(adapter)` and work on that dispatch. The check before the
  operation is no promise for a second read: somebody can switch in between.
  A picture is of the window in front, so `export_image` checks again just
  before and after it, and keeps the earlier file when that fails;
- set it with `track_document(adapter, doc)`, not `currentModel = doc`: the
  open sketch and its entity ids belong to one document and must go with it;
- leave `currentModel` active when done. `CloseDoc` activates whatever was open
  before, not the document you mean: `import_dxf` closed an empty part and the
  import stayed remembered while another part was active;
- work on another file for a moment between `remember_session` and
  `restore_session`.

Measured on SOLIDWORKS 2025 SP5: two dispatches are the same document when
their `_oleobj_` compare equal; this held for `ActiveDoc`,
`GetOpenDocumentByName` and the handle `NewDocument` gave. After a document is
closed every member of its handle fails with RPC_E_DISCONNECTED
(-2147417848), also when the same file is opened again. That error alone does
not mean SolidWorks is gone.

## 147. `CloseDoc` can leave the document open, and says nothing

`CloseDoc` returns nothing. On SOLIDWORKS 2025 SP5 the CAM add-in asked "Save
changes to ...?" about a sample part that SolidWorks itself called unchanged.
`CloseDoc` returned at once, the part stayed open, and `close_model` had
reported success. Look afterwards at `ActiveDoc` and in `GetDocuments`, by full
path (title when never saved). A part that an open assembly uses stays in that
list, but with `Visible` false: that is closed. When the list cannot be read,
the document's own handle answers: once closed, its members fail with
RPC_E_DISCONNECTED. Without any answer, say so; do not report it closed.

The same caution applies to every answer that can cost work:

- a `GetSaveFlag` that could not be read is not "nothing to save";
- after `Save3`, error bits or a `GetSaveFlag` that is still true are a failed
  save, also with a return of true. A changed file proves nothing: a save that
  broke off changes the size and time too. Only a return of false without error
  bits is overruled, by a false `GetSaveFlag`;
- before `ExitApp`, `GetDocuments`, `GetDocumentCount` and `ActiveDoc` must
  agree. The count is accepted with or without the parts an assembly loaded,
  because which of the two it gives was not measured.

## 148. Simulation keeps its results when the geometry changes

Measured on SOLIDWORKS 2025 SP5 with a 10 x 10 x 100 mm bar pulled by 1000 N.
After the length was set to 150 mm, `ICWStudy::Results` still gave the 100 mm
bar's 0.00475 mm, 33.5 % below the 0.00714 mm of the bar on the screen, and
nothing said so. Changing a load, removing one, or making a new mesh is
different: `Results` is then None.

So a result object proves nothing about the present model. `run_study` notes
the geometry it solved (`simulation_geometry.remember_solve`) and every reader
calls `check_results` before it reads:

- another geometry: refused, `results_outdated`;
- the same geometry, read completely, with `NeedsRebuild2` at 0: `unchanged`;
- anything else is `unknown`: solved by hand or in another session, a mesh this
  session never compared, a body that could not be read, a waiting rebuild.

Two comparisons that look right and are not: the mesh's note (a new mesh is not
a new solve), and two marks whose bodies both failed to read (they are equal).
A fatigue study is as old as the static study it reads. A motion study cannot be
compared this way at all, because playing it moves the components.

## 149. `None` from an assembly call is not zero

`GetComponents` gives None for an empty assembly and also when the call fails.
Believe 0 only when `GetComponentCount` says 0. In the feature tree a failed
`GetNextFeature` looks like the end of the tree, so a mate count from a walk
that broke off is too low: count nothing then.

The options of `IInterferenceDetectionMgr` can fail to take. The check then
answers another question, for example without touching faces, and "0 found" is
wrong. Read each option back before `GetInterferenceCount`, and accept only a
whole number from 0 up as a count. The read-back was not measured live yet.

## 150. One SOLIDWORKS can have two clients, and a person

Found by review and tested on simulated processes and windows, not live.

A process id says too little. Two MCP servers can be connected to one
`SLDWORKS.exe`, a person can work in its window, and Windows gives the id of an
ended process to the next one. Before closing or ending anything, prove whose it
is; when that fails, leave it and say so.

- **Calls:** `session_owner.exclusive` holds the mutex
  `Global\SolidWorksMCP-<pid>-<start time>` for each operation, its settle pause
  included. Windows frees it when the holder dies (`WAIT_ABANDONED`). Only
  servers with this code take it: not a macro, an add-in or a person. Between two
  calls of one client another client can still do something; the document check
  (#146) catches a changed document.
- **`STAR.exe`:** ended only when its parent chain leads to the SOLIDWORKS of
  this call (each parent older than its child), it was not there at a first look
  that worked, and it is the only new one. Its start time is read again from the
  handle that ends it. If a release starts the solver through a program that has
  ended by then, the chain breaks and a stuck solver is no longer ended.
- **Dialogs:** the same process, a new window and nobody at the keyboard do not
  prove whose a dialog is, and a list of dangerous words misses other languages
  and text SOLIDWORKS draws itself. So only known messages are closed: readable
  as a whole, OK as the only button, no question, one of the titles Simulation
  uses (`SIMULATION_TITLES`), and either the whole text in `NOTICES` or one line
  that ends like `FAILED_SOLVE` (all English). The window is read again right before the
  message is sent. Even these are left when they were up before the call, or
  there was keyboard or mouse input with SOLIDWORKS in front
  (`GetLastInputInfo`) during it. Add a message to the list only when its one
  answer changes nothing.

## 151. An assembly's STL is one file only when a preference says so

Measured on SOLIDWORKS 2025 with three blocks (40 x 30 x 20 mm twice and
10 x 10 x 50 mm once, 53000 mm3, from -70, 0, 0 to 40, 130, 55).

- **Symptom:** `SaveAs3("asm.stl", 0, 2)` returned without an error and wrote no
  `asm.stl`, but `asm - P-1.STL`, `asm - P-2.STL` and `asm - Q-1.STL` beside it.
- **Cause:** the toggle `swSTLComponentsIntoOneFile` (72) is off by default.
  There is no export object for it: `swExportDataFileType_e` has only PDF, so
  `GetExportFileData(2)` gives `None`.
- **Fix:** set 72 for the save and put it back (`stl_preferences.temporary`), also
  when the save fails. One file then held 36 triangles in three shells and
  53000 mm3. `_save_stl` exports into a temporary folder first, so that part files
  never land among the user's files.
- **Coordinates move:** with `swSTLDontTranslateToPositive` (71) off, the default,
  the mesh is shifted into positive space: X went from -70..40 to 0.7..110.7 and
  Y and Z, already positive, stayed. Distances between the components are right.
  The preference is left as the user has it; `min_mm` and `max_mm` in the reply show
  where the mesh is. 3MF is not shifted.
- **Options:** `swSaveAsOptions_Silent` is 1 and `_Copy` is 2, so 2 alone is not
  silent. Whole-document exports pass 3.
- **`IModelDocExtension::SaveAs2` takes eight arguments** (name, version, options,
  export data, prefix text, prefix flag, errors, warnings). With six it fails with
  "Type mismatch".

A 3MF of the same assembly stores each part's mesh once and repeats it through
`component` and `item` transforms, and wraps every mesh in an object of its own:
five objects, two meshes, three instances. Adding up the meshes in the file gave 24
triangles and a 40 x 30 x 50 mm box; placing them gave 36 and 110 x 130 x 55.
