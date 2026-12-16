"""Routing type library, assembly traversal and edit recovery over fake COM."""

import sys
from types import SimpleNamespace as NS
from unittest.mock import Mock, call

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import routing as rt


def test_binding(monkeypatch, tmp_path):
    load = Mock()
    load.return_value.GetLibAttr.return_value = ("guid", 0, 1, 3, 4)
    ensure = Mock()
    monkeypatch.setitem(
        sys.modules, "pythoncom", NS(LoadTypeLib=load, IID_IDispatch="dispatch")
    )
    monkeypatch.setitem(
        sys.modules, "win32com.client", NS(gencache=NS(EnsureModule=ensure))
    )
    exe = str(tmp_path / "SLDWORKS.exe")
    assert rt._library(exe) is rt._library(exe)
    rt._library.cache_clear()
    load.assert_called_once_with(str(tmp_path / "SWRoutingLib.tlb"))
    rt._library(str(tmp_path))
    rt._library.cache_clear()
    load.assert_called_with(str(tmp_path / "SWRoutingLib.tlb"))
    ensure.assert_called_with("guid", 0, 3, 4)
    cls = Mock(CLSID="iid")
    raw = NS(QueryInterface=Mock(return_value="typed"))
    for obj in (raw, NS(_oleobj_=raw)):
        assert rt._cast(obj, cls) is cls.return_value
    raw.QueryInterface.assert_called_with("iid", "dispatch")
    cls.assert_called_with("typed")


class Adapter(rt.SolidWorksRoutingMixin):
    def _handle_com_operation(self, name, fn):
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except (ValueError, RuntimeError) as exc:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )

    def _attempt(self, fn, default=None):
        return fn()


@pytest.fixture
def rig(monkeypatch, tmp_path):
    monkeypatch.setattr(
        rt,
        "_library",
        lambda exe: NS(IRouteManager=1, IElectricalRoute=2, IRouteProperty=3, IWire=4),
    )
    monkeypatch.setattr(rt, "_cast", lambda obj, cls: obj)
    monkeypatch.setattr(rt, "time", NS(sleep=Mock()))
    path = tmp_path / "plug.SLDPRT"
    path.touch()
    adapter = Adapter()
    rm = Mock()
    rm.StartRoute.return_value = True
    rm.GetAllRouteSegmentIDs.return_value = (7,)
    er = rm.GetElectricalRoute.return_value
    er.GetWires.return_value = None
    er.GetSketchSegments.return_value = (
        NS(GetLength=lambda: 0.1),
        NS(GetLength=lambda: 0.05571),
    )
    er.GetRouteProperty.return_value = NS(RouteType=0, BendRadius=0.005)
    sub = NS(
        GetType=lambda: 2,
        GetPathName=lambda: "h.sldasm",
        IsRouteAssembly=lambda: True,
        GetRouteManager=lambda: rm,
    )
    harness = NS(Name2="H-1", GetModelDoc2=lambda: sub)
    top = Mock()
    top.GetType.return_value = 2
    top.GetTitle.return_value = "parent.1.SLDASM"
    top.GetPathName.return_value = "parent.sldasm"
    top.GetRouteManager.return_value = rm
    components = [
        NS(Name2="missing", GetModelDoc2=lambda: None),
        NS(Name2="part", GetModelDoc2=lambda: NS(GetType=lambda: 1)),
        NS(
            Name2="other",
            GetModelDoc2=lambda: NS(GetType=lambda: 2, IsRouteAssembly=lambda: False),
        ),
    ]
    top.GetComponents.return_value = components
    line = NS(
        GetType=lambda: 0,
        GetStartPoint2=lambda: NS(X=0, Y=0, Z=-0.03371),
        GetEndPoint2=lambda: NS(X=0, Y=0, Z=-0.02371),
    )
    sketch = NS(GetSketchSegments=lambda: (NS(GetType=lambda: 1), line))
    edit = Mock()
    edit.GetActiveSketch2.return_value = sketch
    app = NS(
        ActiveDoc=top,
        GetExecutablePath=lambda: "app",
        RunCommand=Mock(return_value=True),
    )
    adapter.swApp = app

    def start(*args):
        app.ActiveDoc = edit
        return True

    def finish():
        app.ActiveDoc = top
        components.insert(0, harness)

    rm.StartRoute.side_effect = start
    rm.ExitRoute.side_effect = finish
    return NS(
        adapter=adapter,
        top=top,
        edit=edit,
        app=app,
        rm=rm,
        er=er,
        path=str(path),
        components=components,
        harness=harness,
    )


