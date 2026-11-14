"""Unit tests for the sheet metal mixin and helpers, over a fake SOLIDWORKS part.

The fake holds a feature tree and builds the features the real calls build
(Base-Flange, Sheet-Metal, Flat-Pattern, Edge-Flange, Hem with their bends),
so each operation's call sequence and payload are checked without COM.
"""

from __future__ import annotations

import builtins
import math
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import sheet_metal as sm
from solidworks_mcp.adapters.solidworks.sheet_metal import SolidWorksSheetMetalMixin

# ---- fake SOLIDWORKS ----------------------------------------------------------


class _Feature:
    def __init__(
        self, model, name, type_name, definition=None, subs=(), suppressed=False
    ):
        self.model = model
        self.Name = name
        self.type_name = type_name
        self.definition = definition
        self.subs = list(subs)
        self.suppressed = suppressed
        self.modify_ok = True

    def GetTypeName2(self):
        return self.type_name

    def GetNextFeature(self):
        features = self.model.features
        index = features.index(self)
        return features[index + 1] if index + 1 < len(features) else None

    def GetFirstSubFeature(self):
        return self.subs[0] if self.subs else None

    def GetDefinition(self):
        return self.definition

    def Select2(self, append, mark):
        if not self.model.selectable:
            return False
        self.model.selected = self
        self.model.selection_log.append((self.Name, mark))
        return True

    def IsSuppressed(self):
        return self.suppressed

    def GetSpecificFeature2(self):
        return self.definition

    def ModifyDefinition(self, data, model, callout):
        return self.modify_ok


class _Editable:
    """A feature definition whose bend allowance can be replaced."""

    def __init__(self, on_set=None):
        self.allowance = None
        self.access = []
        self.released = 0
        self.on_set = on_set
        self.set_fails = False

    def AccessSelections(self, model, component):
        self.access.append(component)
        return True

    def ReleaseSelectionAccess(self):
        self.released += 1

    def SetCustomBendAllowance(self, allowance):
        if self.set_fails:
            raise RuntimeError("SetCustomBendAllowance blew up")
        self.allowance = allowance
        if self.on_set is not None:
            self.on_set(allowance)


class _Sub:
    def __init__(self, type_name, parent_subs):
        self.type_name = type_name
        self.parent_subs = parent_subs
        self.Name = type_name
        self.definition = _Editable()
        self.modify_ok = True

    def GetTypeName2(self):
        return self.type_name

    def GetDefinition(self):
        return self.definition

    def ModifyDefinition(self, data, model, callout):
        return self.modify_ok

    def GetNextSubFeature(self):
        index = self.parent_subs.index(self)
        return (
            self.parent_subs[index + 1] if index + 1 < len(self.parent_subs) else None
        )


def _with_subs(feature, *types):
    for type_name in types:
        feature.subs.append(_Sub(type_name, feature.subs))
    return feature


class _Vertex:
    def __init__(self, point):
        self.point = point

    def GetPoint(self):
        return self.point


class _Edge:
    def __init__(self, line=True, ends=((0.0, 0.0, 0.0), (0.0, 0.0, 0.0))):
        self.line = line
        self.selected = False
        self.ends = [_Vertex(end) for end in ends]

    def GetStartVertex(self):
        return self.ends[0]

    def GetEndVertex(self):
        return self.ends[1]

    def GetCurve(self):
        return SimpleNamespace(IsLine=lambda: self.line)

    def Select4(self, append, data):
        self.selected = True
        return self.model_selectable


class _SheetMetalData(_Editable):
    def __init__(self):
        # As SOLIDWORKS: a new allowance here lands on the Base-Flange's record.
        super().__init__(on_set=lambda a: setattr(self.base, "allowance", a))
        self.Thickness = 0.002
        self.BendRadius = 0.002
        self.BendAllowanceType = 2
        self.KFactor = 0.5
        self.BendAllowance = 0.0031
        self.allowance = SimpleNamespace(KFactor=0.44)
        self.base = SimpleNamespace(allowance=None)

    def GetCustomBendAllowance(self):
        return self.allowance


class _BaseFlangeData:
    def __init__(self, gauge=None):
        self.initialized = None
        self.allowance = None
        self.gauge = gauge or {}

    def Initialize(self, *args):
        self.initialized = args
        self.allowance = args[2]

    def GetCustomBendAllowance(self):
        return self.allowance

    # gauge table reads (the fake table is model.gauge)
    def GetTableThicknesses(self):
        return self.gauge.get("gauges")

    def GetTableRadii(self, gauge):  # SOLIDWORKS needs the gauge name
        return self.gauge.get("radii")

    @property
    def TableKFactor(self):
        return self.gauge.get("k", -1.0)


class _Manager:
    def __init__(self, model):
        self.model = model
        self.calls: list[tuple] = []

    def GetFeatureCount(self, _top):
        return len(self.model.features)

    def CreateCustomBendAllowance(self):
        return SimpleNamespace(Type=None, KFactor=None)

    def CreateDefinition(self, type_id):
        self.calls.append(("CreateDefinition", type_id))
        return _BaseFlangeData(self.model.gauge)

    def CreateFeature(self, data):
        self.calls.append(("CreateFeature", data))
        if not self.model.builds:
            return None
        model = self.model
        model.sm_data.base = data
        if model.keeps_calculation is False:
            data.allowance = SimpleNamespace(Type=2, KFactor=0.5)
        base = _Feature(model, "Base-Flange1", "SMBaseFlange", data)
        if getattr(data, "D1EndConditionDistance", None):
            _with_subs(base, "OneBend")
        model.features += [
            _Feature(model, "Sheet-Metal1", "SheetMetal", model.sm_data),
            base,
            _Feature(model, "Flat-Pattern1", "FlatPattern", suppressed=True),
        ]
        model.volume = 4.8e-6
        return base

    def InsertSheetMetalEdgeFlange2(self, *args):
        self.calls.append(("InsertSheetMetalEdgeFlange2", args))
        if not self.model.builds:
            return None
        count = sum(f.type_name == "EdgeFlange" for f in self.model.features) + 1
        if self.model.flange_fails_at == count:
            # Its profile sketch is left behind, as SOLIDWORKS leaves it.
            self.model.features.insert(
                -1, _Feature(self.model, "Sketch9", "ProfileFeature")
            )
            return None
        feature = _Feature(
            self.model,
            f"Edge-Flange{count}",
            "EdgeFlange",
            SimpleNamespace(OffsetDistance=0.017),
        )
        feature.modify_ok = self.model.modify_ok
        self.model.features.insert(-1, _with_subs(feature, "OneBend"))
        self.model.volume += 1.4e-6
        self.model.generation += 1
        return feature

    def InsertRefPlane(self, *args):
        self.calls.append(("InsertRefPlane", args))
        if not self.model.plane_ok:
            return None
        if self.model.plane_feature:
            self.model.features.insert(-1, _Feature(self.model, "Plane1", "RefPlane"))
        return SimpleNamespace()

    def InsertSheetMetalMiterFlange(self, *args):
        self.calls.append(("InsertSheetMetalMiterFlange", args))
        if not self.model.builds:
            return None
        feature = _with_subs(
            _Feature(self.model, "Miter Flange1", "MiterFlange"), "OneBend", "OneBend"
        )
        self.model.features.insert(-1, feature)
        self.model.volume += 2.577e-6
        return feature

    def InsertSheetMetalHem2(self, *args):
        self.calls.append(("InsertSheetMetalHem2", args))
        if not self.model.builds:
            return None
        feature = _with_subs(_Feature(self.model, "Hem1", "Hem"), "OneBend")
        self.model.features.insert(-1, feature)
        self.model.volume += 0.87e-6
        return feature


