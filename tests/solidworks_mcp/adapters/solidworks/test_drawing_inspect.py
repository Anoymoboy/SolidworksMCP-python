"""The drawing completeness check (``drawing_inspect``): the rules, and the COM side over fakes."""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import drawing_dimensions as dd
from solidworks_mcp.adapters.solidworks import drawing_inspect as di
from solidworks_mcp.adapters.solidworks import drawing_sheet as ds
from solidworks_mcp.adapters.solidworks import drawing_views as dv
from solidworks_mcp.adapters.solidworks import io

A3 = {"width_mm": 420.0, "height_mm": 297.0}


def _view(
    name: str,
    kind: str = "model",
    orientation: str | None = "*Front",
    box: Any = (90, 110, 210, 190),
) -> dict[str, Any]:
    return {
        "name": name,
        "type": kind,
        "orientation": orientation,
        "box": None if box is None else list(box),
    }


def _dim(
    view: str, value: float, name: str = "RD1@V", units: str | None = "mm"
) -> dict[str, Any]:
    return {"view": view, "name": name, "value": value, "units": units}


# ---- the rules ---------------------------------------------------------------------


def test_an_empty_sheet() -> None:
    found = di.findings([], [], A3, [], [])

    assert found == [
        {
            "code": "no_views",
            "message": "The sheet has no views: place one with create_drawing_view.",
        }
    ]


def test_views_without_dimensions() -> None:
    views = [
        _view("Front"),
        _view("Right", "projected", None),
        _view("Section View A-A", "section", None),
        _view("Iso", orientation="*Isometric"),
        _view("Detail View B (2 : 1)", "detail", None, None),
    ]

    found = di.findings(views, [_dim("Front", 60.0)], A3, [], [])

    assert [(f["code"], f["view"]) for f in found] == [
        ("view_without_dimensions", "Right"),
        ("view_without_dimensions", "Section View A-A"),
    ]
    assert found[0]["message"] == (
        "View 'Right' (projected) has no dimensions: add_dimension or auto_dimension_view."
    )


def test_views_off_the_sheet() -> None:
    views = [
        _view("Front", box=(-5, 10, 100, 100)),
        _view("Top", box=(10, 10, 425, 100)),
        _view("Edge", box=(-0.4, 0, 420.4, 297)),
    ]

    found = di.findings(views, [_dim(v["name"], 1) for v in views], A3, [], [])

    assert [f["view"] for f in found] == ["Front", "Top"]
    assert found[0]["message"].startswith(
        "View 'Front' runs off the 420 x 297 mm sheet (its geometry spans [-5, 10, 100, 100] mm)"
    )


def test_empty_title_fields() -> None:
    notes = [
        ('$PRP:"DrawnBy"', "  "),
        ('$PRPSHEET:"Description"', "Plate"),
        ('$PRP:"Revision"', ""),
    ]

    found = di.findings([_view("Front")], [_dim("Front", 1)], A3, notes, [])

    assert [f["field"] for f in found] == ["drawn_by", "revision"]
    assert (
        found[0]["message"]
        == "The title block's drawn_by is empty: update_title_block."
    )


def test_model_dimensions_shown_by_name_or_value() -> None:
    model = [
        {"name": "D1@Boss-Extrude1", "value": 10.0, "units": "mm"},
        {"name": "D1@Sketch1", "value": 60.0, "units": "mm"},
        {"name": "D2@Sketch1", "value": 40.0, "units": "mm"},
        {"name": "D3@Sketch1", "value": None, "units": "mm"},
    ]
    dims = [_dim("Front", 60.004), _dim("Front", 7.0, name="d2@sketch1")]

    found = di.findings([_view("Front")], dims, A3, [], model)

    assert [f["dimension"] for f in found] == ["D1@Boss-Extrude1", "D3@Sketch1"]
    assert (
        "The model's D1@Boss-Extrude1 (10.0 mm) appears in no view"
        in found[0]["message"]
    )


@pytest.mark.parametrize(
    ("model_units", "drawn_units", "shown"),
    [
        ("mm", "mm", True),
        ("deg", "deg", True),
        ("mm", "deg", False),  # a 30 degree angle does not show a 30 mm length
        ("deg", "mm", False),
        (None, "mm", False),  # nobody knows whether it is a length
        ("mm", None, False),
        (None, None, False),
    ],
)
def test_a_value_shows_only_a_dimension_in_the_same_units(
    model_units: str | None, drawn_units: str | None, shown: bool
) -> None:
    model = [{"name": "D1@Sketch1", "value": 30.0, "units": model_units}]
    drawn = [_dim("Front", 30.0, units=drawn_units)]

    found = di.findings([_view("Front")], drawn, A3, [], model)

    assert bool(found) is not shown
    assert di.report(found, {})["complete"] is shown
    # The same dimension, by name, needs no value.
    named = [_dim("Front", 30.0, name="D1@Sketch1", units=drawn_units)]
    assert di.findings([_view("Front")], named, A3, [], model) == []


def test_report() -> None:
    found = [{"code": "a"}, {"code": "b"}, {"code": "a"}]

    assert di.report(found, {"views": 1}) == {
        "complete": False,
        "findings": found,
        "by_code": {"a": 2, "b": 1},
        "checked": {"views": 1},
    }
    assert di.report([], {})["complete"] is True


# ---- COM side ----------------------------------------------------------------------


class _Display:
    def __init__(self, name: str, value: float) -> None:
        self.name, self.value = name, value