@pytest.mark.asyncio
async def test_route(rig):
    r = rig
    assert (await r.adapter.list_routes()).data == {"routes": []}
    made = await r.adapter.create_route(r.path, [[100, 0, 0], [100, 50, 0]], "A")
    r.rm.StartRoute.assert_called_once_with(r.path, "A")
    assert r.app.RunCommand.call_args_list == [call(-2, "")] * 2
    assert rt.time.sleep.call_args_list == [call(1)] * 2
    assert r.rm.CreateRouteLine.call_args_list == [
        call(0, 0, -0.03371, 0.1, 0, -0.03371),
        call(0.1, 0, -0.03371, 0.1, 0.05, -0.03371),
    ]
    assert made.data == {
        "component": "H-1",
        "end_component": None,
        "end_stub_mm": None,
        "connector_path": r.path,
        "stub_end_mm": [0, 0, pytest.approx(-33.71)],
        "points_mm": [
            [100, 0, pytest.approx(-33.71)],
            [100, 50, pytest.approx(-33.71)],
        ],
        "segment_count": 1,
        "length_mm": pytest.approx(155.71),
    }
    r.top.EditAssembly.assert_called_once()
    r.top.GetComponents.assert_called_with(True)
    route = (await r.adapter.list_routes()).data["routes"][0]
    assert route["wires"] == []
    assert route["segments"] == [
        {
            "id": 7,
            "route_type": 0,
            "route_type_name": "electrical",
            "bend_radius_mm": 5,
            "length_mm": pytest.approx(155.71),
            "sketch_segment_count": 2,
        }
    ]


@pytest.mark.asyncio
async def test_wire_and_empty_arrays(rig):
    r = rig
    r.components.append(r.harness)
    r.rm.GetAllRouteSegmentIDs.return_value = None
    r.er.GetWires.return_value = (
        NS(
            UserName="signal",
            GetCuttingLength=lambda: 0.2,
            FromComponentReference="a",
            FromPinReference="1",
            ToComponentReference="b",
            ToPinReference="2",
        ),
    )
    route = (await r.adapter.list_routes()).data["routes"][0]
    assert route["segments"] == [] and route["length_mm"] == 0
    assert route["wires"] == [
        {
            "user_name": "signal",
            "cutting_length_mm": 200,
            "from_component_reference": "a",
            "from_pin_reference": "1",
            "to_component_reference": "b",
            "to_pin_reference": "2",
        }
    ]
    r.rm.GetAllRouteSegmentIDs.return_value = (1, 2)
    r.er.GetRouteProperty.return_value.RouteType = 8
    route = (await r.adapter.list_routes()).data["routes"][0]
    assert route["length_mm"] == pytest.approx(311.42)
    assert route["segments"][1]["route_type_name"] == "unknown"


@pytest.mark.asyncio
async def test_preconditions(rig):
    r = rig
    r.top.GetType.return_value = 1
    assert "assembly" in (await r.adapter.list_routes()).error
    r.top.GetType.return_value = 2
    r.top.GetPathName.return_value = ""
    assert (
        "save the assembly first"
        in (await r.adapter.create_route(r.path, [[1, 2, 3]])).error
    )
    r.top.GetPathName.return_value = "saved"
    r.top.GetRouteManager.return_value = None
    assert (await r.adapter.create_route(r.path, [[1, 2, 3]])).error == rt.UNAVAILABLE
    r.top.GetRouteManager.return_value = r.rm
    r.rm.StartRoute.side_effect = None
    r.rm.StartRoute.return_value = False
    assert (
        "failed to start" in (await r.adapter.create_route(r.path, [[1, 2, 3]])).error
    )
    r.rm.ExitRoute.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error", ["Auto Route", "stub line", "route line", "verify", "exit failed"]
)
async def test_cleanup(rig, error):
    r = rig
    if error == "Auto Route":
        r.app.RunCommand.side_effect = [True, False]
    elif error == "stub line":
        r.edit.GetActiveSketch2.return_value = None
    elif error == "route line":
        r.rm.CreateRouteLine.return_value = False
    elif error == "verify":
        r.rm.GetAllRouteSegmentIDs.return_value = None
    else:
        r.rm.ExitRoute.side_effect = RuntimeError(error)
    result = await r.adapter.create_route(r.path, [[1, 2, 3]], relative_to_stub=False)
    assert error in result.error
    r.rm.ExitRoute.assert_called_once()
    r.app.ActiveDoc.EditAssembly.assert_called_once()