class _SketchManager:
    def __init__(self, model):
        self.model = model
        self.lines: list[tuple] = []

    def SketchUseEdge(self, _chain):
        return self.model.use_edge_ok

    def CreateLine(self, *args):
        self.lines.append(args)
        return SimpleNamespace() if self.model.line_ok else None


class _Model:
    """A part document: features, selection, volume and the calls made."""

    def __init__(self, sheet_metal=False, flat=False, doc_type=1):
        self.type = doc_type
        self.features: list[Any] = [
            _Feature(self, "Origin", "OriginProfileFeature"),
        ]
        self.sm_data = _SheetMetalData()
        self.sketch = _Feature(
            self,
            "Sketch1",
            "ProfileFeature",
            SimpleNamespace(GetSketchContours=lambda: self.contours),
        )
        self.features.append(self.sketch)
        self.contours: Any = (SimpleNamespace(IsClosed=lambda: True),)
        self.FeatureManager = _Manager(self)
        self.SketchManager = _SketchManager(self)
        self.volume: Any = None
        self.Extension = SimpleNamespace(
            CreateMassProperty=lambda: SimpleNamespace(Volume=self.volume),
            DeleteSelection2=self._delete_selection,
        )
        self.builds = True
        self.selectable = True
        self.toggles = True
        self.use_edge_ok = True
        self.modify_ok = True
        self.edge_sketch: Any = SimpleNamespace(Name="Sketch2")
        self.selected: Any = None
        self.edges: dict[tuple, _Edge] = {}
        self.selection_log: list[tuple] = []
        self.plane_ok = True
        self.plane_feature = True
        self.line_ok = True
        self.on_plane = False
        self.deleted: list[str] = []
        self.deleted_with_options: Any = None
        self.cleared_at = 0
        self.flange_fails_at: int | None = None
        self.stale_edges = False
        self.generation = 0
        self.gauge: dict[str, Any] = {}
        self.keeps_calculation = True
        if sheet_metal:
            self.FeatureManager.CreateFeature(_BaseFlangeData())
            self.FeatureManager.calls.clear()
            self.features[-1].suppressed = not flat

    # IModelDoc2
    def FirstFeature(self):
        return self.features[0]

    def FeatureByName(self, name):
        return next((f for f in self.features if f.Name == name), None)

    def ClearSelection2(self, _all):
        self.selected = None
        self.cleared_at = len(self.selection_log)

    def ForceRebuild3(self, _top):
        return True

    def EditRebuild3(self):
        return True

    def EditSuppress2(self):
        if self.toggles:
            self.selected.suppressed = True

    def EditUnsuppress2(self):
        if self.toggles:
            self.selected.suppressed = False

    def InsertSketchForEdgeFlange(self, edge, angle, flip):
        if self.stale_edges and edge.resolved_at != self.generation:
            return None  # as SOLIDWORKS: an edge looked up before a rebuild
        return self.edge_sketch and _Feature(self, "Sketch2", "ProfileFeature")

    def EditSketch(self):
        pass

    def GetActiveSketch2(self):
        start = SimpleNamespace(X=-0.03, Y=0.0)
        end = SimpleNamespace(X=0.03, Y=0.0)
        line = SimpleNamespace(GetStartPoint2=lambda: start, GetEndPoint2=lambda: end)
        return SimpleNamespace(
            GetSketchSegments=lambda: [line], ModelToSketchTransform="xform"
        )

    def InsertSketch2(self, _rebuild):
        selected = self.selected
        if self.on_plane:
            self.on_plane = False
            sketch = _Feature(self, "Sketch3", "ProfileFeature")
            self.features.insert(-1, sketch)
        elif selected is not None and selected.type_name == "RefPlane":
            self.on_plane = True

    def FeatureByPositionReverse(self, index):
        ordered = list(reversed(self.features))
        return ordered[index] if index < len(ordered) else None

    def EditDelete(self):
        self.deleted.append(self.selected.Name if self.selected else None)
        return True

    def _delete_selection(self, options):
        """IModelDocExtension.DeleteSelection2: removes every selected feature."""
        selected = self.selection_log[self.cleared_at :]
        names = [name for name, _mark in selected if isinstance(name, str)]
        self.deleted_with_options = (names, options)
        self.features = [f for f in self.features if f.Name not in names]
        return True

    def SetAddToDB(self, _on):
        pass

    def SetDisplayWhenAdded(self, _on):
        pass


class _Picker:
    """Stands in for _BodyEntityPicker: edges by rounded mm point."""

    def __init__(self, adapter):
        self.model = adapter.currentModel

    def nearest(self, getter, point):
        key = tuple(round(v * 1000) for v in point)
        edge = self.model.edges.get(key)
        if edge is None:
            return None
        edge.resolved_at = self.model.generation
        return (edge, 0.0)

    def select(self, entity, append, mark=0):
        self.model.selection_log.append((entity, mark))
        return True


class _Maths:
    """IMathUtility: a point's sketch coordinates are its model x and y."""

    def CreatePoint(self, array):
        values = list(getattr(array, "value", array))
        return SimpleNamespace(
            MultiplyTransform=lambda _t: SimpleNamespace(ArrayData=tuple(values))
        )


class _Harness(SolidWorksSheetMetalMixin):
    """The mixin plus the PyWin32Adapter members it relies on."""

    def __init__(self, model: Any = None) -> None:
        self.currentModel = model
        self.swApp = SimpleNamespace(GetMathUtility=lambda: _Maths())

    def _handle_com_operation(self, name, operation, *args):
        try:
            data = operation(*args)
        except Exception as e:  # mirrors PyWin32Adapter._handle_com_operation
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {e}"
            )
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=data)

    def _attempt(self, operation, default=None):
        try:
            return operation()
        except Exception:
            return default

    def _get_attr_or_call(self, obj, name):
        value = getattr(obj, name)
        return value() if callable(value) else value

    def _require_doc_type(self, allowed, operation):
        if self.currentModel is None:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if self.currentModel.type not in allowed:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"{operation} needs an active part document",
            )
        return None


@pytest.fixture(autouse=True)
def _fakes(monkeypatch) -> None:
    monkeypatch.setattr(sm, "_BodyEntityPicker", _Picker)
    monkeypatch.setattr(sm, "_null_callout", lambda: None)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.features.sw_type_info.flagged",
        lambda obj, *_: obj,
    )


def _edge(model, point, line=True, selectable=True) -> _Edge:
    edge = _Edge(line)
    edge.model_selectable = selectable
    model.edges[tuple(point)] = edge
    return edge


# ---- pure helpers ---------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "name"),
    [
        (1, "bend_table"),
        (2, "k_factor"),
        (3, "bend_allowance"),
        (4, "bend_deduction"),
        (9, "other"),
        (None, "other"),
        ("x", "other"),
    ],
)
def test_allowance_type_name(value, name) -> None:
    assert sm.allowance_type_name(value) == name


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ((2, 2, 0.5, None), None),
        ((0, 2, 0.5, None), "thickness_mm must be greater than 0"),
        ((2, -1, 0.5, None), "bend_radius_mm must not be negative"),
        ((2, 2, 1.0, None), "k_factor must be between 0 and 1"),
        ((2, 2, 0.5, 0), "depth_mm must be greater than 0"),
    ],
)
def test_check_base_flange_inputs(args, problem) -> None:
    assert sm.check_base_flange_inputs(*args) == problem


def test_check_edge_points() -> None:
    assert sm.check_edge_points([[0, 0, 0]]) is None
    assert sm.check_edge_points([]) == "Give at least one edge point"
    assert "needs x, y and z" in sm.check_edge_points([[0, 0]])