class _Feature:
    def __init__(self, displays: list[_Display], following: Any = None) -> None:
        self.displays, self.following = displays, following

    def GetFirstDisplayDimension(self) -> Any:  # noqa: N802
        return self.displays[0] if self.displays else None

    def GetNextDisplayDimension(self, display: Any) -> Any:  # noqa: N802
        i = self.displays.index(display)
        return self.displays[i + 1] if i + 1 < len(self.displays) else None

    def GetNextFeature(self) -> Any:  # noqa: N802
        return self.following


class _Doc:
    def __init__(self) -> None:
        sketch = _Feature([_Display("D1@Sketch1@plate.Part", 60.0)])
        revolve = _Feature([_Display("D1@Sketch1@plate.Part", 60.0), _Display("", 1.0)])
        self.first = _Feature(
            [_Display("D1@Boss-Extrude1@plate.Part", 10.0)], _Feature([], sketch)
        )
        sketch.following = revolve

    def FirstFeature(self) -> Any:  # noqa: N802
        return self.first


class _Attempting:
    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default


@pytest.fixture
def plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(
        dd,
        "read_dimension",
        lambda adapter, d: {"full_name": d.name or None, "value": d.value, "type": 2},
    )


def test_model_dimensions_walk_every_feature_once(plain: None) -> None:
    dims = di.model_dimensions(_Attempting(), _Doc())

    assert dims == [
        {"name": "D1@Boss-Extrude1", "value": 10.0, "units": "mm"},
        {"name": "D1@Sketch1", "value": 60.0, "units": "mm"},
    ]


class _RefView:
    def __init__(self, name: str, ref: Any) -> None:
        self.name = name
        self.ReferencedDocument = ref


class _Mixin(di.SolidWorksDrawingInspectMixin, _Attempting):
    def __init__(self) -> None:
        self.currentModel = object()

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def drawing(monkeypatch: pytest.MonkeyPatch, plain: None) -> _Mixin:
    doc = _Doc()
    views = {
        "Front": (
            _RefView("Front", doc),
            {
                "name": "Front",
                "type": "model",
                "orientation": "*Front",
                "outline_mm": [80, 100, 220, 200],
                "model": "plate.SLDPRT",
            },
        ),
        "Right": (
            _RefView("Right", doc),
            {
                "name": "Right",
                "type": "projected",
                "orientation": None,
                "outline_mm": [250, 100, 300, 200],
                "model": "plate.SLDPRT",
            },
        ),
        "Detail": (
            _RefView("Detail", None),
            {
                "name": "Detail",
                "type": "detail",
                "orientation": None,
                "outline_mm": [300, 0, 340, 40],
                "model": "plate.SLDPRT",
            },
        ),
        "Bare": (
            _RefView("Bare", None),
            {
                "name": "Bare",
                "type": "model",
                "orientation": "*Top",
                "outline_mm": None,
                "model": None,
            },
        ),
        "NoXform": (
            _RefView("NoXform", None),
            {
                "name": "NoXform",
                "type": "model",
                "orientation": "*Top",
                "outline_mm": [1, 1, 2, 2],
                "model": None,
            },
        ),
    }
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 3)
    monkeypatch.setattr(dv, "names", lambda adapter: list(views))
    monkeypatch.setattr(dv, "view", lambda adapter, name: views[name][0])
    monkeypatch.setattr(dv, "read", lambda adapter, found: views[found.name][1])

    def transform(adapter: Any, found: Any) -> list[float]:
        if found.name == "NoXform":
            raise RuntimeError("no transform")
        return [0.0] * 13

    monkeypatch.setattr(dv, "transform", transform)
    monkeypatch.setattr(
        dd,
        "geometry_box",
        lambda adapter, found, info, xform: (
            [b + 4 for b in info["outline_mm"][:2]]
            + [b - 4 for b in info["outline_mm"][2:]]
        ),
    )
    monkeypatch.setattr(
        dd,
        "view_dimensions",
        lambda adapter, found, name: (
            [_dim("Front", 60.0, "RD1@Front")] if name == "Front" else []
        ),
    )
    monkeypatch.setattr(
        ds,
        "read_sheet",
        lambda adapter: {"sheet": {"width_mm": 279.4, "height_mm": 215.9}},
    )
    monkeypatch.setattr(
        ds,
        "sheet_notes",
        lambda adapter: [('$PRP:"DrawnBy"', ""), ('$PRPSHEET:"Description"', "Plate")],
    )
    return _Mixin()


@pytest.mark.asyncio
async def test_validate_a_drawing(drawing: _Mixin) -> None:
    result = await drawing.validate_drawing_completeness()

    assert result.data["complete"] is False
    assert result.data["by_code"] == {
        "view_without_dimensions": 3,
        "view_off_sheet": 1,
        "empty_title_field": 1,
        "model_dimension_not_shown": 1,
    }
    assert [f.get("view") for f in result.data["findings"][:4]] == [
        "Right",
        "Right",
        "Bare",
        "NoXform",
    ]
    assert result.data["checked"] == {
        "views": 5,
        "dimensions": 1,
        "title_fields": 2,
        "model_dimensions": 2,
    }


@pytest.mark.asyncio
async def test_validate_needs_a_drawing(
    drawing: _Mixin, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)

    result = await drawing.validate_drawing_completeness()

    assert "requires an active drawing document" in (result.error or "")