@pytest.mark.asyncio
async def test_end_connector(rig, monkeypatch):
    r = rig
    callout = object()
    monkeypatch.setattr(rt, "_null_callout", lambda: callout)
    sketch = r.edit.GetActiveSketch2.return_value
    original = sketch.GetSketchSegments()
    # The free end is closer to the origin than the face.
    new = NS(
        GetType=lambda: 0,
        GetStartPoint2=lambda: NS(X=0.21, Y=0.05, Z=0),
        GetEndPoint2=lambda: NS(X=0.2, Y=0.05, Z=1e-18),
    )

    def add_connector():
        sketch.GetSketchSegments = lambda: (new, *original)
        return True

    r.rm.AddToRoute.side_effect = add_connector
    result = await r.adapter.create_route(
        r.path, [[100, 50, 0]], relative_to_stub=False, end_component="part"
    )
    assert result.is_success, result.error
    r.top.Extension.SelectByID2.assert_called_once_with(
        "part@parent.1", "COMPONENT", 0, 0, 0, False, 0, callout, 0
    )
    r.rm.AddToRoute.assert_called_once_with()
    assert r.app.RunCommand.call_args_list == [call(-2, "")] * 2
    assert r.rm.CreateRouteLine.call_args_list == [
        call(0, 0, -0.03371, 0.1, 0.05, 0),
        call(0.1, 0.05, 0, 0.2, 0.05, pytest.approx(1e-18)),
    ]
    assert result.data["end_component"] == "part"
    assert result.data["end_stub_mm"] == [200, 50, 0]
    assert result.data["points_mm"] == [[100, 50, 0]]


@pytest.mark.asyncio
async def test_missing_connector(rig):
    result = await rig.adapter.create_route(
        rig.path, [[1, 2, 3]], end_component="absent-1"
    )
    assert "absent-1" in result.error
    rig.rm.StartRoute.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "error", ["select end component", "AddToRoute", "new stub line"]
)
async def test_end_connector_cleanup(rig, error):
    rig.top.GetTitle.return_value = "parent"
    rig.top.Extension.SelectByID2.return_value = error != "select end component"
    rig.rm.AddToRoute.return_value = error != "AddToRoute"
    result = await rig.adapter.create_route(rig.path, [[1, 2, 3]], end_component="part")
    assert error in result.error
    rig.rm.CreateRouteLine.assert_not_called()
    rig.rm.ExitRoute.assert_called_once()
    rig.top.EditAssembly.assert_called_once()


def _features(*items):
    """A FirstFeature/GetNextFeature chain of (type name, sketch) pairs."""
    nodes = [None]
    for kind, sketch in reversed(items):
        nxt = nodes[0]
        nodes.insert(
            0,
            NS(
                GetTypeName2=lambda k=kind: k,
                GetSpecificFeature2=lambda s=sketch: s,
                GetNextFeature=lambda n=nxt: n,
            ),
        )
    return lambda: nodes[0]


@pytest.mark.asyncio
async def test_pipe_route_reads_the_route_sketch(rig):
    r = rig
    r.components.append(r.harness)
    r.rm.GetElectricalRoute.return_value = None
    sub = r.harness.GetModelDoc2()
    sketch = NS(
        GetSketchSegments=lambda: (
            NS(ConstructionGeometry=False, GetLength=lambda: 0.4),
            NS(ConstructionGeometry=True, GetLength=lambda: 9.0),
            NS(ConstructionGeometry=False, GetLength=lambda: 0.1),
        )
    )
    sub.FirstFeature = _features(("RefPlane", None), ("3DProfileFeature", sketch))
    route = (await r.adapter.list_routes()).data["routes"][0]
    assert route["electrical"] is False
    assert route["segments"] == [{"id": 7}]
    assert route["length_mm"] == pytest.approx(500)
    assert route["wires"] == []
    sub.FirstFeature = _features(("RefPlane", None))
    route = (await r.adapter.list_routes()).data["routes"][0]
    assert route["length_mm"] == 0


@pytest.mark.asyncio
async def test_create_route_refuses_a_pipe_route(rig):
    r = rig
    r.rm.GetElectricalRoute.return_value = None
    r.harness.GetModelDoc2().FirstFeature = _features()
    result = await r.adapter.create_route(r.path, [[1, 2, 3]])
    assert "electrical harnesses only" in result.error
    assert "H-1" in result.error
    r.rm.ExitRoute.assert_called_once()