@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        ((10, 90, "outer_virtual_sharp", "material_inside", None), None),
        ((0, 90, "outer_virtual_sharp", "material_inside", None), "length_mm"),
        ((10, 180, "outer_virtual_sharp", "material_inside", None), "angle_deg"),
        ((10, 90, "nowhere", "material_inside", None), "length_reference"),
        ((10, 90, "outer_virtual_sharp", "nowhere", None), "position"),
        ((10, 90, "outer_virtual_sharp", "material_inside", -1), "bend_radius_mm"),
        ((10, 90, "outer_virtual_sharp", "material_inside", None, 0.5), None),
        ((10, 90, "outer_virtual_sharp", "material_inside", None, -0.1), "gap_mm"),
    ],
)
def test_check_edge_flange_inputs(args, fragment) -> None:
    problem = sm.check_edge_flange_inputs(*args)
    assert problem is None if fragment is None else fragment in problem


@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        (("closed", "inside", 6, 0, 0, 0), None),
        (("open", "outside", 6, 1, 0, 0), None),
        (("rolled", "inside", 0, 0, 270, 1), None),
        (("bad", "inside", 6, 0, 0, 0), "hem_type"),
        (("closed", "bad", 6, 0, 0, 0), "position"),
        (("closed", "inside", 0, 0, 0, 0), "length_mm"),
        (("open", "inside", 6, 0, 0, 0), "gap_mm"),
        (("tear_drop", "inside", 0, 0, 200, 0), "radius_mm"),
        (("rolled", "inside", 0, 0, 0, 1), "angle_deg"),
    ],
)
def test_check_hem_inputs(args, fragment) -> None:
    problem = sm.check_hem_inputs(*args)
    assert problem is None if fragment is None else fragment in problem


def test_dispatch_array_without_pywin32(monkeypatch) -> None:
    real_import = builtins.__import__

    def no_pywin32(name, *args, **kwargs):
        if name in ("pythoncom", "win32com.client"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_pywin32)
    assert sm._dispatch_array(("a", "b")) == ["a", "b"]


def test_dispatch_array_with_pywin32() -> None:
    pytest.importorskip("pythoncom")
    assert sm._dispatch_array([]) is not None


# ---- create_base_flange ------------------------------------------------------------


@pytest.mark.asyncio
async def test_base_flange_from_a_closed_sketch() -> None:
    model = _Model()

    result = await _Harness(model).create_base_flange("Sketch1", 2, 2, 0.4)

    assert result.is_success, result.error
    assert result.data["feature"] == "Base-Flange1"
    assert result.data["profile"] == "closed"
    assert result.data["volume_mm3"] == pytest.approx(4800.0)
    assert result.data["parameters"]["thickness_mm"] == 2.0
    created = model.FeatureManager.calls[0]
    assert created == ("CreateDefinition", 34)
    data = model.FeatureManager.calls[1][1]
    assert data.Thickness == pytest.approx(0.002)
    assert data.initialized[2].KFactor == 0.4  # a real allowance, never None
    assert not hasattr(data, "D1EndConditionDistance")


@pytest.mark.asyncio
async def test_base_flange_open_profile_and_reverse() -> None:
    model = _Model()
    model.contours = (SimpleNamespace(IsClosed=lambda: False),)

    result = await _Harness(model).create_base_flange(
        "Sketch1", 2, 2, depth_mm=30, reverse_thickness=True
    )

    assert result.data["profile"] == "open"
    assert result.data["parameters"]["bend_count"] == 1
    data = model.FeatureManager.calls[1][1]
    assert data.D1EndConditionDistance == pytest.approx(0.03)
    assert data.ReverseThickness is True


@pytest.mark.asyncio
async def test_base_flange_open_profile_needs_depth() -> None:
    model = _Model()
    model.contours = (SimpleNamespace(IsClosed=lambda: False),)

    result = await _Harness(model).create_base_flange("Sketch1", 2, 2)

    assert "open profile, so depth_mm is required" in result.error
    assert model.FeatureManager.calls == []


@pytest.mark.asyncio
async def test_base_flange_with_no_contours_is_closed() -> None:
    model = _Model()
    model.contours = None

    result = await _Harness(model).create_base_flange("Sketch1", 2, 2)

    assert result.data["profile"] == "closed"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("setup", "sketch", "fragment"),
    [
        ("sheet_metal", "Sketch1", "already has a base flange"),
        ("plain", "Sketch9", "No sketch named 'Sketch9'"),
        ("no_build", "Sketch1", "built no feature"),
    ],
)
async def test_base_flange_refusals(setup, sketch, fragment) -> None:
    model = _Model(sheet_metal=setup == "sheet_metal")
    model.builds = setup != "no_build"

    result = await _Harness(model).create_base_flange(sketch, 2, 2)

    assert fragment in result.error


@pytest.mark.asyncio
async def test_base_flange_input_and_document_guards() -> None:
    assert (await _Harness(_Model()).create_base_flange("Sketch1", 0, 2)).error == (
        "thickness_mm must be greater than 0"
    )
    assert (await _Harness().create_base_flange("Sketch1", 2, 2)).error == (
        "No active model"
    )
    drawing = await _Harness(_Model(doc_type=3)).create_base_flange("Sketch1", 2, 2)
    assert "needs an active part" in drawing.error


# ---- get_sheet_metal_parameters ----------------------------------------------------


@pytest.mark.asyncio
async def test_parameters_read_back() -> None:
    result = await _Harness(_Model(sheet_metal=True)).get_sheet_metal_parameters()

    assert result.data == {
        "thickness_mm": 2.0,
        "bend_radius_mm": 2.0,
        "bend_allowance_type": "k_factor",
        "k_factor": 0.5,
        "bend_allowance_mm": None,
        "bend_deduction_mm": None,
        "bend_table_path": None,
        "gauge_table_path": None,
        "gauge": None,
        "flattened": False,
        "bend_count": 0,
    }


@pytest.mark.asyncio
async def test_parameters_k_factor_from_the_custom_allowance() -> None:
    model = _Model(sheet_metal=True)
    model.sm_data.KFactor = None

    result = await _Harness(model).get_sheet_metal_parameters()

    assert result.data["k_factor"] == 0.44


@pytest.mark.asyncio
@pytest.mark.parametrize(("raw", "expected"), [(0.0031, 3.1), (None, None)])
async def test_parameters_bend_allowance(raw, expected) -> None:
    model = _Model(sheet_metal=True)
    model.sm_data.BendAllowanceType = 3
    model.sm_data.BendAllowance = raw

    result = await _Harness(model).get_sheet_metal_parameters()

    assert result.data["bend_allowance_type"] == "bend_allowance"
    assert result.data["bend_allowance_mm"] == expected
    assert result.data["k_factor"] is None


@pytest.mark.asyncio
async def test_parameters_bend_table_and_no_flat_pattern() -> None:
    model = _Model(sheet_metal=True)
    model.sm_data.BendAllowanceType = 1
    model.features.pop()  # the Flat-Pattern feature

    result = await _Harness(model).get_sheet_metal_parameters()

    assert result.data["bend_allowance_type"] == "bend_table"
    assert result.data["flattened"] is None


@pytest.mark.asyncio
async def test_parameters_without_sheet_metal() -> None:
    result = await _Harness(_Model()).get_sheet_metal_parameters()

    assert "not sheet metal" in result.error
    assert (await _Harness().get_sheet_metal_parameters()).error == "No active model"


# ---- set_sheet_metal_flat ----------------------------------------------------------


@pytest.mark.asyncio
async def test_flatten_then_fold() -> None:
    model = _Model(sheet_metal=True)
    harness = _Harness(model)

    flat = await harness.set_sheet_metal_flat(True)
    again = await harness.set_sheet_metal_flat(True)
    folded = await harness.set_sheet_metal_flat(False)

    assert flat.data == {"flattened": True, "changed": True, "volume_mm3": 4800.0}
    assert again.data["changed"] is False
    assert folded.data["flattened"] is False


