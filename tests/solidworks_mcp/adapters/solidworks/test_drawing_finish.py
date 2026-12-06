"""Surface finish symbols (``drawing_finish``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #72): the symbol is
made with the edge selected and read back through ``ISFSymbol`` (``GetSymbol``
and ``GetText`` by field index).
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_finish as df
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io

# ---- pure helpers ------------------------------------------------------------------


def test_finish_request() -> None:
    assert df.finish_request(3.2) == {
        "machining": "required",
        "code": 1,
        "texts": {"roughness": "3.2"},
    }
    full = df.finish_request(3.2, 1.6, " Prohibited ", " Milled ", 0.5, "")
    assert full["code"] == 2 and full["texts"] == {
        "roughness": "3.2",
        "roughness_min": "1.6",
        "method": "Milled",
        "allowance": "0.5",
    }
    for bad in (0, -1, True, "3.2"):
        with pytest.raises(ValueError, match="roughness must be a positive"):
            df.finish_request(bad)
    with pytest.raises(ValueError, match="must not be above roughness"):
        df.finish_request(1.6, 3.2)
    with pytest.raises(ValueError, match="machining must be one of"):
        df.finish_request(3.2, machining="maybe")
    with pytest.raises(ValueError, match="method must be text"):
        df.finish_request(3.2, method=True)


def test_describe() -> None:
    assert df.describe("V1", 1, {5: "3.2", 2: " Milled ", 1: ""}, (1,)) == {
        "view": "V1",
        "machining": "required",
        "allowance": None,
        "method": "Milled",
        "sampling_length": None,
        "roughness": "3.2",
        "roughness_min": None,
        "attached": True,
    }
    assert df.describe("V1", 9, {}, None)["machining"] == "type 9"


# ---- fake COM ----------------------------------------------------------------------


class _Ann:
    def __init__(self, kind: int, attached: Any = (1,)) -> None:
        self.kind, self.attached = kind, attached

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetAttachedEntityTypes(self) -> Any:  # noqa: N802
        return self.attached


class _Symbol:
    def __init__(self, code: int, texts: dict[int, str], ann: _Ann) -> None:
        self.code, self.texts, self.ann = code, texts, ann

    def GetSymbol(self) -> int:  # noqa: N802
        return self.code

    def GetText(self, i: int) -> str:  # noqa: N802
        return self.texts.get(i, "")

    def GetAnnotation(self) -> Any:  # noqa: N802
        return self.ann


class _View:
    def __init__(self) -> None:
        self.anns: list[_Ann] = [_Ann(4)]

    def GetAnnotations(self) -> Any:  # noqa: N802
        return list(self.anns)


class _Ext:
    def __init__(self, doc: _Doc) -> None:
        self.doc = doc

    def InsertSurfaceFinishSymbol3(
        self,
        code,
        leader,
        x,
        y,
        z,
        lay,
        arrow,
        allow,
        other,
        method,
        sample,
        rmax,
        rmin,
        spacing,
    ):  # noqa: N802, ANN001, ANN201, E501
        self.doc.calls.append(
            (
                code,
                round(x * 1000, 3),
                round(y * 1000, 3),
                allow,
                method,
                sample,
                rmax,
                rmin,
            )
        )
        if self.doc.refuse:
            return None
        ann = _Ann(7, None if self.doc.loose else (1,))
        self.doc.view.anns.append(ann)
        return _Symbol(code, {1: allow, 2: method, 3: sample, 5: rmax, 6: rmin}, ann)


class _Doc:
    def __init__(self) -> None:
        self.view = _View()
        self.calls: list[Any] = []
        self.refuse = False
        self.loose = False
        self.Extension = _Ext(self)

    def ClearSelection2(self, all_: bool) -> None:  # noqa: N802
        pass


class _Mixin(df.SolidWorksDrawingFinishMixin):
    def __init__(self) -> None:
        self.currentModel = _Doc()

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )

    def _view_frame(self, name: str) -> dict[str, Any]:
        if name != "Drawing View1":
            raise LookupError(f"No view named {name!r} on the sheet")
        return {"view": self.currentModel.view, "info": {"name": name}}

    def _select_points(self, frame: dict[str, Any], points: Any) -> Any:
        if points[0] == [5.0, 5.0, 10.0]:
            raise LookupError("The point [5.0, 5.0, 10.0] mm is on no edge in view")
        return [[120.0, 170.0]], ["edge"]


@pytest.fixture
def drawing(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    monkeypatch.setattr(dv, "_model", lambda adapter: adapter.currentModel)
    return _Mixin()


@pytest.mark.asyncio
async def test_a_symbol_on_an_edge(drawing: _Mixin) -> None:
    doc = drawing.currentModel

    first = await drawing.add_surface_finish(
        "Drawing View1", [30, 40, 10], 3.2, 1.6, "required", "Milled", "0.5", "2.5"
    )
    second = await drawing.add_surface_finish(
        "Drawing View1", [0, 20, 10], 6.3, machining="any"
    )

    assert first.data == {
        "view": "Drawing View1",
        "machining": "required",
        "allowance": "0.5",
        "method": "Milled",
        "sampling_length": "2.5",
        "roughness": "3.2",
        "roughness_min": "1.6",
        "attached": True,
        "surface_finish_count": 1,
    }
    assert doc.calls[0] == (1, 120.0, 185.0, "0.5", "Milled", "2.5", "3.2", "1.6")
    assert (
        second.data["machining"] == "any" and second.data["surface_finish_count"] == 2
    )


@pytest.mark.asyncio
async def test_refusals(drawing: _Mixin) -> None:
    doc = drawing.currentModel

    bad = await drawing.add_surface_finish("Drawing View1", [1, 2], 3.2)
    rough = await drawing.add_surface_finish("Drawing View1", [1, 2, 3], 0)
    unknown = await drawing.add_surface_finish("Nope", [1, 2, 3], 3.2)
    off_edge = await drawing.add_surface_finish("Drawing View1", [5, 5, 10], 3.2)
    doc.refuse = True
    refused = await drawing.add_surface_finish("Drawing View1", [30, 40, 10], 3.2)
    doc.refuse, doc.loose = False, True
    loose = await drawing.add_surface_finish("Drawing View1", [30, 40, 10], 3.2)

    assert "edge_point_mm must be a model point" in (bad.error or "")
    assert "roughness must be a positive" in (rough.error or "")
    assert "No view named 'Nope'" in (unknown.error or "")
    assert "is on no edge" in (off_edge.error or "")
    assert "did not add the surface finish symbol" in (refused.error or "")
    assert "did not attach it to the edge" in (loose.error or "")


def test_a_symbol_without_its_annotation(drawing: _Mixin) -> None:
    symbol = _Symbol(0, {5: "6.3"}, None)  # type: ignore[arg-type]

    assert df.read_symbol(drawing, symbol, "V1")["attached"] is False
