"""Electrical harnesses in the active assembly via SOLIDWORKS Routing."""

import math
import time
from functools import cache
from pathlib import Path
from typing import Any

from .com_utils import flag, run_clean
from .document_identity import active_document
from .features import _null_callout

UNSAVED = "To create a route, save the assembly first."
UNAVAILABLE = "SOLIDWORKS Routing is not running. In Tools > Add-Ins, tick SOLIDWORKS Routing and Start Up, then restart SolidWorks."


def validate_route(connector_path: str, points_mm: list[list[float]]) -> None:
    """Check the connector and finite coordinate triples before starting an edit."""
    path = Path(connector_path)
    if path.suffix.lower() not in {".sldprt", ".sldasm"}:
        raise ValueError("connector_path must end in .sldprt or .sldasm.")
    if not path.is_file():
        raise ValueError(f"connector_path does not exist: {path}")
    if (
        not isinstance(points_mm, list)
        or not points_mm
        or any(
            not isinstance(p, list)
            or len(p) != 3
            or any(type(x) not in (int, float) or not math.isfinite(x) for x in p)
            for p in points_mm
        )
    ):
        raise ValueError("points_mm must contain at least one finite [x, y, z] list.")


def route_points(
    stub: list[float], points: list[list[float]], relative: bool
) -> list[list[float]]:
    """Absolute waypoints in mm, each offset measured from the same stub."""
    return [
        [v + origin if relative else v for v, origin in zip(p, stub, strict=True)]
        for p in points
    ]


@cache
def _library(executable: str) -> Any:
    import pythoncom
    from win32com.client import gencache

    # GetExecutablePath gives the install folder on some installs, the .exe on others.
    path = Path(executable)
    folder = path.parent if path.suffix.lower() == ".exe" else path
    attr = pythoncom.LoadTypeLib(str(folder / "SWRoutingLib.tlb")).GetLibAttr()
    return gencache.EnsureModule(str(attr[0]), attr[1], attr[3], attr[4])


def _cast(obj: Any, cls: Any) -> Any:
    import pythoncom

    ole = getattr(obj, "_oleobj_", obj)
    return cls(ole.QueryInterface(cls.CLSID, pythoncom.IID_IDispatch))


def _manager(adapter, assembly):
    flag(adapter, assembly, "GetRouteManager")
    raw = assembly.GetRouteManager()
    if raw is None:
        raise RuntimeError(UNAVAILABLE)
    flag(adapter, adapter.swApp, "GetExecutablePath")
    lib = _library(adapter.swApp.GetExecutablePath())
    return lib, _cast(raw, lib.IRouteManager)


def _assembly(adapter):
    doc = active_document(adapter)
    flag(adapter, doc, "GetType", "GetPathName")
    if doc is None or doc.GetType() != 2:
        raise ValueError("Cable routing requires an active assembly.")
    return doc


def _sketch_lines(adapter):
    """Snapshot endpoints in metres. COM can return fresh wrappers on each read."""
    doc = adapter.swApp.ActiveDoc
    flag(adapter, doc, "GetActiveSketch2")
    sketch = doc.GetActiveSketch2()
    flag(adapter, sketch, "GetSketchSegments")
    segments = sketch.GetSketchSegments() if sketch is not None else None
    for line in segments or ():
        flag(adapter, line, "GetType")
        if line.GetType() == 0:
            flag(adapter, line, "GetStartPoint2", "GetEndPoint2")
            start, end = line.GetStartPoint2(), line.GetEndPoint2()
            yield (start.X, start.Y, start.Z), (end.X, end.Y, end.Z)


def _stub_end(adapter):
    line = next(_sketch_lines(adapter), None)
    if line is None:
        raise RuntimeError(
            "Cable routing could not find the connector stub line in the active sketch."
        )
    return max(line, key=lambda p: math.hypot(*p))


def _add_connector(adapter, assembly, manager, name):
    before = set(_sketch_lines(adapter))
    flag(adapter, assembly, "GetTitle")
    title = assembly.GetTitle()
    if title.lower().endswith(".sldasm"):
        title = Path(title).stem
    if not assembly.Extension.SelectByID2(
        f"{name}@{title}", "COMPONENT", 0, 0, 0, False, 0, _null_callout(), 0
    ):
        raise RuntimeError(f"Cable routing could not select end component {name!r}.")
    if not manager.AddToRoute():
        raise RuntimeError(f"Cable routing failed to add {name!r} with AddToRoute.")
    # Another RunCommand(-2) here would end route editing.
    for line in _sketch_lines(adapter):
        if line not in before:
            return [v * 1000 for v in line[1]]
    raise RuntimeError(f"Cable routing could not find a new stub line for {name!r}.")


def _segment(adapter, lib, electrical, segment_id):
    parts = electrical.GetSketchSegments(segment_id) or ()
    length = 0.0
    for part in parts:
        flag(adapter, part, "GetLength")
        length += part.GetLength()
    prop = _cast(electrical.GetRouteProperty(segment_id), lib.IRouteProperty)
    kind = prop.RouteType
    return {
        "id": segment_id,
        "sketch_segment_count": len(parts),
        "length_mm": length * 1000,
        "route_type": kind,
        "route_type_name": "electrical" if kind == 0 else "unknown",
        "bend_radius_mm": prop.BendRadius * 1000,
    }


def _mm(point):
    """Round away float noise such as 1.7e-15 mm."""
    return [round(v, 6) + 0.0 for v in point]