@pytest.mark.asyncio
async def test_flatten_failures() -> None:
    model = _Model(sheet_metal=True)
    model.toggles = False
    assert "did not flatten" in (await _Harness(model).set_sheet_metal_flat(True)).error

    model.selectable = False
    assert (
        "Could not select" in (await _Harness(model).set_sheet_metal_flat(True)).error
    )

    model.features.pop()
    assert "no Flat-Pattern" in (await _Harness(model).set_sheet_metal_flat(True)).error

    assert (
        "not sheet metal" in (await _Harness(_Model()).set_sheet_metal_flat(True)).error
    )
    assert (await _Harness().set_sheet_metal_flat(True)).error == "No active model"


# ---- add_edge_flange ---------------------------------------------------------------


@pytest.mark.asyncio
async def test_edge_flange_on_one_edge() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))

    result = await _Harness(model).add_edge_flange([[0, 20, 0]], 15)

    assert result.is_success, result.error
    assert result.data == {
        "features": ["Edge-Flange1"],
        "volume_before_mm3": 4800.0,
        "volume_after_mm3": 6200.0,
        "bend_count": 1,
        "folded_first": False,
    }
    args = model.FeatureManager.calls[-1][1]
    assert args[2] == 129  # default radius + default relief
    assert args[3] == pytest.approx(math.pi / 2)
    assert (args[5], args[11]) == (1, 1)  # material inside, outer virtual sharp
    assert len(model.SketchManager.lines) == 3
    flange = model.FeatureByName("Edge-Flange1")
    assert flange.definition.OffsetDistance == pytest.approx(0.015)


@pytest.mark.asyncio
async def test_edge_flange_folds_a_flat_part_and_overrides_radius() -> None:
    model = _Model(sheet_metal=True, flat=True)
    _edge(model, (0, 20, 0))
    _edge(model, (0, -20, 0))

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0], [0, -20, 0]], 10, 60, "tangent_bend", "bend_outside", 1.0
    )

    assert result.data["features"] == ["Edge-Flange1", "Edge-Flange2"]
    assert result.data["folded_first"] is True
    args = model.FeatureManager.calls[-1][1]
    assert args[2] == 128
    assert args[4] == pytest.approx(0.001)
    # tangent_bend is built as outer virtual sharp, 10 + (1 + 2) * tan(30 deg)
    assert (args[5], args[11]) == (3, 1)
    assert args[6] == pytest.approx((10 + 3 * math.tan(math.radians(30))) / 1000)


class _Editor:
    """Stands in for FlangeProfileEditor: records each reshape."""

    calls: list[tuple] = []
    fails = False

    def __init__(self, adapter):
        self.adapter = adapter

    def reshape(self, feature, start, end):
        _Editor.calls.append((feature.Name, start, end))
        if _Editor.fails:
            raise RuntimeError("SOLIDWORKS could not rebuild it")
        return {"profile_mm": [[start or 0, 0]]}


@pytest.mark.asyncio
async def test_edge_flanges_with_offsets_reshape_each_flange(monkeypatch) -> None:
    from solidworks_mcp.adapters.solidworks import sheet_metal_flange_edits

    monkeypatch.setattr(sheet_metal_flange_edits, "FlangeProfileEditor", _Editor)
    monkeypatch.setattr(_Editor, "calls", [])
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))
    _edge(model, (0, -20, 0))

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0], [0, -20, 0]], 15, end_offset_mm=5
    )

    assert _Editor.calls == [("Edge-Flange1", None, 5), ("Edge-Flange2", None, 5)]
    assert (result.data["start_offset_mm"], result.data["end_offset_mm"]) == (0.0, 5)
    assert result.data["profiles"] == [{"profile_mm": [[0, 0]]}] * 2


@pytest.mark.asyncio
async def test_a_failed_offset_removes_the_flanges(monkeypatch) -> None:
    from solidworks_mcp.adapters.solidworks import sheet_metal_flange_edits

    monkeypatch.setattr(sheet_metal_flange_edits, "FlangeProfileEditor", _Editor)
    monkeypatch.setattr(_Editor, "fails", True)
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))

    result = await _Harness(model).add_edge_flange([[0, 20, 0]], 15, start_offset_mm=5)

    assert "could not rebuild it" in result.error
    assert "Edge-Flange1" not in [f.Name for f in model.features]


@pytest.mark.asyncio
async def test_edge_flange_offset_refusals() -> None:
    model = _Model(sheet_metal=True)
    negative = await _Harness(model).add_edge_flange(
        [[0, 20, 0]], 15, start_offset_mm=-1
    )
    assert negative.error == "start_offset_mm must be 0 or more"
    together = await _Harness(model).add_edge_flange(
        [[0, 20, 0], [0, -20, 0]], 15, one_feature=True, end_offset_mm=2
    )
    assert "apply to separate flanges" in together.error


def _items(array) -> list:
    """The items of a ``_dispatch_array`` result, a VARIANT or a plain list."""
    return list(getattr(array, "value", array))


@pytest.mark.asyncio
async def test_edge_flange_one_feature_over_all_edges_with_gap_and_trim() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))
    _edge(model, (0, -20, 0))

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0], [0, -20, 0]],
        15,
        one_feature=True,
        gap_mm=0.5,
        trim_side_bends=True,
    )

    assert result.is_success, result.error
    assert result.data["features"] == ["Edge-Flange1"]
    flange_calls = [c for c in model.FeatureManager.calls if c[0].endswith("Flange2")]
    assert len(flange_calls) == 1
    edges, sketches = flange_calls[0][1][0], flange_calls[0][1][1]
    assert len(_items(edges)) == len(_items(sketches)) == 2
    assert len(model.SketchManager.lines) == 6  # three per profile
    definition = model.FeatureByName("Edge-Flange1").definition
    # 15 mm to the outer sharp is 13 mm to the inner one, which one feature uses.
    assert definition.OffsetDistance == pytest.approx(0.013)
    assert definition.GapDistance == pytest.approx(0.0005)
    assert definition.UsePositionTrimSideBends is True


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("one_feature", "reference", "angle", "dim_type", "length_mm"),
    [
        # Separate flanges are built with the reference asked for.
        (False, "outer_virtual_sharp", 90, 1, 15.0),
        (False, "inner_virtual_sharp", 90, 2, 15.0),
        # One feature over several edges always measures to the inner virtual
        # sharp (SW 2025, sheet metal benchmark run and probe_flange_faults.py), so an
        # outer length L becomes L - t * tan(angle / 2) to the inner sharp.
        (True, "inner_virtual_sharp", 90, 2, 15.0),
        (True, "outer_virtual_sharp", 90, 2, 13.0),
        (True, "outer_virtual_sharp", 45, 2, 15 - 2 * math.tan(math.radians(22.5))),
        (True, "outer_virtual_sharp", 120, 2, 15 - 2 * math.tan(math.radians(60))),
        # tangent: 15 + (r + t) tan(45) to the outer sharp, less t to the inner
        (True, "tangent_bend", 90, 2, 17.0),
    ],
)
async def test_edge_flange_length_reference(
    one_feature, reference, angle, dim_type, length_mm
) -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))
    _edge(model, (0, -20, 0))

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0], [0, -20, 0]],
        15,
        angle,
        length_reference=reference,
        one_feature=one_feature,
    )

    assert result.is_success, result.error
    args = model.FeatureManager.calls[-1][1]
    assert args[11] == dim_type
    assert args[6] == pytest.approx(length_mm / 1000)
    for name in result.data["features"]:
        definition = model.FeatureByName(name).definition
        assert definition.OffsetDimType == dim_type
        assert definition.OffsetDistance == pytest.approx(length_mm / 1000)


@pytest.mark.asyncio
async def test_one_feature_outer_length_shorter_than_the_sharps_gap_is_refused() -> (
    None
):
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0]], 1, 120, one_feature=True
    )

    assert "too short" in result.error
    assert not [c for c in model.FeatureManager.calls if c[0].endswith("Flange2")]


@pytest.mark.asyncio
async def test_edge_flange_defaults_leave_gap_and_trim_alone() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))

    result = await _Harness(model).add_edge_flange([[0, 20, 0]], 15)

    assert result.is_success, result.error
    definition = model.FeatureByName("Edge-Flange1").definition
    assert not hasattr(definition, "GapDistance")
    assert not hasattr(definition, "UsePositionTrimSideBends")


@pytest.mark.asyncio
async def test_edge_flange_trim_side_bends_can_be_turned_off() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0]], 15, trim_side_bends=False
    )

    assert result.is_success, result.error
    definition = model.FeatureByName("Edge-Flange1").definition
    assert definition.UsePositionTrimSideBends is False


@pytest.mark.asyncio
async def test_edge_flange_rejects_a_negative_gap() -> None:
    result = await _Harness(_Model(sheet_metal=True)).add_edge_flange(
        [[0, 20, 0]], 15, one_feature=True, gap_mm=-1
    )

    assert "gap_mm" in result.error


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ("missing", "No edge passes through (0, 0, 50) mm"),
        ("curved", "is curved"),
        ("no_profile", "could not start the edge flange profile"),
        ("use_edge", "could not use the edge"),
        ("no_build", "built no feature"),
        ("modify", "did not accept the flange length"),
    ],
)
async def test_edge_flange_failures(change, fragment) -> None:
    model = _Model(sheet_metal=True)
    point = [0, 0, 50] if change == "missing" else [0, 20, 0]
    _edge(model, (0, 20, 0), line=change != "curved")
    model.edge_sketch = None if change == "no_profile" else model.edge_sketch
    model.use_edge_ok = change != "use_edge"
    model.builds = change != "no_build"
    model.modify_ok = change != "modify"

    result = await _Harness(model).add_edge_flange([point], 10)

    assert fragment in result.error


@pytest.mark.asyncio
async def test_edge_flanges_on_separate_edges_look_each_edge_up_afresh() -> None:
    """A flange's rebuild invalidates edges found before it (SW 2025): the
    second of two separate flanges failed with "could not start the profile"."""
    model = _Model(sheet_metal=True)
    model.stale_edges = True
    _edge(model, (0, 20, 0))
    _edge(model, (0, -20, 0))

    result = await _Harness(model).add_edge_flange([[0, 20, 0], [0, -20, 0]], 15)

    assert result.is_success, result.error
    assert result.data["features"] == ["Edge-Flange1", "Edge-Flange2"]


@pytest.mark.asyncio
async def test_edge_flange_failing_part_way_removes_what_it_built() -> None:
    model = _Model(sheet_metal=True)
    for y in (20, -20, 0):
        _edge(model, (0, y, 0))
    model.flange_fails_at = 3
    names_before = [f.Name for f in model.features]

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0], [0, -20, 0], [0, 0, 0]], 15
    )

    assert "built no feature" in result.error
    # Both flanges built before the failure and the failed one's sketch are gone,
    # with the sketches they absorbed (swDelete_Absorbed).
    assert [f.Name for f in model.features] == names_before
    deleted, options = model.deleted_with_options
    assert deleted == ["Edge-Flange1", "Edge-Flange2", "Sketch9"]
    assert options == 2  # swDelete_Absorbed


@pytest.mark.asyncio
async def test_edge_flange_failing_first_leaves_nothing_to_remove() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))
    model.builds = False

    result = await _Harness(model).add_edge_flange([[0, 20, 0]], 15)

    assert "built no feature" in result.error
    assert model.deleted_with_options is None


@pytest.mark.asyncio
async def test_edge_flange_guards() -> None:
    assert (
        "length_mm" in (await _Harness(_Model()).add_edge_flange([[0, 0, 0]], 0)).error
    )
    assert (
        await _Harness().add_edge_flange([[0, 0, 0]], 10)
    ).error == "No active model"
    plain = await _Harness(_Model()).add_edge_flange([[0, 0, 0]], 10)
    assert "not sheet metal" in plain.error


# ---- add_hem -----------------------------------------------------------------------


@pytest.mark.asyncio
async def test_closed_hem_uses_the_part_radius() -> None:
    model = _Model(sheet_metal=True)
    edge = _edge(model, (0, -20, 0))

    result = await _Harness(model).add_hem([[0, -20, 0]], length_mm=6)

    assert result.data["features"] == ["Hem1"]
    assert result.data["bend_count"] == 1
    assert edge.selected
    args = model.FeatureManager.calls[-1][1]
    assert args[:4] == (1, 0, False, pytest.approx(0.006))  # closed, inside
    assert args[6] == pytest.approx(0.002)  # the part's bend radius
    assert args[8].KFactor == 0.5


@pytest.mark.asyncio
async def test_rolled_hem_keeps_its_radius() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, -20, 0))

    await _Harness(model).add_hem(
        [[0, -20, 0]], "rolled", "outside", angle_deg=270, radius_mm=1.5
    )

    args = model.FeatureManager.calls[-1][1]
    assert args[:2] == (3, 1)  # rolled, outside
    assert args[5] == pytest.approx(math.radians(270))
    assert args[6] == pytest.approx(0.0015)


@pytest.mark.asyncio
async def test_hem_failures_and_guards() -> None:
    model = _Model(sheet_metal=True)
    model.builds = False
    _edge(model, (0, -20, 0))
    built_nothing = await _Harness(model).add_hem([[0, -20, 0]], length_mm=6)
    assert "or try position 'outside'" in built_nothing.error
    outside = await _Harness(model).add_hem(
        [[0, -20, 0]], position="outside", length_mm=6
    )
    assert "or try position 'inside'" in outside.error

    unselectable = _Model(sheet_metal=True)
    _edge(unselectable, (0, -20, 0), selectable=False)
    no_select = await _Harness(unselectable).add_hem([[0, -20, 0]], length_mm=6)
    assert "Could not select the hem edge" in no_select.error

    assert "hem_type" in (await _Harness(_Model()).add_hem([[0, 0, 0]], "x")).error
    assert (await _Harness().add_hem([[0, 0, 0]], length_mm=6)).error == (
        "No active model"
    )
    assert (
        "inset_end_mm must be 0 or more"
        in (
            await _Harness(_Model()).add_hem([[0, 0, 0]], length_mm=6, inset_end_mm=-1)
        ).error
    )


class _Splitter:
    """Stands in for HemWidthSplitter: the middle edge is 5 mm along."""

    calls: list[tuple] = []
    fails = False

    def __init__(self, adapter):
        self.model = adapter.currentModel

    def split(self, edge, inset_start, inset_end):
        _Splitter.calls.append((edge, inset_start, inset_end))
        sketch = _Feature(self.model, "Split Line1", "SplitLine")
        self.model.features.insert(-1, sketch)
        if _Splitter.fails:
            raise RuntimeError("SOLIDWORKS did not split the hem edge")
        return {
            "edge_mm": [[0, -20, -30], [0, -20, 30]],
            "hem_edge_mm": [[0, -20, -28], [0, -20, 27]],
            "middle_mm": [0, -20, 5],
        }


@pytest.mark.asyncio
async def test_inset_hem_splits_the_edge_and_hems_the_middle(monkeypatch) -> None:
    from solidworks_mcp.adapters.solidworks import sheet_metal_hems

    monkeypatch.setattr(sheet_metal_hems, "HemWidthSplitter", _Splitter)
    monkeypatch.setattr(_Splitter, "calls", [])
    model = _Model(sheet_metal=True)
    whole = _edge(model, (0, -20, 0))
    middle = _edge(model, (0, -20, 5))

    result = await _Harness(model).add_hem(
        [[0, -20, 0]], length_mm=6, inset_start_mm=2, inset_end_mm=3, miter_gap_mm=0.5
    )

    assert _Splitter.calls == [(whole, 2, 3)]
    assert middle.selected and not whole.selected
    assert result.data["width_route"] == "split_line"
    assert result.data["hem_edges_mm"] == [[[0, -20, -28], [0, -20, 27]]]
    assert (result.data["inset_start_mm"], result.data["inset_end_mm"]) == (2.0, 3.0)
    assert result.data["miter_gap_mm"] == 0.5
    args = model.FeatureManager.calls[-1][1]
    assert args[7] == pytest.approx(0.0005)  # DMiterGap