def _wire(wire):
    return {
        "user_name": wire.UserName,
        "cutting_length_mm": wire.GetCuttingLength() * 1000,
        "from_component_reference": wire.FromComponentReference,
        "from_pin_reference": wire.FromPinReference,
        "to_component_reference": wire.ToComponentReference,
        "to_pin_reference": wire.ToPinReference,
    }


def _routes(adapter, assembly, exclude=()):
    routes = []
    for component in assembly.GetComponents(True) or ():
        name = component.Name2
        if name in exclude:
            continue
        flag(adapter, component, "GetModelDoc2")
        sub = component.GetModelDoc2()
        flag(adapter, sub, "GetType")
        if sub is None or sub.GetType() != 2:
            continue
        flag(adapter, sub, "IsRouteAssembly", "GetPathName")
        if not sub.IsRouteAssembly():
            continue
        lib, manager = _manager(adapter, sub)
        ids = manager.GetAllRouteSegmentIDs() or ()
        raw = manager.GetElectricalRoute()
        if raw is None:
            # Piping and tubing routes have no electrical route object.
            routes.append(
                {
                    "component": name,
                    "path": sub.GetPathName(),
                    "electrical": False,
                    "segments": [{"id": i} for i in ids],
                    "length_mm": _sketch_length(adapter, sub) * 1000,
                    "wires": [],
                }
            )
            continue
        electrical = _cast(raw, lib.IElectricalRoute)
        segments = [_segment(adapter, lib, electrical, i) for i in ids]
        routes.append(
            {
                "component": name,
                "path": sub.GetPathName(),
                "electrical": True,
                "segments": segments,
                "length_mm": sum(seg["length_mm"] for seg in segments),
                "wires": [
                    _wire(_cast(w, lib.IWire)) for w in electrical.GetWires() or ()
                ],
            }
        )
    return routes


def _sketch_length(adapter, sub):
    """Length of the route's 3D sketch, the route centreline, in metres."""
    flag(adapter, sub, "FirstFeature")
    feature = sub.FirstFeature()
    while feature is not None:
        flag(adapter, feature, "GetTypeName2", "GetSpecificFeature2", "GetNextFeature")
        if feature.GetTypeName2() == "3DProfileFeature":
            sketch = feature.GetSpecificFeature2()
            flag(adapter, sketch, "GetSketchSegments")
            total = 0.0
            for segment in sketch.GetSketchSegments() or ():
                flag(adapter, segment, "GetLength")
                if not segment.ConstructionGeometry:
                    total += segment.GetLength()
            return total
        feature = feature.GetNextFeature()
    return 0.0


class SolidWorksRoutingMixin:
    """Keep the application late-bound and bind only Routing interfaces early."""

    async def list_routes(self) -> Any:
        """Read the active assembly's top-level harnesses."""
        return run_clean(
            self, "list_routes", lambda: {"routes": _routes(self, _assembly(self))}
        )

    async def create_route(
        self,
        connector_path: str,
        points_mm: list[list[float]],
        configuration: str = "",
        relative_to_stub: bool = True,
        end_component: str | None = None,
    ) -> Any:
        """Create connected legs and measure the new harness after leaving route edit."""

        def create():
            assembly = _assembly(self)
            if not assembly.GetPathName():
                raise ValueError(UNSAVED)
            validate_route(connector_path, points_mm)
            _, manager = _manager(self, assembly)
            before = {c.Name2 for c in assembly.GetComponents(True) or ()}
            if end_component is not None and end_component not in before:
                raise ValueError(f"Unknown top-level end_component: {end_component!r}.")
            if not manager.StartRoute(connector_path, configuration):
                raise RuntimeError(
                    "Cable routing failed to start the route with this connector."
                )
            try:
                for panel in ("Route Properties", "Auto Route"):
                    if not self.swApp.RunCommand(-2, ""):
                        raise RuntimeError(f"Cable routing could not accept {panel}.")
                    time.sleep(1)
                previous = _stub_end(self)
                stub = [v * 1000 for v in previous]
                points = route_points(stub, points_mm, relative_to_stub)
                targets = points.copy()
                end_stub = None
                if end_component is not None:
                    end_stub = _add_connector(self, assembly, manager, end_component)
                    targets.append(end_stub)
                for point in targets:
                    end = [v / 1000 for v in point]
                    if manager.CreateRouteLine(*previous, *end) is False:
                        raise RuntimeError(
                            "Cable routing could not create a route line."
                        )
                    previous = end
            finally:
                try:
                    manager.ExitRoute()
                finally:
                    top = self.swApp.ActiveDoc
                    flag(self, top, "EditAssembly")
                    top.EditAssembly()
            new = _routes(self, top, before)
            if len(new) != 1 or not new[0]["segments"]:
                raise RuntimeError(
                    "Cable routing could not verify a new harness with route segments."
                )
            route = new[0]
            if not route["electrical"]:
                raise RuntimeError(
                    f"create_route builds electrical harnesses only: {connector_path} "
                    "started a piping or tubing route, and SolidWorks does not build "
                    "pipe along the added lines. Delete the new route sub-assembly "
                    f"{route['component']}."
                )
            return {
                "component": route["component"],
                "connector_path": connector_path,
                "stub_end_mm": _mm(stub),
                "end_component": end_component,
                "end_stub_mm": _mm(end_stub) if end_stub is not None else None,
                "points_mm": [_mm(p) for p in points],
                "segment_count": len(route["segments"]),
                "length_mm": route["length_mm"],
            }

        return run_clean(self, "create_route", create)