@pytest.mark.asyncio
async def test_full_edge_hem_says_so() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, -20, 0))

    result = await _Harness(model).add_hem([[0, -20, 0]], length_mm=6)

    assert result.data["width_route"] == "full_edge"
    assert result.data["miter_gap_mm"] == 0.0
    assert "hem_edges_mm" not in result.data
    assert model.FeatureManager.calls[-1][1][7] == 0.0


@pytest.mark.asyncio
async def test_failed_inset_hem_removes_its_split_lines(monkeypatch) -> None:
    from solidworks_mcp.adapters.solidworks import sheet_metal_hems

    monkeypatch.setattr(sheet_metal_hems, "HemWidthSplitter", _Splitter)
    monkeypatch.setattr(_Splitter, "fails", True)
    model = _Model(sheet_metal=True)
    _edge(model, (0, -20, 0))

    result = await _Harness(model).add_hem([[0, -20, 0]], length_mm=6, inset_start_mm=2)

    assert "did not split the hem edge" in result.error
    assert model.deleted_with_options[0] == ["Split Line1"]
    assert "Split Line1" not in [f.Name for f in model.features]


@pytest.mark.asyncio
async def test_failed_hem_clean_up_falls_back_to_edit_delete(monkeypatch) -> None:
    from solidworks_mcp.adapters.solidworks import sheet_metal_hems

    monkeypatch.setattr(sheet_metal_hems, "HemWidthSplitter", _Splitter)
    monkeypatch.setattr(_Splitter, "fails", True)
    model = _Model(sheet_metal=True)
    model.Extension.DeleteSelection2 = lambda _options: False
    _edge(model, (0, -20, 0))

    await _Harness(model).add_hem([[0, -20, 0]], length_mm=6, inset_end_mm=2)

    assert model.deleted == ["Split Line1"]


@pytest.mark.asyncio
async def test_unreadable_volume_is_none() -> None:
    model = _Model(sheet_metal=True)
    model.volume = "n/a"

    result = await _Harness(model).set_sheet_metal_flat(True)

    assert result.data["volume_mm3"] is None


# ---- add_miter_flange -------------------------------------------------------------


def _chain(model) -> None:
    """A two-edge chain; the profile starts at (50, 0, 0) mm, the first edge's end."""
    first = _edge(model, (25, 0, 0))
    first.ends = [_Vertex((0.0022, 0.0, 0.0)), _Vertex((0.05, 0.0, 0.0))]
    _edge(model, (0, 50, 0))


_PROFILE = [[50, 0, 0], [50, 15, 0]]


@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        ((_PROFILE, 0.5, "material_inside", None), None),
        (([[0, 0, 0]], 0.5, "material_inside", None), "two [x, y, z] points"),
        (([[0, 0], [0, 1]], 0.5, "material_inside", None), "two [x, y, z] points"),
        (([[1, 1, 1], [1, 1, 1]], 0.5, "material_inside", None), "must differ"),
        ((_PROFILE, -0.1, "material_inside", None), "gap_mm"),
        ((_PROFILE, 0.5, "nowhere", None), "position"),
        ((_PROFILE, 0.5, "material_inside", -1), "bend_radius_mm"),
    ],
)
def test_check_miter_flange_inputs(args, fragment) -> None:
    problem = sm.check_miter_flange_inputs(*args)
    assert problem is None if fragment is None else fragment in problem


def test_double_array_without_pywin32(monkeypatch) -> None:
    real_import = builtins.__import__

    def no_pywin32(name, *args, **kwargs):
        if name in ("pythoncom", "win32com.client"):
            raise ImportError(name)
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", no_pywin32)
    assert sm._double_array((1, 2.5)) == [1.0, 2.5]


def test_double_array_with_pywin32() -> None:
    pytest.importorskip("pythoncom")
    assert list(sm._double_array([0.05, 0, 0]).value) == [0.05, 0.0, 0.0]


@pytest.mark.asyncio
async def test_miter_flange_along_a_chain() -> None:
    model = _Model(sheet_metal=True)
    model.volume = 4.2385e-5
    _chain(model)

    result = await _Harness(model).add_miter_flange(
        [[25, 0, 0], [0, 50, 0]], _PROFILE, gap_mm=0.5, trim_side_bends=True
    )

    assert result.is_success, result.error
    assert result.data["features"] == ["Miter Flange1"]
    assert result.data["bend_count"] == 2
    plane_call = next(c for c in model.FeatureManager.calls if c[0] == "InsertRefPlane")
    assert plane_call[1] == (2, 0, 4, 0, 0, 0)  # perpendicular edge, coincident vertex
    start, end = model.SketchManager.lines[-1][:2], model.SketchManager.lines[-1][3:5]
    assert start == pytest.approx((0.05, 0.0)) and end == pytest.approx((0.05, 0.015))
    args = next(
        c for c in model.FeatureManager.calls if c[0] == "InsertSheetMetalMiterFlange"
    )[1]
    assert args[0] is True and args[2] == pytest.approx(0.0005)
    assert (args[9], args[10]) == (True, 1)  # trim side bends, material inside
    marks = [mark for _, mark in model.selection_log]
    assert ("Sketch3", 4) in model.selection_log
    assert marks.count(1) >= 2  # both chain edges, plus the vertex for the plane


@pytest.mark.asyncio
async def test_miter_flange_overrides_the_radius() -> None:
    model = _Model(sheet_metal=True)
    _chain(model)

    result = await _Harness(model).add_miter_flange(
        [[25, 0, 0]], _PROFILE, bend_radius_mm=2.0, position="bend_outside"
    )

    assert result.is_success, result.error
    args = model.FeatureManager.calls[-1][1]
    assert args[0] is False and args[1] == pytest.approx(0.002)
    assert args[2] == pytest.approx(0.0001)  # default 0.1 mm gap
    assert (args[9], args[10]) == (False, 3)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("change", "fragment"),
    [
        ("no_edge", "No edge passes through (9, 9, 9) mm"),
        ("not_at_end", "must start at an end of the first edge"),
        ("closed_edge", "must start at an end of the first edge"),
        ("no_plane", "could not make the profile plane"),
        ("no_plane_feature", "made no RefPlane feature"),
        ("no_line", "could not draw the miter flange profile"),
        ("no_build", "built no feature"),
    ],
)
async def test_miter_flange_failures(change, fragment) -> None:
    model = _Model(sheet_metal=True)
    _chain(model)
    points = [[9, 9, 9]] if change == "no_edge" else [[25, 0, 0]]
    profile = [[40, 0, 0], [40, 15, 0]] if change == "not_at_end" else _PROFILE
    model.plane_ok = change != "no_plane"
    model.plane_feature = change != "no_plane_feature"
    model.line_ok = change != "no_line"
    model.builds = change != "no_build"
    if change == "closed_edge":  # a full circle has no end vertices
        model.edges[(25, 0, 0)].ends = [None, None]

    result = await _Harness(model).add_miter_flange(points, profile)

    assert fragment in result.error


@pytest.mark.asyncio
async def test_a_failed_miter_flange_deletes_its_sketch_and_plane() -> None:
    model = _Model(sheet_metal=True)
    _chain(model)
    model.builds = False

    await _Harness(model).add_miter_flange([[25, 0, 0]], _PROFILE)

    assert model.deleted  # EditDelete ran on the selected sketch and plane
    assert ("Sketch3", 0) in model.selection_log
    assert ("Plane1", 0) in model.selection_log


@pytest.mark.asyncio
async def test_miter_flange_guards() -> None:
    assert (
        await _Harness().add_miter_flange([[0, 0, 0]], _PROFILE)
    ).error == "No active model"
    plain = await _Harness(_Model()).add_miter_flange([[0, 0, 0]], _PROFILE)
    assert "not sheet metal" in plain.error
    bad = await _Harness(_Model(sheet_metal=True)).add_miter_flange(
        [[0, 0, 0]], [[0, 0, 0]]
    )
    assert "profile_mm" in bad.error


# ---- tangent-bend length --------------------------------------------------------


@pytest.mark.parametrize(
    ("angle", "expected"),
    [(90, 15 + 2 + 1.2), (60, 15 + 3.2 * math.tan(math.radians(30)))],
)
def test_tangent_to_outer_sharp(angle, expected) -> None:
    assert sm.tangent_to_outer_sharp(15, angle, 2, 1.2) == pytest.approx(expected)


@pytest.mark.asyncio
async def test_edge_flange_tangent_bend_is_built_as_outer_virtual_sharp() -> None:
    model = _Model(sheet_metal=True)  # 2 mm thick, R2
    _edge(model, (0, 20, 0))

    result = await _Harness(model).add_edge_flange(
        [[0, 20, 0]], 15, length_reference="tangent_bend"
    )

    assert result.is_success, result.error
    args = model.FeatureManager.calls[-1][1]
    assert args[11] == 1  # outer virtual sharp
    assert args[6] == pytest.approx(0.019)  # 15 + r + t
    flange = model.FeatureByName("Edge-Flange1")
    assert flange.definition.OffsetDistance == pytest.approx(0.019)


@pytest.mark.asyncio
async def test_edge_flange_tangent_bend_uses_an_overridden_radius() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))

    await _Harness(model).add_edge_flange(
        [[0, 20, 0]], 15, length_reference="tangent_bend", bend_radius_mm=1.0
    )

    assert model.FeatureManager.calls[-1][1][6] == pytest.approx(0.018)


# ---- bend calculation ------------------------------------------------------------


@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        (("k_factor",), None),
        (("k_factor", 0.4), None),
        (("bend_allowance", None, 3.0), None),
        (("bend_deduction", None, None, -0.5), None),
        (("bend_table", None, None, None, "C:/t/metric.BTL"), None),
        (("guess",), "bend_calculation must be one of"),
        (("bend_deduction", 0.4, None, 3.5), "k_factor does not apply"),
        (("k_factor", 1.2), "k_factor must be between 0 and 1"),
        (("bend_allowance",), "needs bend_allowance_mm greater than 0"),
        (("bend_allowance", None, 0.0), "needs bend_allowance_mm greater than 0"),
        (("bend_deduction",), "bend_deduction needs bend_deduction_mm"),
        (("bend_table",), "bend_table needs bend_table_path"),
        (("bend_table", None, None, None, "t.csv"), "must be a .btl, .xls or .xlsx"),
    ],
)
def test_check_bend_calculation(args, fragment) -> None:
    problem = sm.check_bend_calculation(*args)
    assert problem is None if fragment is None else fragment in problem


@pytest.mark.parametrize(
    ("args", "fragment"),
    [
        ((None, None, None, None, "t.xlsx", "Gauge 10"), None),
        ((None, 3, None, None, "t.xlsx", "Gauge 10"), None),
        ((None, None, None, None, None, "Gauge 10"), "give both or neither"),
        ((2, None, None, None, "t.xlsx", "Gauge 10"), "Leave thickness_mm out"),
        ((None, 2, None, None), "required without a gauge"),
        ((2, None, None, None), "required without a gauge"),
        ((2, 2, None, None), None),
    ],
)
def test_check_base_flange_inputs_with_gauges(args, fragment) -> None:
    problem = sm.check_base_flange_inputs(*args)
    assert problem is None if fragment is None else fragment in problem


def test_bend_calculation_spec() -> None:
    assert sm.bend_calculation_spec("k_factor") == {"type": "k_factor", "k_factor": 0.5}
    assert sm.bend_calculation_spec("bend_deduction", None, None, 3.5) == {
        "type": "bend_deduction",
        "bend_deduction_mm": 3.5,
    }
    assert sm.bend_calculation_spec("bend_table", bend_table_path="a.btl") == {
        "type": "bend_table",
        "bend_table_path": "a.btl",
    }


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("kwargs", "field", "attribute", "raw", "expected"),
    [
        ({"bend_deduction_mm": 3.5}, "bend_deduction_mm", "BendDeduction", 0.0035, 3.5),
        ({"bend_allowance_mm": 3.0}, "bend_allowance_mm", "BendAllowance", 0.003, 3.0),
        (
            {"bend_table_path": "C:/t/metric.btl"},
            "bend_table_path",
            "BendTableFile",
            "C:/t/metric.btl",
            "C:/t/metric.btl",
        ),
    ],
)
async def test_base_flange_with_each_bend_calculation(
    kwargs, field, attribute, raw, expected
) -> None:
    model = _Model()
    kind = field.removesuffix("_mm").removesuffix("_path")

    result = await _Harness(model).create_base_flange(
        "Sketch1", 2, 2, bend_calculation=kind, **kwargs
    )

    assert result.is_success, result.error
    allowance = model.FeatureManager.calls[1][1].initialized[2]
    assert allowance.Type == sm.BEND_CALCULATIONS[kind]
    assert getattr(allowance, attribute) == pytest.approx(raw)
    params = result.data["parameters"]
    assert params["bend_allowance_type"] == kind
    assert params[field] == expected
    assert params["k_factor"] is None


@pytest.mark.asyncio
async def test_base_flange_that_keeps_another_calculation_is_an_error() -> None:
    model = _Model()
    model.keeps_calculation = False

    result = await _Harness(model).create_base_flange(
        "Sketch1", 2, 2, bend_calculation="bend_deduction", bend_deduction_mm=3.5
    )

    assert "kept the bend calculation 'k_factor' instead of 'bend_deduction'" in (
        result.error
    )


@pytest.mark.asyncio
async def test_base_flange_rejects_a_bad_calculation_before_building() -> None:
    model = _Model()

    result = await _Harness(model).create_base_flange(
        "Sketch1", 2, 2, bend_calculation="bend_deduction"
    )

    assert result.error == "bend_deduction needs bend_deduction_mm"
    assert model.FeatureManager.calls == []


def _gauge_model(**table) -> _Model:
    model = _Model()
    model.gauge = {"gauges": ("Gauge 10", "Gauge 14"), "radii": (0.002, 0.003), **table}
    return model


@pytest.mark.asyncio
async def test_base_flange_from_a_gauge_uses_the_table_k_factor() -> None:
    model = _gauge_model(k=0.42)

    result = await _Harness(model).create_base_flange(
        "Sketch1", gauge_table_path="C:/t/alu.xlsx", gauge="Gauge 14", bend_radius_mm=3
    )

    assert result.is_success, result.error
    data = model.FeatureManager.calls[-1][1]
    assert data.UseGaugeTable is True
    assert data.GaugeTablePath == "C:/t/alu.xlsx"
    assert data.ThicknessTableName == "Gauge 14"
    assert data.TableRadius == pytest.approx(0.003)
    assert not hasattr(data, "Thickness")
    assert data.initialized[2].KFactor == 0.42
    assert result.data["parameters"]["gauge"] == "Gauge 14"
    assert result.data["parameters"]["gauge_table_path"] == "C:/t/alu.xlsx"


@pytest.mark.asyncio
async def test_base_flange_from_a_gauge_without_a_table_k_factor() -> None:
    model = _gauge_model()  # TableKFactor -1, as in a bend-table gauge table

    result = await _Harness(model).create_base_flange(
        "Sketch1", gauge_table_path="t.xlsx", gauge="Gauge 10", k_factor=0.33
    )

    data = model.FeatureManager.calls[-1][1]
    assert data.initialized[2].KFactor == 0.33
    assert not hasattr(data, "TableRadius")
    default = await _Harness(_gauge_model()).create_base_flange(
        "Sketch1", gauge_table_path="t.xlsx", gauge="Gauge 10"
    )
    assert default.data["parameters"]["k_factor"] == 0.5
    assert result.is_success


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("table", "gauge", "radius", "fragment"),
    [
        ({"gauges": None}, "Gauge 10", None, "read no gauges from 't.xlsx'"),
        (
            {},
            "Gauge 99",
            None,
            "'Gauge 99' is not in the gauge table; it lists Gauge 10, Gauge 14",
        ),
        (
            {},
            "Gauge 10",
            5,
            "Gauge 10 has no 5 mm bend radius; the table lists 2, 3 mm",
        ),
    ],
)
async def test_base_flange_gauge_refusals(table, gauge, radius, fragment) -> None:
    model = _gauge_model(**table)

    result = await _Harness(model).create_base_flange(
        "Sketch1", bend_radius_mm=radius, gauge_table_path="t.xlsx", gauge=gauge
    )

    assert fragment in result.error
    assert not any(call[0] == "CreateFeature" for call in model.FeatureManager.calls)


@pytest.mark.asyncio
async def test_a_gauge_with_no_listed_radii_takes_any_radius() -> None:
    result = await _Harness(_gauge_model(radii=None)).create_base_flange(
        "Sketch1", bend_radius_mm=7, gauge_table_path="t.xlsx", gauge="Gauge 10"
    )

    assert result.is_success, result.error


@pytest.mark.asyncio
async def test_parameters_read_the_base_flange_allowance_and_gauge() -> None:
    model = _Model(sheet_metal=True)
    base = model.sm_data.base
    base.allowance = SimpleNamespace(Type=4, BendDeduction=0.0035)
    base.UseGaugeTable = True
    base.GaugeTablePath = "t.xlsx"
    base.ThicknessTableName = "Gauge 14"

    params = (await _Harness(model).get_sheet_metal_parameters()).data

    assert params["bend_allowance_type"] == "bend_deduction"
    assert params["bend_deduction_mm"] == 3.5
    assert params["gauge"] == "Gauge 14"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("raw_type", "attribute", "field"),
    [
        (4, "BendAllowance", "bend_deduction_mm"),
        (1, "BendTableFile", "bend_table_path"),
    ],
)
async def test_parameters_fall_back_to_the_sheet_metal_feature(
    raw_type, attribute, field
) -> None:
    model = _Model(sheet_metal=True)
    model.sm_data.BendAllowanceType = raw_type
    model.sm_data.BendAllowance = 0.0035
    model.sm_data.BendTableFile = "C:/t/old.btl"
    model.sm_data.allowance = SimpleNamespace()

    params = (await _Harness(model).get_sheet_metal_parameters()).data

    assert params[field] == (3.5 if raw_type == 4 else "C:/t/old.btl")


@pytest.mark.asyncio
async def test_parameters_unreadable_calculation_is_other() -> None:
    model = _Model(sheet_metal=True)
    model.sm_data.BendAllowanceType = None
    model.sm_data.allowance = None

    params = (await _Harness(model).get_sheet_metal_parameters()).data

    assert params["bend_allowance_type"] == "other"
    assert params["k_factor"] is None


@pytest.mark.asyncio
async def test_new_flanges_follow_the_part_calculation() -> None:
    model = _Model(sheet_metal=True)
    model.sm_data.base.allowance = SimpleNamespace(Type=4, BendDeduction=0.0035)
    _edge(model, (0, 20, 0))

    await _Harness(model).add_edge_flange([[0, 20, 0]], 15)

    allowance = model.FeatureManager.calls[-1][1][12]
    assert allowance.Type == 4
    assert allowance.BendDeduction == pytest.approx(0.0035)


@pytest.mark.asyncio
async def test_new_flanges_on_an_unknown_calculation_use_k_half() -> None:
    model = _Model(sheet_metal=True)
    model.sm_data.base.allowance = SimpleNamespace(Type=6)  # a gauge table's own
    _edge(model, (0, 20, 0))

    await _Harness(model).add_hem([[0, 20, 0]], length_mm=6)

    allowance = model.FeatureManager.calls[-1][1][8]
    assert (allowance.Type, allowance.KFactor) == (2, 0.5)


# ---- set_sheet_metal_bend_parameters ------------------------------------------------


@pytest.mark.asyncio
async def test_change_the_calculation_of_every_bend() -> None:
    model = _Model(sheet_metal=True, flat=True)
    _edge(model, (0, 20, 0))
    harness = _Harness(model)
    await harness.add_edge_flange([[0, 20, 0]], 15)
    await harness.set_sheet_metal_flat(True)

    result = await harness.set_sheet_metal_bend_parameters(
        "bend_deduction", None, None, 3.5
    )

    assert result.is_success, result.error
    assert result.data["bends_changed"] == 1
    assert result.data["folded_first"] is True
    assert result.data["parameters"]["bend_deduction_mm"] == 3.5
    bend = model.FeatureByName("Edge-Flange1").subs[0]
    assert bend.definition.allowance.Type == 4
    assert bend.definition.access == [None]  # the typed null (patched to None)
    assert model.sm_data.allowance.BendDeduction == pytest.approx(0.0035)


@pytest.mark.asyncio
async def test_change_refused_by_a_bend() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))
    harness = _Harness(model)
    await harness.add_edge_flange([[0, 20, 0]], 15)
    model.FeatureByName("Edge-Flange1").subs[0].modify_ok = False

    result = await harness.set_sheet_metal_bend_parameters("k_factor", 0.4)

    assert "did not accept the new bend calculation on OneBend" in result.error
    # The access is released, or SOLIDWORKS leaves the part rolled back.
    assert model.FeatureByName("Edge-Flange1").subs[0].definition.released == 1


@pytest.mark.asyncio
async def test_change_releases_the_selection_access_when_it_raises() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))
    harness = _Harness(model)
    await harness.add_edge_flange([[0, 20, 0]], 15)
    bend = model.FeatureByName("Edge-Flange1").subs[0]
    bend.definition.set_fails = True

    result = await harness.set_sheet_metal_bend_parameters("k_factor", 0.4)

    assert "blew up" in result.error
    assert bend.definition.released == 1


@pytest.mark.asyncio
async def test_change_keeps_the_access_a_successful_edit_consumed() -> None:
    model = _Model(sheet_metal=True)
    _edge(model, (0, 20, 0))
    harness = _Harness(model)
    await harness.add_edge_flange([[0, 20, 0]], 15)

    result = await harness.set_sheet_metal_bend_parameters("k_factor", 0.4)

    assert result.is_success, result.error
    assert model.FeatureByName("Edge-Flange1").subs[0].definition.released == 0


@pytest.mark.asyncio
async def test_change_guards() -> None:
    assert (await _Harness().set_sheet_metal_bend_parameters("k_factor")).error == (
        "No active model"
    )
    model = _Model(sheet_metal=True)
    bad = await _Harness(model).set_sheet_metal_bend_parameters("bend_table")
    assert bad.error == "bend_table needs bend_table_path"
    plain = await _Harness(_Model()).set_sheet_metal_bend_parameters("k_factor")
    assert "not sheet metal" in plain.error


@pytest.mark.asyncio
async def test_parameters_without_a_base_flange_read_the_sheet_metal_feature() -> None:
    model = _Model(sheet_metal=True)
    model.features = [f for f in model.features if f.type_name != "SMBaseFlange"]

    params = (await _Harness(model).get_sheet_metal_parameters()).data

    assert params["bend_allowance_type"] == "k_factor"
    assert params["k_factor"] == 0.5
    assert params["gauge"] is None
