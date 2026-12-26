"""Drawing tools for SolidWorks MCP Server.

Provides tools for creating drawing views, adding dimensions, annotations, and managing
technical drawings in SolidWorks.
"""

from typing import Any

from fastmcp import FastMCP
from pydantic import Field, model_validator

from ..adapters.base import AdapterResult, SolidWorksAdapter
from ..adapters.solidworks import drawing_annotations as _da
from ..adapters.solidworks import drawing_balloons as _db
from ..adapters.solidworks import drawing_breaks as _dbk
from ..adapters.solidworks import drawing_dimensions as _dd
from ..adapters.solidworks import drawing_finish as _df
from ..adapters.solidworks import drawing_layout as _dl
from ..adapters.solidworks import drawing_revisions as _dr
from ..adapters.solidworks import drawing_sheet as _ds
from ..adapters.solidworks import drawing_symbols as _dsy
from ..adapters.solidworks import drawing_tables as _dtb
from ..adapters.solidworks import drawing_views as _dv
from .input_compat import CompatInput
from .tool_boundary import (
    UnsupportedOperationError,
    normalize_input,
    require_capability,
    require_success,
    with_tool_boundary,
)

# Input schemas using Python 3.14 built-in types


class CreateDrawingViewInput(CompatInput):
    """Input schema for creating drawing views.

    Attributes:
        model_path (str): The model path value.
        orientation (str): The orientation value.
        position_x (float): The position x value.
        position_y (float): The position y value.
        scale (str | float | None): The view's own scale.
        view_type (str): The view type value.
    """

    adapter_extras = frozenset({"position"})

    model_path: str = Field(description="Path to the SolidWorks model file")
    view_type: str = Field(
        description="Type of view (orthographic, isometric, section, detail)"
    )
    position_x: float = Field(default=100.0, description="X position in drawing (mm)")
    position_y: float = Field(default=200.0, description="Y position in drawing (mm)")
    scale: str | float | None = Field(
        default=None,
        description="The view's own scale, '1:2' or 0.5; the sheet's when omitted",
    )
    orientation: str | None = Field(
        default=None,
        description="View orientation (front, top, right, isometric, ...); "
        "left out, view_type is used when it names one (e.g. 'isometric'), "
        "else front",
    )


class AddDimensionInput(CompatInput):
    """Input schema for a dimension on view geometry picked by model points.

    Attributes:
        view (str): The view to dimension in.
        kind (str): The kind of dimension.
        points_mm (list[list[float]]): Model points on the edges or vertices.
        arc_condition (str | list[str] | None): One setting or one per end.
        offset_mm (float): How far the text sits from the geometry.
    """

    view: str = Field(description="The view, e.g. 'Drawing View1'")
    kind: str = Field(
        description="'horizontal', 'vertical' or 'aligned' (a distance between "
        "two points), 'diameter' or 'radius' (one point on a circle or arc), "
        "'angle' (one point on each of two edges)"
    )
    points_mm: list[list[float]] = Field(
        description="Model points [x, y, z] in mm on the edges or vertices to "
        "dimension (list_edges reports them), e.g. [[0, 20, 10], [60, 20, 10]]"
    )
    arc_condition: str | list[str] | None = Field(
        default=None,
        description="Linear distances only. Use center (default), min or max for all arcs, or two settings in endpoint order. Use center for a straight edge.",
    )
    offset_mm: float = Field(
        default=10.0,
        gt=0,
        description="How far the text sits from the geometry, in sheet mm",
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.kind = _dv.choice(self.kind, _dd.KINDS, "kind")
        self.points_mm = _dd.points_for(self.kind, self.points_mm)
        _dd.arc_settings(self.kind, self.arc_condition)


class AutoDimensionViewInput(CompatInput):
    """Input schema for auto-dimensioning one view.

    Attributes:
        view (str): The view to dimension.
        scheme (str): The dimensioning scheme.
    """

    view: str = Field(description="The view, e.g. 'Drawing View1'")
    scheme: str = Field(
        default="baseline",
        description="'baseline' (from one edge), 'chain' (end to end) or 'ordinate'",
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.scheme = _dv.choice(self.scheme, tuple(_dd.SCHEMES), "scheme")


class AddHoleCalloutInput(CompatInput):
    """Input schema for a hole callout.

    Attributes:
        view (str): The view the hole shows in.
        point_mm (list[float]): A model point on the hole's edge.
        offset_mm (float): How far the callout sits from the hole.
    """

    view: str = Field(description="The view, e.g. 'Drawing View1'")
    point_mm: list[float] = Field(
        description="A model point [x, y, z] in mm on the hole's edge in that view, "
        "e.g. the centre plus the radius along x",
        json_schema_extra={"items": {"type": "number"}},
    )
    offset_mm: float = Field(
        default=10.0, gt=0, description="How far the callout sits, in sheet mm"
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.point_mm = _dv.point_mm(self.point_mm, "point_mm")


class AddNoteInput(CompatInput):
    """Input schema for adding notes/annotations.

    Attributes:
        font_size (float | None): The font size value.
        position_x (float): The position x value.
        position_y (float): The position y value.
        text (str): The text value.
    """

    adapter_extras = frozenset({"position"})

    text: str = Field(description="Note text content")
    position_x: float = Field(description="X position for note")
    position_y: float = Field(description="Y position for note")
    font_size: float | None = Field(
        default=None,
        gt=0,
        description="Font size in points; the document's own when omitted",
    )

    @model_validator(mode="before")
    @classmethod
    def _no_leader(cls, data: Any) -> Any:
        """A leader was once accepted here and never drawn: refuse it."""
        if isinstance(data, dict) and data.get("leader_attachment") is not None:
            raise ValueError(
                "add_note places a free note without a leader; leave out "
                "leader_attachment. add_datum_tag, add_gtol, add_hole_callout and "
                "add_surface_finish attach to an edge."
            )
        return data


class CreateSectionViewInput(CompatInput):
    """Input schema for a section view through a model point.

    Attributes:
        view (str): The parent view's name.
        through_mm (list[float]): The model point the cut passes through.
        direction (str): ``vertical`` or ``horizontal`` in the parent.
        label (str | None): The section label.
        flip (bool): Look from the other side.
        position_mm (list[float] | None): Where the view goes on the sheet.
    """

    view: str = Field(description="The parent view, e.g. 'Drawing View1'")
    through_mm: list[float] = Field(
        description="A model point [x, y, z] in mm the cut passes through (the "
        "frame list_faces and list_edges report), e.g. a hole's centre",
        json_schema_extra={"items": {"type": "number"}},
    )
    direction: str = Field(
        default="vertical",
        description="The cutting line in the parent view: 'vertical' (the "
        "section goes to the right) or 'horizontal' (it goes below)",
    )
    label: str | None = Field(
        default=None, description="The section label, e.g. 'A'; the next free one"
    )
    flip: bool = Field(default=False, description="Look from the other side")
    position_mm: list[float] | None = Field(
        default=None,
        description="Sheet position [x, y] in mm for the view's centre; beside "
        "the parent when left out",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.through_mm = _dv.point_mm(self.through_mm, "through_mm")
        self.direction = _dv.choice(self.direction, _dv.DIRECTIONS, "direction")
        self.position_mm = _dv.sheet_point(self.position_mm)


class CreateBreakViewInput(CompatInput):
    """Input schema for a break view.

    Attributes:
        view (str): The view to break.
        from_mm (list[float]): A model point where the removed length starts.
        to_mm (list[float]): A model point where it ends.
        direction (str): vertical or horizontal break lines.
        style (str): straight, zigzag, curve, small_zigzag or jagged.
    """

    view: str = Field(description="The view to break, e.g. 'Drawing View1'")
    from_mm: list[float] = Field(
        description="Model point [x, y, z] mm where the removed length starts",
        json_schema_extra={"items": {"type": "number"}},
    )
    to_mm: list[float] = Field(
        description="Model point [x, y, z] mm where it ends",
        json_schema_extra={"items": {"type": "number"}},
    )
    direction: str = Field(
        default="vertical",
        description="'vertical' break lines (shorten the view's width, the "
        "default) or 'horizontal' (its height)",
    )
    style: str = Field(
        default="zigzag",
        description="Break line style: straight, zigzag (default), curve, "
        "small_zigzag or jagged",
    )

    def model_post_init(self, __context: Any) -> None:
        request = _dbk.break_request(
            self.view, self.from_mm, self.to_mm, self.direction, self.style
        )
        self.direction, self.style = request["direction"], request["style"]


class CropViewInput(CompatInput):
    """Input schema for a cropped view.

    Attributes:
        view (str): The view to crop.
        center_mm (list[float]): The model point the circle is centred on.
        radius_mm (float): The circle's radius on the model.
    """

    view: str = Field(description="The view to crop, e.g. 'Drawing View2'")
    center_mm: list[float] = Field(
        description="Model point [x, y, z] mm the crop circle is centred on",
        json_schema_extra={"items": {"type": "number"}},
    )
    radius_mm: float = Field(gt=0, description="The circle's radius on the model, mm")


class AddWeldSymbolInput(CompatInput):
    """Input schema for a weld symbol.

    Attributes:
        view (str): The view.
        edge_point_mm (list[float]): A model point on the welded edge.
        symbol (str): The weld type.
        size (str | float | None): Weld size text.
        length (str | float | None): Weld length text.
        side (str): arrow, other or both.
        field_weld (bool): The field-weld flag.
        all_around (bool): The weld-all-around circle.
    """

    view: str = Field(description="The view, e.g. 'Drawing View1'")
    edge_point_mm: list[float] = Field(
        description="Model point [x, y, z] mm on the welded edge the view shows",
        json_schema_extra={"items": {"type": "number"}},
    )
    symbol: str = Field(
        description="Weld type: fillet, square, v_groove, bevel, u_groove, "
        "j_groove, flare_v, flare_bevel, plug, spot, seam, stud or surfacing"
    )
    size: str | float | None = Field(
        default=None, description="Weld size, e.g. 5 or '5' (left of the symbol)"
    )
    length: str | float | None = Field(
        default=None, description="Weld length or pitch, e.g. '50' or '50-100'"
    )
    side: str = Field(
        default="arrow",
        description="'arrow' side (below the reference line, default), 'other' "
        "side (above) or 'both'",
    )
    field_weld: bool = Field(default=False, description="Add the field-weld flag")
    all_around: bool = Field(
        default=False, description="Add the weld-all-around circle"
    )

    def model_post_init(self, __context: Any) -> None:
        request = _dsy.weld_request(
            self.view,
            self.edge_point_mm,
            self.symbol,
            self.size,
            self.length,
            self.side,
            self.field_weld,
            self.all_around,
        )
        self.symbol, self.side = request["symbol"], request["side"]


class AddDatumTargetInput(CompatInput):
    """Input schema for a datum target.

    Attributes:
        view (str): The view.
        point_mm (list[float]): A model point on the edge it marks.
        label (str): The target, e.g. A1.
    """

    view: str = Field(description="The view, e.g. 'Drawing View1'")
    point_mm: list[float] = Field(
        description="Model point [x, y, z] mm on the edge the target marks",
        json_schema_extra={"items": {"type": "number"}},
    )
    label: str = Field(description="Datum letter and target number, e.g. 'A1'")

    def model_post_init(self, __context: Any) -> None:
        self.label = _dsy.target_request(self.view, self.point_mm, self.label)["label"]


class AddDrawingLayerInput(CompatInput):
    """Input schema for a drawing layer.

    Attributes:
        name (str): The layer's name.
        description (str | None): Its description.
        color (list[int] | None): [r, g, b].
        visible (bool): Shown.
        current (bool): Make it the layer new items go on.
    """

    name: str = Field(description="Layer name, e.g. 'Welds'")
    description: str | None = Field(default=None, description="What the layer holds")
    color: list[int] | None = Field(
        default=None, description="[r, g, b], each 0-255; black when left out"
    )
    visible: bool = Field(default=True, description="Show the layer")
    current: bool = Field(
        default=False,
        description="Make it the current layer: annotations added next go on it",
    )

    def model_post_init(self, __context: Any) -> None:
        _dsy.layer_request(
            self.name,
            self.description,
            self.color or [0, 0, 0],
            self.visible,
            self.current,
        )


class ViewNameInput(CompatInput):
    """Input schema naming one drawing view.

    Attributes:
        view (str): The view's name.
    """

    view: str = Field(description="The view's name, e.g. 'Drawing View3'")


class CreateDetailViewInput(CompatInput):
    """Input schema for a detail view around a model point.

    Attributes:
        view (str): The parent view's name.
        center_mm (list[float]): The model point the circle is centred on.
        radius_mm (float): The circle's radius on the model.
        scale (str | float | None): The detail's scale.
        label (str | None): The detail label.
        position_mm (list[float] | None): Where the view goes on the sheet.
    """

    view: str = Field(description="The parent view, e.g. 'Drawing View1'")
    center_mm: list[float] = Field(
        description="A model point [x, y, z] in mm the detail circle is centred on",
        json_schema_extra={"items": {"type": "number"}},
    )
    radius_mm: float = Field(
        gt=0, description="The circle's radius on the model, in mm"
    )
    scale: str | float | None = Field(
        default=None,
        description="The detail's scale, e.g. \"2:1\" or 2; twice the parent's "
        "when left out",
    )
    label: str | None = Field(
        default=None, description="The detail label, e.g. 'B'; the next free one"
    )
    position_mm: list[float] | None = Field(
        default=None,
        description="Sheet position [x, y] in mm for the view's centre; right of "
        "the parent when left out",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.center_mm = _dv.point_mm(self.center_mm, "center_mm")
        if self.scale is not None:
            _dv.parse_scale(self.scale)
        self.position_mm = _dv.sheet_point(self.position_mm)


class CreateAuxiliaryViewInput(CompatInput):
    """Input schema for an auxiliary view square to an edge.

    Attributes:
        view (str): The parent view's name.
        edge_point_mm (list[float]): A model point on the straight edge.
        label (str | None): The view label.
        flip (bool): Look from the other side of the edge.
        position_mm (list[float] | None): Where the view goes on the sheet.
    """

    view: str = Field(description="The parent view, e.g. 'Drawing View1'")
    edge_point_mm: list[float] = Field(
        description="A model point [x, y, z] in mm on the straight edge to look "
        "square onto (list_edges gives one)",
        json_schema_extra={"items": {"type": "number"}},
    )
    label: str | None = Field(
        default=None, description="The view label, e.g. 'A'; the next free one"
    )
    flip: bool = Field(default=False, description="Look from the edge's other side")
    position_mm: list[float] | None = Field(
        default=None,
        description="Sheet position [x, y] in mm for the view's centre; on the "
        "edge's normal, clear of the parent, when left out",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.edge_point_mm = _dv.point_mm(self.edge_point_mm, "edge_point_mm")
        self.position_mm = _dv.sheet_point(self.position_mm)


class AddBalloonsInput(CompatInput):
    """Input schema for auto balloons on a view.

    Attributes:
        view (str): The view to balloon.
        layout (str): Where the balloons go.
        ignore_multiple (bool): Balloon one instance of a repeated component.
    """

    view: str = Field(description="The view to balloon, e.g. 'Drawing View1'")
    layout: str = Field(
        default="square",
        description="Balloon layout: square, circular, top, bottom, left or right",
    )
    ignore_multiple: bool = Field(
        default=True,
        description="Balloon one instance of a component that appears more than once",
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        _db.layout_code(self.layout)
        self.layout = self.layout.strip().casefold()


class CreateProjectedViewInput(CompatInput):
    """Input schema for a projected view.

    Attributes:
        view (str): The parent view's name.
        side (str): Which side of the parent.
        position_mm (list[float] | None): Where the view goes on the sheet.
    """

    view: str = Field(description="The parent view, e.g. 'Drawing View1'")
    side: str = Field(
        description="Where the projection goes: 'left', 'right', 'above' or "
        "'below' the parent"
    )
    position_mm: list[float] | None = Field(
        default=None,
        description="Sheet position [x, y] in mm for the view's centre, on that "
        "side; beside the parent when left out",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.side = _dv.choice(self.side, _dv.SIDES, "side")
        self.position_mm = _dv.sheet_point(self.position_mm)


class MoveDrawingViewInput(CompatInput):
    """Input schema for moving a drawing view.

    Attributes:
        view (str): The view's name.
        position_mm (list[float]): Where its centre goes on the sheet.
        break_alignment (bool): Free the view from its alignment first.
    """

    view: str = Field(description="The view to move, e.g. 'Drawing View2'")
    position_mm: list[float] = Field(
        description="Sheet point [x, y] in mm for the view's centre",
        json_schema_extra={"items": {"type": "number"}},
    )
    break_alignment: bool = Field(
        default=False,
        description="Free a projected view from its parent's alignment first, so "
        "it can go anywhere",
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.position_mm = _dv.sheet_point(self.position_mm) or []


class AlignDrawingViewInput(CompatInput):
    """Input schema for aligning a drawing view.

    Attributes:
        view (str): The view to line up.
        to_view (str | None): The view to line it up with.
        direction (str): ``horizontal``, ``vertical`` or ``none``.
    """

    view: str = Field(description="The view to line up, e.g. 'Drawing View3'")
    to_view: str | None = Field(
        default=None,
        description="The view to line it up with (not needed for direction 'none')",
    )
    direction: str = Field(
        default="horizontal",
        description="'horizontal' (same height), 'vertical' (same x) or 'none' "
        "(remove its alignment)",
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.direction = _dv.choice(self.direction, _dl.DIRECTIONS, "direction")
        if self.direction != "none":
            self.to_view = _dv.view_name(self.to_view, "to_view")


class SetViewScaleInput(CompatInput):
    """Input schema for a view's scale.

    Attributes:
        view (str): The view's name.
        scale (str | float): A ratio such as ``"2:1"``, a number, or ``"sheet"``.
    """

    view: str = Field(description="The view, e.g. 'Drawing View3'")
    scale: str | float = Field(
        description="The view's own scale, '2:1' or 2 (0.5 is 1:2), or 'sheet' to "
        "follow the sheet's scale"
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        _dl.scale_request(self.scale)


class UpdateSheetFormatInput(CompatInput):
    """Input schema for setting up the sheet.

    Attributes:
        paper_size (str | None): The paper size.
        width_mm (float | None): A custom sheet's width.
        height_mm (float | None): A custom sheet's height.
        scale (str | float | None): The sheet scale.
        projection (str | None): First or third angle.
        format_file (str | None): A sheet format file.
    """

    paper_size: str | None = Field(
        default=None,
        description="A4, A3, A2, A1, A0, A, B, C, D, E ('A4 portrait', 'A "
        "portrait'), or 'custom' with width_mm and height_mm; each standard size "
        "loads its standard sheet format (title block)",
    )
    width_mm: float | None = Field(default=None, description="A custom sheet's width")
    height_mm: float | None = Field(default=None, description="A custom sheet's height")
    scale: str | float | None = Field(
        default=None, description='The sheet scale, e.g. "1:2" or 0.5'
    )
    projection: str | None = Field(default=None, description="'first' or 'third' angle")
    format_file: str | None = Field(
        default=None,
        description="A sheet format (.slddrt) to load; its own size wins",
    )

    def model_post_init(self, __context: Any) -> None:
        _ds.sheet_request(
            self.paper_size,
            self.width_mm,
            self.height_mm,
            self.scale,
            self.projection,
            self.format_file,
        )


class AddSheetInput(CompatInput):
    """Input schema for a new sheet.

    Attributes:
        name (str | None): The sheet's name.
        paper_size (str | None): The paper size.
        scale (str | float | None): The sheet scale.
        projection (str | None): First or third angle.
    """

    name: str | None = Field(
        default=None, description="The new sheet's name; 'Sheet<n>' when left out"
    )
    paper_size: str | None = Field(
        default=None,
        description="A4, A3, A2, A1, A0, A, B, C, D, E ('A4 portrait', 'A "
        "portrait'), with its standard format; the current sheet's when left out",
    )
    scale: str | float | None = Field(
        default=None,
        description='The sheet scale, e.g. "1:2"; the current sheet\'s when left out',
    )
    projection: str | None = Field(
        default=None, description="'first' or 'third' angle; the current sheet's"
    )

    def model_post_init(self, __context: Any) -> None:
        if self.name is not None:
            self.name = _ds.sheet_name(self.name)
        _ds.new_sheet_request(self.paper_size, self.scale, self.projection)


class RenameSheetInput(CompatInput):
    """Input schema for renaming a sheet.

    Attributes:
        name (str): The sheet's name now.
        new_name (str): Its new name.
    """

    name: str = Field(description="The sheet's name now, e.g. 'Sheet2'")
    new_name: str = Field(description="The new name, e.g. 'Details'")

    def model_post_init(self, __context: Any) -> None:
        self.name = _ds.sheet_name(self.name)
        self.new_name = _ds.sheet_name(self.new_name, "new_name")


class ReorderSheetsInput(CompatInput):
    """Input schema for reordering sheets.

    Attributes:
        order (list[str]): Every sheet's name, in the new order.
    """

    order: list[str] = Field(
        description="Every sheet's name in the order wanted, e.g. ['Details', 'Sheet1']"
    )


class AddGeneralTableInput(CompatInput):
    """Input schema for a general table.

    Attributes:
        rows (list[list[str | float | None]]): Cell texts, row by row.
        position_mm (list[float]): The table's top-left corner on the sheet.
    """

    rows: list[list[str | float | None]] = Field(
        description="Cell texts row by row, the first row usually the headings, "
        "e.g. [['Item', 'Qty'], ['Bolt M6', 4]]; every row the same length"
    )
    position_mm: list[float] = Field(
        description="Sheet point [x, y] mm of the table's top-left corner",
        json_schema_extra={"items": {"type": "number"}},
    )

    def model_post_init(self, __context: Any) -> None:
        _dtb.table_request(self.rows, self.position_mm)


class SheetNameInput(CompatInput):
    """Input schema naming a sheet.

    Attributes:
        name (str): The sheet's name.
    """

    name: str = Field(description="The sheet's name, e.g. 'Sheet2' (list_sheets)")

    def model_post_init(self, __context: Any) -> None:
        self.name = _ds.sheet_name(self.name)


class AddSurfaceFinishInput(CompatInput):
    """Input schema for a surface finish symbol.

    Attributes:
        view (str): The view.
        edge_point_mm (list[float]): A model point on the edge.
        roughness (float): Maximum roughness, Ra in micrometres.
        roughness_min (float | None): Minimum roughness.
        machining (str): required, prohibited or any.
        method (str | None): The production method.
        allowance (str | None): The machining allowance.
        sampling_length (str | None): The sampling length.
    """

    view: str = Field(description="The view, e.g. 'Drawing View1'")
    edge_point_mm: list[float] = Field(
        description="A model point [x, y, z] in mm on the edge of the surface "
        "(list_edges gives one)",
        json_schema_extra={"items": {"type": "number"}},
    )
    roughness: float = Field(
        description="Maximum roughness, Ra in micrometres, e.g. 3.2"
    )
    roughness_min: float | None = Field(
        default=None, description="Minimum roughness, Ra in micrometres"
    )
    machining: str = Field(
        default="required",
        description="'required' (material removed), 'prohibited' or 'any'",
    )
    method: str | None = Field(
        default=None, description="Production method, e.g. 'Milled'"
    )
    allowance: str | None = Field(
        default=None, description="Machining allowance, e.g. '0.5'"
    )
    sampling_length: str | None = Field(
        default=None, description="Sampling length, e.g. '2.5'"
    )

    def model_post_init(self, __context: Any) -> None:
        self.view = _dv.view_name(self.view)
        self.edge_point_mm = _dv.point_mm(self.edge_point_mm, "edge_point_mm")
        checked = _df.finish_request(
            self.roughness,
            self.roughness_min,
            self.machining,
            self.method,
            self.allowance,
            self.sampling_length,
        )
        self.machining = checked["machining"]


class EditDrawingAnnotationInput(CompatInput):
    """Input schema for an annotation edit.

    Attributes:
        name (str): The annotation's name.
        view (str | None): Its view, when names repeat.
        text (str | None): A note's new text.
        x_mm (float | None): Sheet x coordinate.
        y_mm (float | None): Sheet y coordinate.
        position_mm (list[float] | None): Where to move it on the sheet.
        prefix (str | None): Dimension text before the value.
        suffix (str | None): Dimension text after the value.
        callout_above (str | None): Dimension text above.
        callout_below (str | None): Dimension text below.
    """

    name: str = Field(
        description="The annotation's name as analyze_drawing_annotations lists "
        "it, e.g. 'DetailItem2' (a note) or 'RD1' (a dimension)"
    )
    view: str | None = Field(
        default=None,
        description="Its view (a sheet note's view is the sheet, e.g. 'Sheet1'); "
        "needed only when views share the name",
    )
    x_mm: float | None = Field(
        default=None, description="Sheet x in mm from the left. Give y_mm too."
    )
    y_mm: float | None = Field(
        default=None, description="Sheet y in mm from the bottom. Give x_mm too."
    )
    text: str | None = Field(default=None, description="A note's new text")
    position_mm: list[float] | None = Field(
        default=None,
        description="[x, y] mm from the sheet's lower-left corner to move it to",
    )
    prefix: str | None = Field(
        default=None, description="Dimension text before the value, e.g. '2X '"
    )
    suffix: str | None = Field(
        default=None, description="Dimension text after the value, e.g. ' TYP'"
    )
    callout_above: str | None = Field(
        default=None, description="Dimension text above the value"
    )
    callout_below: str | None = Field(
        default=None, description="Dimension text below the value"
    )

    def dimension_text(self) -> dict[str, Any]:
        """The dimension text parts given."""
        return {
            "prefix": self.prefix,
            "suffix": self.suffix,
            "callout_above": self.callout_above,
            "callout_below": self.callout_below,
        }

    def model_post_init(self, __context: Any) -> None:
        if self.x_mm is not None or self.y_mm is not None:
            if self.x_mm is None or self.y_mm is None or self.position_mm is not None:
                raise ValueError(
                    "Give x_mm and y_mm together or use position_mm alone."
                )
            self.position_mm = [self.x_mm, self.y_mm]
        _da.edit_request(
            self.name, self.view, self.text, self.position_mm, self.dimension_text()
        )


class DeleteDrawingAnnotationInput(CompatInput):
    """Input schema for deleting an annotation.

    Attributes:
        name (str): The annotation's name.
        view (str | None): Its view, when names repeat.
    """

    name: str = Field(
        description="The annotation's name as analyze_drawing_annotations lists it"
    )
    view: str | None = Field(
        default=None, description="Its view; needed only when views share the name"
    )

    def model_post_init(self, __context: Any) -> None:
        _da._name(self.name, "name")


class SetDrawingViewExplodedInput(CompatInput):
    """Input schema for exploding a drawing view.

    Attributes:
        view (str): The view's name.
        exploded (bool): Explode (true) or collapse (false).
    """

    view: str = Field(description="The view's name, e.g. 'Drawing View1'")
    exploded: bool = Field(
        default=True, description="true shows it exploded, false collapses it"
    )


class AddRevisionInput(CompatInput):
    """Input schema for a revision.

    Attributes:
        description (str): What changed.
        revision (str | None): The revision label.
        date (str | None): The revision date.
        approved (str | None): Who approved it.
    """

    description: str = Field(description="What changed, e.g. 'Hole moved 5 mm'")
    revision: str | None = Field(
        default=None,
        description="The revision label, e.g. 'B'; the next one (A first) when left out",
    )
    date: str | None = Field(
        default=None, description="The date as YYYY-MM-DD; today when left out"
    )
    approved: str | None = Field(
        default=None, description="Who approved it, e.g. initials"
    )

    def model_post_init(self, __context: Any) -> None:
        checked = _dr.revision_request(
            self.description, self.revision, self.date, self.approved
        )
        self.description = str(checked["description"])
        self.revision, self.date = checked["revision"], checked["date"]
        self.approved = checked["approved"]


class UpdateTitleBlockInput(CompatInput):
    """Input schema for the title block fields.

    Attributes:
        title (str | None): The drawing's title (the model's Description).
        drawing_number (str | None): The drawing number.
        drawn_by (str | None): Who drew it.
        date (str | None): The drawn date.
        checked_by (str | None): Who checked it.
        approved_by (str | None): Who approved it.
        revision (str | None): The revision.
        company (str | None): The company name.
    """

    title: str | None = Field(
        default=None,
        description="The title; written to the model's Description, which the "
        "standard title blocks show (the part changes)",
    )
    drawing_number: str | None = Field(
        default=None,
        description="The drawing number (the standard formats show the file name)",
    )
    drawn_by: str | None = Field(default=None, description="Drawn by, e.g. initials")
    date: str | None = Field(default=None, description="The drawn date")
    checked_by: str | None = Field(default=None, description="Checked by")
    approved_by: str | None = Field(
        default=None, description="Approved by (engineering)"
    )
    revision: str | None = Field(default=None, description="The revision, e.g. 'A'")
    company: str | None = Field(default=None, description="The company name")

    def fields(self) -> dict[str, Any]:
        """The title block fields given (other keys a caller sent are ignored)."""
        return {
            k: getattr(self, k)
            for k in _ds.TITLE_FIELDS
            if getattr(self, k) is not None
        }

    def model_post_init(self, __context: Any) -> None:
        _ds.title_request(self.fields())


class AutoCenterMarksInput(CompatInput):
    """Input schema for auto-inserting drawing centre marks.

    Attributes:
        view_name (str): Name of a view on the active drawing.
        mark_holes (bool): Mark holes / bores.
        mark_fillets (bool): Mark fillets.
        mark_slots (bool): Mark slots.
    """

    view_name: str = Field(
        description="Name of a view on the active drawing, e.g. 'Drawing View1'"
    )
    mark_holes: bool = Field(default=True, description="Mark holes / bores")
    mark_fillets: bool = Field(default=False, description="Mark fillets")
    mark_slots: bool = Field(default=True, description="Mark slots")

    def model_post_init(self, __context: Any) -> None:
        if not self.view_name.strip():
            raise ValueError("view_name is required")


class DrawingCreationInput(CompatInput):
    """Input schema for creating a new drawing.

    Attributes:
        auto_populate_views (bool): The auto populate views value.
        model_file (str | None): The model file value.
        output_path (str | None): The output path value.
        scale (str): The scale value.
        sheet_format (str | None): The sheet format value.
        sheet_size (str): The sheet size value.
        template (str | None): The template value.
        title (str): The title value.
    """

    adapter_extras = frozenset({"model_path", "path", "projection", "third_angle"})

    template: str | None = Field(default=None, description="Drawing template file path")
    model_file: str | None = Field(
        default=None, description="Model file to create drawing from"
    )
    sheet_size: str = Field(default="A3", description="Sheet size")
    title: str = Field(default="", description="Drawing title")
    output_path: str | None = Field(default=None, description="Output drawing path")
    sheet_format: str | None = Field(default=None, description="Sheet format")
    scale: str = Field(default="1:1", description="Drawing scale")
    auto_populate_views: bool = Field(
        default=False, description="Automatically populate standard views"
    )


class DrawingViewInput(CompatInput):
    """Input schema for drawing view operations.

    Attributes:
        drawing_path (str | None): The drawing path value.
        model_file (str | None): The model file value.
        operation (str): The operation value.
        parameters (dict[str, Any]): The parameters value.
        parent_view (str | None): The parent view value.
        position (list[float] | None): The position value.
        scale (str | float | None): The view's own scale.
        view_name (str | None): The view name value.
        view_type (str | None): The view type value.
    """

    adapter_extras = frozenset(
        {"model_path", "path", "orientation", "position_x", "position_y", "x", "y"}
    )

    drawing_path: str | None = Field(default=None, description="Path to drawing file")
    view_name: str | None = Field(default=None, description="Name of the drawing view")
    operation: str = Field(
        default="add", description="Operation to perform (create, update, delete)"
    )
    model_file: str | None = Field(default=None, description="Model file path")
    view_type: str | None = Field(default=None, description="Type of view")
    parent_view: str | None = Field(default=None, description="Parent view alias")
    position: list[float] | None = Field(default=None, description="View position")
    scale: str | float | None = Field(
        default=None,
        description="The view's own scale, '1:2' or 0.5; the sheet's when omitted",
    )
    parameters: dict[str, Any] = Field(default={}, description="View parameters")


class DimensionInput(CompatInput):
    """Input schema for dimension operations.

    Attributes:
        dimension_name (str | None): The dimension name value.
        dimension_type (str | None): The dimension type value.
        drawing_path (str | None): The drawing path value.
        entities (list[str] | None): The entities value.
        entity1 (str | None): The entity1 value.
        entity2 (str | None): The entity2 value.
        operation (str | None): The operation value.
        position (list[float] | None): The position value.
        position_x (float | None): The position x value.
        position_y (float | None): The position y value.
        precision (int): The precision value.
        tolerance (str | None): The tolerance value.
        value (float | None): The value value.
    """

    drawing_path: str | None = Field(default=None, description="Path to drawing file")
    dimension_name: str | None = Field(
        default=None, description="Name of the dimension"
    )
    operation: str | None = Field(
        default="add", description="Operation to perform (add, update, delete)"
    )
    value: float | None = Field(default=None, description="Dimension value")
    dimension_type: str | None = Field(default=None, description="Type of dimension")
    entities: list[str] | None = Field(
        default=None, description="Entities to dimension"
    )
    entity1: str | None = Field(default=None, description="Primary entity alias")
    entity2: str | None = Field(default=None, description="Secondary entity alias")
    position: list[float] | None = Field(default=None, description="Dimension position")
    position_x: float | None = Field(default=None, description="Position X alias")
    position_y: float | None = Field(default=None, description="Position Y alias")
    precision: int = Field(default=2, description="Precision alias")
    tolerance: str | None = Field(default=None, description="Dimension tolerance")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the dimension input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.entities:
            if self.entity1 is None and len(self.entities) >= 1:
                self.entity1 = self.entities[0]
            if self.entity2 is None and len(self.entities) >= 2:
                self.entity2 = self.entities[1]
        if self.position and len(self.position) >= 2:
            if self.position_x is None:
                self.position_x = float(self.position[0])
            if self.position_y is None:
                self.position_y = float(self.position[1])


class AnnotationInput(CompatInput):
    """Input schema for annotation operations.

    Attributes:
        annotation_type (str): The annotation type value.
        approved_by (str): The approved by value.
        checked_by (str): The checked by value.
        drawing_number (str): The drawing number value.
        drawing_path (str | None): The drawing path value.
        drawn_by (str): The drawn by value.
        font_size (float): The font size value.
        position (list[float] | None): The position value.
        position_x (float | None): The position x value.
        position_y (float | None): The position y value.
        text (str): The text value.
    """

    drawing_path: str | None = Field(default=None, description="Path to drawing file")
    annotation_type: str = Field(
        description="Type of annotation (note, balloon, surface_finish, etc.)"
    )
    text: str = Field(description="Annotation text content")
    position_x: float | None = Field(
        default=None, description="X position for annotation"
    )
    position_y: float | None = Field(
        default=None, description="Y position for annotation"
    )
    position: list[float] | None = Field(
        default=None, description="Annotation position"
    )
    font_size: float = Field(default=12.0, description="Font size in points")
    drawn_by: str = Field(default="", description="Drawn by field")
    checked_by: str = Field(default="", description="Checked by field")
    approved_by: str = Field(default="", description="Approved by field")
    drawing_number: str = Field(default="", description="Drawing number")

    def model_post_init(self, __context: Any) -> None:
        """Provide model post init support for the annotation input.

        Args:
            __context (Any): The context value.

        Returns:
            None: None.
        """
        if self.position is not None and len(self.position) >= 2:
            if self.position_x is None:
                self.position_x = float(self.position[0])
            if self.position_y is None:
                self.position_y = float(self.position[1])


async def register_drawing_tools(
    mcp: FastMCP, adapter: SolidWorksAdapter, config: dict[str, Any]
) -> int:
    """Register drawing tools with FastMCP.

    Registers comprehensive technical drawing tools for SolidWorks automation including view
    creation, dimensioning, annotation, and drawing standards validation. Essential for
    automated documentation workflows.

    Args:
        mcp (FastMCP): The mcp value.
        adapter (SolidWorksAdapter): Adapter instance used for the operation.
        config (dict[str, Any]): Configuration values for the operation.

    Returns:
        int: The computed numeric result.

    Example:
                        ```python
                        from solidworks_mcp.tools.drawing import register_drawing_tools

                        tool_count = await register_drawing_tools(mcp, adapter, config)
                        print(f"Registered {tool_count} drawing tools")
                        ```
    """
    mcp = with_tool_boundary(mcp)
    tool_count = 0

    @mcp.tool()
    async def create_drawing_view(input_data: CreateDrawingViewInput) -> dict[str, Any]:
        """Place one named view of a part or assembly on the active drawing sheet.

        Use it to add views one at a time; for the three standard views in one call, use
        `create_technical_drawing`, and for a whole drawing from a model, use
        `generate_drawing_package`. `add_drawing_view` does the same as this tool.
        Needs: an open, active drawing and the model file on disk. Changes: adds a view
        to the sheet. Returns: `data` with the view's `name`, `orientation`, `position`,
        `scale` (a decimal) and `scale_ratio` as read back, `uses_sheet_scale` and the
        view counts before and after. If the scale does not take, the call is an error
        and the view stays on the sheet: use `set_view_scale`.

        Args:
            input_data: The view. `model_path` and `view_type` (front, back, left, right, top, bottom, isometric (iso), trimetric, dimetric or current) are
                required; `position_x`/`position_y` (mm on the sheet) have defaults,
                and without `scale` ("1:2" or 0.5) the view follows the sheet's.

        Returns:
            dict[str, Any]: The placed view.
        """
        require_capability(
            adapter,
            "create_drawing_view",
            "Active adapter does not support create_drawing_view; no "
            f"{input_data.view_type} view of {input_data.model_path} was created.",
        )
        result = await adapter.create_drawing_view(input_data.model_dump())
        require_success(result, "Failed to create drawing view")
        return {
            "status": "success",
            "message": f"Created {input_data.view_type} view of {input_data.model_path}",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    def _dimension_line(data: dict[str, Any]) -> str:
        return f"{data.get('text')} ({data.get('value')} {data.get('units')})"

    @mcp.tool()
    async def add_dimension(input_data: AddDimensionInput) -> dict[str, Any]:
        """Dimension view geometry picked by model points: a distance, a diameter, a radius or an angle.

        Give the `view` and model points (mm, as `list_edges` reports them) on
        the edges or vertices: two for a distance or an angle, one on the
        circle or arc for a diameter or radius. For a distance, give `arc_condition`
        as center, min or max for all arcs or as a pair in endpoint order.
        The dimension reads the model,
        so its value is read back. `insert_model_dimensions` brings in the
        model's own dimensions; use this for what they miss. Needs: an active
        drawing with the view. Changes: adds a dimension. Returns: `data` with
        `name`, `kind`, `value` (mm, degrees for an angle), `units`, `text`,
        `driven`, what was `selected`, and a `note` when SOLIDWORKS made
        another kind than asked.

        Args:
            input_data: `view`, `kind` and `points_mm` are required;
                `offset_mm` (10) is optional.

        Returns:
            dict[str, Any]: The dimension, read back.
        """
        input_data = normalize_input(input_data, AddDimensionInput)
        require_capability(
            adapter,
            "add_dimension",
            "The active adapter does not support add_dimension; no dimension was "
            "added.",
        )
        result = await adapter.add_dimension(
            input_data.view,
            input_data.kind,
            input_data.points_mm,
            input_data.offset_mm,
            input_data.arc_condition,
        )
        require_success(result, "Failed to add the dimension")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added {data.get('kind')} dimension {_dimension_line(data)} "
            f"in {data.get('view')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_hole_callout(input_data: AddHoleCalloutInput) -> dict[str, Any]:
        """Add a hole callout (diameter and depth, e.g. "⌀10 THRU") on a hole in a drawing view.

        Give the `view` and a model point (mm) on the hole's edge as that view
        shows it. Works on Hole Wizard holes and plain cut holes. Needs: an
        active drawing with the view. Changes: adds a callout. Returns: `data`
        with the callout's `text`, `value` (the diameter, mm) and `name`.

        Args:
            input_data: `view` and `point_mm` are required; `offset_mm` (10)
                is optional.

        Returns:
            dict[str, Any]: The callout, read back.
        """
        input_data = normalize_input(input_data, AddHoleCalloutInput)
        require_capability(
            adapter,
            "add_hole_callout",
            "The active adapter does not support add_hole_callout; no callout was "
            "added.",
        )
        result = await adapter.add_hole_callout(
            input_data.view, input_data.point_mm, input_data.offset_mm
        )
        require_success(result, "Failed to add the hole callout")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added hole callout {data.get('text')} in {data.get('view')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_note(input_data: AddNoteInput) -> dict[str, Any]:
        """Place a text note on the active drawing sheet at a position in millimetres.

        Use it for general notes such as material or finish. For a title block, use
        `generate_drawing_package`, which fills one. Needs: an open, active drawing.
        Changes: adds a note to the sheet. Returns: `data` with `text`, `position`,
        `positioned` (whether the position was applied) and `font_size_points` as read
        back. The note has no leader.

        Args:
            input_data: The note. `text`, `position_x` and `position_y` (mm from
                the sheet's lower-left corner) are required; without `font_size`
                (points) the note keeps the document's own size.

        Returns:
            dict[str, Any]: The note placed.
        """
        require_capability(
            adapter,
            "add_note",
            "Active adapter does not support add_note; no note was added.",
        )
        result = await adapter.add_note(input_data.model_dump())
        require_success(result, "Failed to add note")
        return {
            "status": "success",
            "message": f"Added note: {input_data.text[:30]}...",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    def _view_reply(result: AdapterResult[Any], what: str) -> dict[str, Any]:
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added {what} {data.get('name')} from {data.get('parent')} "
            f"at {data.get('position_mm')} mm, scale {data.get('scale')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_section_view(input_data: CreateSectionViewInput) -> dict[str, Any]:
        """Cut a section view through a model point of a drawing view.

        Give the parent `view`, a model point the cut passes through (mm, as
        `list_faces` and `list_edges` report it, e.g. a hole's centre) and the
        cutting line's `direction` in the parent. The view goes beside the
        parent unless `position_mm` (sheet mm) is given. Needs: an active
        drawing with the parent view. Changes: adds a section view. Returns:
        `data` with the view's `name`, `type`, `scale`, `parent`, `model`,
        `position_mm`, `outline_mm` (sheet mm) and the sheet's `views`.

        Args:
            input_data: `view` and `through_mm` are required; `direction`
                (vertical), `label`, `flip` and `position_mm` are optional.

        Returns:
            dict[str, Any]: The section view, read back.
        """
        input_data = normalize_input(input_data, CreateSectionViewInput)
        require_capability(
            adapter,
            "create_section_view",
            "The active adapter does not support create_section_view; no view "
            "was added.",
        )
        result = await adapter.create_section_view(
            input_data.view,
            input_data.through_mm,
            input_data.direction,
            input_data.label,
            input_data.flip,
            input_data.position_mm,
        )
        require_success(result, "Failed to create the section view")
        return _view_reply(result, "section view")

    @mcp.tool()
    async def create_detail_view(input_data: CreateDetailViewInput) -> dict[str, Any]:
        """Magnify a circle around a model point of a drawing view as a detail view.

        Give the parent `view`, the model point the circle is centred on and
        its radius on the model (mm); `scale` defaults to twice the parent's.
        The view goes right of the parent unless `position_mm` (sheet mm) is
        given. Needs: an active drawing with the parent view. Changes: adds a
        detail view. Returns: `data` with the view's `name`, `type`, `scale`,
        `parent`, `position_mm`, `outline_mm` and the sheet's `views`.

        Args:
            input_data: `view`, `center_mm` and `radius_mm` are required;
                `scale`, `label` and `position_mm` are optional.

        Returns:
            dict[str, Any]: The detail view, read back.
        """
        input_data = normalize_input(input_data, CreateDetailViewInput)
        require_capability(
            adapter,
            "create_detail_view",
            "The active adapter does not support create_detail_view; no view was "
            "added.",
        )
        result = await adapter.create_detail_view(
            input_data.view,
            input_data.center_mm,
            input_data.radius_mm,
            input_data.scale,
            input_data.label,
            input_data.position_mm,
        )
        require_success(result, "Failed to create the detail view")
        return _view_reply(result, "detail view")

    @mcp.tool()
    async def create_break_view(input_data: CreateBreakViewInput) -> dict[str, Any]:
        """Break a long drawing view: remove the length between two model points and close the gap.

        For a long shaft or bar that will not fit the sheet at a readable
        scale. Give two model points (mm, as `list_edges` reports them) the
        removed length runs between; 'vertical' break lines shorten the
        view's width, 'horizontal' its height. Dimensions across the break
        still show the true length. Needs: an active drawing with the view.
        Changes: breaks the view. Returns: `data` with `broken`,
        `removed_mm` (model), `shortened_mm` (sheet: the removed length at
        the view's scale less the break gap) and `outline_mm`.

        Args:
            input_data: `view`, `from_mm` and `to_mm` are required;
                `direction` and `style` optional.

        Returns:
            dict[str, Any]: The broken view, read back.
        """
        input_data = normalize_input(input_data, CreateBreakViewInput)
        require_capability(
            adapter,
            "create_break_view",
            "The active adapter does not support create_break_view; nothing was done.",
        )
        result = await adapter.create_break_view(
            input_data.view,
            input_data.from_mm,
            input_data.to_mm,
            input_data.direction,
            input_data.style,
        )
        require_success(result, "Failed to break the view")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Broke {data.get('view')}: {data.get('removed_mm')} mm of "
            f"model out, {data.get('shortened_mm')} mm shorter on the sheet",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def crop_view(input_data: CropViewInput) -> dict[str, Any]:
        """Crop a drawing view to a circle around a model point, hiding the rest.

        Keep only the region that matters (e.g. a feature of a large part)
        at the view's own scale; for a magnified region use
        `create_detail_view` instead. Give the model point (mm) and radius on
        the model. A view can be cropped once. Needs: an active drawing with
        the view. Changes: crops the view. Returns: `data` with `cropped`,
        `center_sheet_mm` and `radius_sheet_mm`.

        Args:
            input_data: `view`, `center_mm` and `radius_mm` are required.

        Returns:
            dict[str, Any]: The cropped view, read back.
        """
        input_data = normalize_input(input_data, CropViewInput)
        require_capability(
            adapter,
            "crop_view",
            "The active adapter does not support crop_view; nothing was done.",
        )
        result = await adapter.crop_view(
            input_data.view, input_data.center_mm, input_data.radius_mm
        )
        require_success(result, "Failed to crop the view")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Cropped {data.get('view')} to a {data.get('radius_sheet_mm')} "
            f"mm circle at {data.get('center_sheet_mm')} on the sheet",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_centerlines(input_data: ViewNameInput) -> dict[str, Any]:
        """Add centerlines to a drawing view: the axes of its shafts and holes seen side-on.

        Holes and shafts seen end-on take center marks instead
        (`auto_center_marks`). Needs: an active drawing with the view.
        Changes: adds centerline annotations. Returns: `data` with `added`
        and the view's `centerlines` count.

        Args:
            input_data: `view` is required.

        Returns:
            dict[str, Any]: The count added, read back.
        """
        input_data = normalize_input(input_data, ViewNameInput)
        require_capability(
            adapter,
            "add_centerlines",
            "The active adapter does not support add_centerlines; nothing was done.",
        )
        result = await adapter.add_centerlines(input_data.view)
        require_success(result, "Failed to add centerlines")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added {data.get('added')} centerline(s) to {data.get('view')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_weld_symbol(input_data: AddWeldSymbolInput) -> dict[str, Any]:
        """Add a weld symbol (ANSI) on an edge of a drawing view: type, size, length, side, field and all-around.

        Give a model point on the welded edge the view shows (mm, as
        `list_edges` reports it). The arrow side is below the reference line,
        the other side above. Needs: an active drawing with the view.
        Changes: adds a weld symbol. Returns: `data` with each side's `size`,
        `symbol` and `length` read back, `field_weld`, `all_around` and the
        view's `weld_symbols` count.

        Args:
            input_data: `view`, `edge_point_mm` and `symbol` are required;
                `size`, `length`, `side`, `field_weld` and `all_around`
                optional.

        Returns:
            dict[str, Any]: The weld symbol, read back.
        """
        input_data = normalize_input(input_data, AddWeldSymbolInput)
        require_capability(
            adapter,
            "add_weld_symbol",
            "The active adapter does not support add_weld_symbol; nothing was done.",
        )
        result = await adapter.add_weld_symbol(
            input_data.view,
            input_data.edge_point_mm,
            input_data.symbol,
            input_data.size,
            input_data.length,
            input_data.side,
            input_data.field_weld,
            input_data.all_around,
        )
        require_success(result, "Failed to add the weld symbol")
        data = result.data or {}
        sides = data.get("sides") or {}
        first = next(iter(sides.values()), {})
        return {
            "status": "success",
            "message": f"Added a {first.get('symbol')} weld symbol "
            f"({' and '.join(sides)} side) on {data.get('view')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_datum_target(input_data: AddDatumTargetInput) -> dict[str, Any]:
        """Add a datum target symbol (e.g. A1) on an edge of a drawing view.

        Give a model point on the edge the target marks (mm). For a datum
        feature letter use `add_datum_tag`. Needs: an active drawing with the
        view. Changes: adds a datum target. Returns: `data` with `label` and
        the view's `datum_targets` count.

        Args:
            input_data: `view`, `point_mm` and `label` are required.

        Returns:
            dict[str, Any]: The target, read back.
        """
        input_data = normalize_input(input_data, AddDatumTargetInput)
        require_capability(
            adapter,
            "add_datum_target",
            "The active adapter does not support add_datum_target; nothing was done.",
        )
        result = await adapter.add_datum_target(
            input_data.view, input_data.point_mm, input_data.label
        )
        require_success(result, "Failed to add the datum target")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added datum target {data.get('label')} on {data.get('view')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_drawing_layer(input_data: AddDrawingLayerInput) -> dict[str, Any]:
        """Add a layer to the active drawing: name, description, colour, shown or hidden, optionally current.

        Layers group annotations so they can be coloured, hidden or left out
        of prints together; with `current` true, annotations added next go
        on it. Names must be new. Needs: an active drawing. Changes: adds a
        layer. Returns: `data` with `name`, `description`, `color`,
        `visible`, `printable` and `current` read back.

        Args:
            input_data: `name` is required; `description`, `color`,
                `visible` and `current` optional.

        Returns:
            dict[str, Any]: The layer, read back.
        """
        input_data = normalize_input(input_data, AddDrawingLayerInput)
        require_capability(
            adapter,
            "add_drawing_layer",
            "The active adapter does not support add_drawing_layer; nothing was done.",
        )
        result = await adapter.add_drawing_layer(
            input_data.name,
            input_data.description,
            input_data.color,
            input_data.visible,
            input_data.current,
        )
        require_success(result, "Failed to add the layer")
        data = result.data or {}
        state = "shown" if data.get("visible") else "hidden"
        current = ", current" if data.get("current") else ""
        return {
            "status": "success",
            "message": f"Added layer {data.get('name')} ({state}{current})",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_drawing_layers() -> dict[str, Any]:
        """List the active drawing's layers: name, description, colour, shown, current.

        Needs: an active drawing. Read-only. Returns: `data` with `layers`
        (each `name`, `description`, `color`, `visible`, `printable`,
        `current`) and `count`.
        """
        require_capability(
            adapter,
            "list_drawing_layers",
            "The active adapter does not support list_drawing_layers.",
        )
        result = await adapter.list_drawing_layers()
        require_success(result, "Failed to list the layers")
        data = result.data or {}
        names = [layer.get("name") for layer in data.get("layers") or []]
        return {
            "status": "success",
            "message": f"{data.get('count')} layer(s): {', '.join(names) or 'none'}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_auxiliary_view(
        input_data: CreateAuxiliaryViewInput,
    ) -> dict[str, Any]:
        """Add an auxiliary view looking square onto a slanted edge of a drawing view.

        Give the parent `view` and a model point on a straight edge it shows
        (mm, as `list_edges` reports it, e.g. a chamfer's edge); the view is
        aligned to that edge's normal, so an inclined face shows true size.
        It goes on that normal, clear of the parent, unless `position_mm`
        (sheet mm) is given. Needs: an active drawing with the parent view (not
        a detail view). Changes: adds an auxiliary view. Returns: `data` with
        the view's `name`, `type` (auxiliary), `scale`, `parent`,
        `position_mm`, `outline_mm` and the sheet's `views`.

        Args:
            input_data: `view` and `edge_point_mm` are required; `label`,
                `flip` and `position_mm` are optional.

        Returns:
            dict[str, Any]: The auxiliary view, read back.
        """
        input_data = normalize_input(input_data, CreateAuxiliaryViewInput)
        require_capability(
            adapter,
            "create_auxiliary_view",
            "The active adapter does not support create_auxiliary_view; no view "
            "was added.",
        )
        result = await adapter.create_auxiliary_view(
            input_data.view,
            input_data.edge_point_mm,
            input_data.label,
            input_data.flip,
            input_data.position_mm,
        )
        require_success(result, "Failed to create the auxiliary view")
        return _view_reply(result, "auxiliary view")

    @mcp.tool()
    async def add_balloons(input_data: AddBalloonsInput) -> dict[str, Any]:
        """Balloon the components of a drawing view with their item numbers.

        SOLIDWORKS numbers the items itself (as a bill of materials would);
        no BOM table is needed. Needs: an active drawing with a view of an
        assembly (or a part). Changes: adds balloon notes to the view.
        Returns: `data` with the view, `balloons` (each `item`), their `count`
        and `balloons_in_view`. Ballooning a view whose components are all
        ballooned already is an error.

        Args:
            input_data: `view` is required; `layout` (square) and
                `ignore_multiple` (true) are optional.

        Returns:
            dict[str, Any]: The balloons added, read back.
        """
        input_data = normalize_input(input_data, AddBalloonsInput)
        require_capability(
            adapter,
            "add_balloons",
            "The active adapter does not support add_balloons; no balloons were added.",
        )
        result = await adapter.add_balloons(
            input_data.view, input_data.layout, input_data.ignore_multiple
        )
        require_success(result, "Failed to add balloons")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added {data.get('count')} balloon(s) to {data.get('view')}: "
            f"items {', '.join(b['item'] for b in data.get('balloons', []))}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def create_projected_view(
        input_data: CreateProjectedViewInput,
    ) -> dict[str, Any]:
        """Project a drawing view to its left, right, above or below, aligned with it.

        In third-angle projection the view to the right is the right side and
        the view above is the top; first angle swaps them. The view goes beside
        the parent unless `position_mm` (sheet mm, on that side) is given.
        Needs: an active drawing with the parent view. Changes: adds a
        projected view. Returns: `data` with the view's `name`, `type`,
        `scale`, `parent`, `position_mm`, `outline_mm` and the sheet's `views`.

        Args:
            input_data: `view` and `side` are required; `position_mm` is
                optional.

        Returns:
            dict[str, Any]: The projected view, read back.
        """
        input_data = normalize_input(input_data, CreateProjectedViewInput)
        require_capability(
            adapter,
            "create_projected_view",
            "The active adapter does not support create_projected_view; no view "
            "was added.",
        )
        result = await adapter.create_projected_view(
            input_data.view, input_data.side, input_data.position_mm
        )
        require_success(result, "Failed to create the projected view")
        return _view_reply(result, "projected view")

    def _layout_reply(result: AdapterResult[Any], what: str) -> dict[str, Any]:
        data = result.data or {}
        held = data.get("held_by_alignment") or []
        note = (
            f"; kept in line with its parent on {', '.join(held)} "
            "(break_alignment to free it)"
            if held
            else ""
        )
        return {
            "status": "success",
            "message": f"{what} {data.get('name')}: centre {data.get('position_mm')} "
            f"mm, scale {data.get('scale')}, {data.get('alignment')}{note}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def move_drawing_view(input_data: MoveDrawingViewInput) -> dict[str, Any]:
        """Move a drawing view so its centre is at a sheet point.

        Views projected from it move with it; a projected view stays in line
        with its parent unless `break_alignment` is set (the reply's
        `held_by_alignment` names the axes it was kept on). Needs: an active
        drawing with the view. Changes: the view's place on the sheet.
        Returns: `data` with the view read back and every view's centre in
        `views` (sheet mm).

        Args:
            input_data: `view` and `position_mm` are required.

        Returns:
            dict[str, Any]: The view, read back.
        """
        input_data = normalize_input(input_data, MoveDrawingViewInput)
        require_capability(
            adapter,
            "move_drawing_view",
            "The active adapter does not support move_drawing_view; the view was "
            "not moved.",
        )
        result = await adapter.move_drawing_view(
            input_data.view, input_data.position_mm, input_data.break_alignment
        )
        require_success(result, "Failed to move the view")
        return _layout_reply(result, "Moved")

    @mcp.tool()
    async def align_drawing_view(input_data: AlignDrawingViewInput) -> dict[str, Any]:
        """Line a drawing view up with another, or free it from its alignment.

        `horizontal` puts the view's centre at the other's height,
        `vertical` at its x; the view then stays in line when either moves.
        `none` removes the view's alignment. Needs: an active drawing with
        both views. Changes: the view's place and alignment. Returns: `data`
        with the view read back, `aligned_to` and `direction`.

        Args:
            input_data: `view` is required; `to_view` unless `direction` is
                `none`.

        Returns:
            dict[str, Any]: The view, read back.
        """
        input_data = normalize_input(input_data, AlignDrawingViewInput)
        require_capability(
            adapter,
            "align_drawing_view",
            "The active adapter does not support align_drawing_view; the view was "
            "not changed.",
        )
        result = await adapter.align_drawing_view(
            input_data.view, input_data.to_view, input_data.direction
        )
        require_success(result, "Failed to align the view")
        data = result.data or {}
        what = (
            f"Aligned ({data.get('direction')} with {data.get('aligned_to')})"
            if data.get("aligned_to")
            else "Freed"
        )
        return _layout_reply(result, what)

    @mcp.tool()
    async def set_view_scale(input_data: SetViewScaleInput) -> dict[str, Any]:
        """Give one drawing view its own scale, or put it back on the sheet's.

        `scale` is a ratio such as "2:1" or a number (0.5 is 1:2); "sheet"
        makes the view follow the sheet scale again (set_sheet_scale changes
        that). Needs: an active drawing with the view. Changes: the view's
        scale. Returns: `data` with the view read back and
        `uses_sheet_scale`.

        Args:
            input_data: `view` and `scale` are required.

        Returns:
            dict[str, Any]: The view, read back.
        """
        input_data = normalize_input(input_data, SetViewScaleInput)
        require_capability(
            adapter,
            "set_view_scale",
            "The active adapter does not support set_view_scale; the view was not "
            "changed.",
        )
        result = await adapter.set_view_scale(input_data.view, input_data.scale)
        require_success(result, "Failed to set the view scale")
        return _layout_reply(result, "Scaled")

    def _sheets_text(data: dict[str, Any]) -> str:
        return ", ".join(
            f"{x['name']}{'*' if x.get('current') else ''} "
            f"({x.get('paper_size')}, {x.get('scale')}, {len(x.get('views') or [])} view(s))"
            for x in data.get("sheets", [])
        )

    def _sheets_reply(result: AdapterResult[Any], what: str) -> dict[str, Any]:
        data = result.data or {}
        return {
            "status": "success",
            "message": f"{what}: {_sheets_text(data)} (* current)",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_sheets() -> dict[str, Any]:
        """List the sheets of the active drawing: size, scale, views, and which is current.

        The view and annotation tools work on the current sheet; switch with
        `activate_sheet`. Needs: an active drawing. Changes: nothing. Returns:
        `data` with `sheets` (each `name`, `current`, `paper_size`,
        `width_mm`, `height_mm`, `scale`, `projection`, `format_file`,
        `views`), `current` and `count`.
        """
        require_capability(
            adapter, "list_sheets", "The active adapter does not support list_sheets."
        )
        result = await adapter.list_sheets()
        require_success(result, "Failed to list the sheets")
        return _sheets_reply(result, f"{(result.data or {}).get('count')} sheet(s)")

    @mcp.tool()
    async def add_sheet(input_data: AddSheetInput) -> dict[str, Any]:
        """Add a sheet to the active drawing and make it current, for more views or parts.

        The paper size, scale and projection are the current sheet's unless
        given; a standard size loads its standard format (title block). New
        views go on the new sheet. Needs: an active drawing. Changes: adds a
        sheet. Returns: `data` with the new `sheet` and every `sheets` (as
        `list_sheets`).

        Args:
            input_data: All optional: `name`, `paper_size`, `scale`,
                `projection`.

        Returns:
            dict[str, Any]: The sheets, read back.
        """
        input_data = normalize_input(input_data, AddSheetInput)
        require_capability(
            adapter,
            "add_sheet",
            "The active adapter does not support add_sheet; no sheet was added.",
        )
        result = await adapter.add_sheet(
            input_data.name,
            input_data.paper_size,
            input_data.scale,
            input_data.projection,
        )
        require_success(result, "Failed to add the sheet")
        new = ((result.data or {}).get("sheet") or {}).get("name")
        return _sheets_reply(result, f"Added {new}")

    @mcp.tool()
    async def activate_sheet(input_data: SheetNameInput) -> dict[str, Any]:
        """Make a sheet of the active drawing current, so new views and notes go on it.

        Needs: an active drawing with the sheet. Changes: the current sheet.
        Returns: `data` with the `sheets` (as `list_sheets`) and `current`.

        Args:
            input_data: `name` (from `list_sheets`) is required.

        Returns:
            dict[str, Any]: The sheets, read back.
        """
        input_data = normalize_input(input_data, SheetNameInput)
        require_capability(
            adapter,
            "activate_sheet",
            "The active adapter does not support activate_sheet.",
        )
        result = await adapter.activate_sheet(input_data.name)
        require_success(result, "Failed to activate the sheet")
        return _sheets_reply(result, f"Now on {(result.data or {}).get('current')}")

    @mcp.tool()
    async def delete_sheet(input_data: SheetNameInput) -> dict[str, Any]:
        """Delete a sheet of the active drawing, with the views on it.

        The only sheet can't be deleted. Needs: an active drawing with the
        sheet. Changes: removes the sheet and its views. Returns: `data` with
        `deleted`, `views_removed` and the `sheets` left.

        Args:
            input_data: `name` (from `list_sheets`) is required.

        Returns:
            dict[str, Any]: The sheets left.
        """
        input_data = normalize_input(input_data, SheetNameInput)
        require_capability(
            adapter,
            "delete_sheet",
            "The active adapter does not support delete_sheet; no sheet was deleted.",
        )
        result = await adapter.delete_sheet(input_data.name)
        require_success(result, "Failed to delete the sheet")
        data = result.data or {}
        removed = len(data.get("views_removed") or [])
        return _sheets_reply(
            result, f"Deleted {data.get('deleted')} and {removed} view(s); left"
        )

    @mcp.tool()
    async def rename_sheet(input_data: RenameSheetInput) -> dict[str, Any]:
        """Rename a sheet of the active drawing.

        The new name must not be another sheet's. Needs: an active drawing
        with the sheet. Changes: the sheet's name. Returns: `data` with
        `renamed`, `name` and the `sheets`.

        Args:
            input_data: `name` and `new_name` are required.

        Returns:
            dict[str, Any]: The sheets, read back.
        """
        input_data = normalize_input(input_data, RenameSheetInput)
        require_capability(
            adapter,
            "rename_sheet",
            "The active adapter does not support rename_sheet; nothing was done.",
        )
        result = await adapter.rename_sheet(input_data.name, input_data.new_name)
        require_success(result, "Failed to rename the sheet")
        data = result.data or {}
        return _sheets_reply(
            result, f"Renamed {data.get('renamed')} to {data.get('name')}; sheets"
        )

    @mcp.tool()
    async def reorder_sheets(input_data: ReorderSheetsInput) -> dict[str, Any]:
        """Put the active drawing's sheets in a new order.

        Name every sheet once, in the order wanted (`list_sheets` gives the
        names). Needs: an active drawing. Changes: the sheet order. Returns:
        `data` with the `sheets` in their new order.

        Args:
            input_data: `order` is required.

        Returns:
            dict[str, Any]: The sheets, read back.
        """
        input_data = normalize_input(input_data, ReorderSheetsInput)
        require_capability(
            adapter,
            "reorder_sheets",
            "The active adapter does not support reorder_sheets; nothing was done.",
        )
        result = await adapter.reorder_sheets(input_data.order)
        require_success(result, "Failed to reorder the sheets")
        return _sheets_reply(result, "Sheets now")

    @mcp.tool()
    async def add_general_table(input_data: AddGeneralTableInput) -> dict[str, Any]:
        """Add a general table to the current drawing sheet, filled with the given cell texts.

        For a parts list, cut list, hole schedule or notes table written by
        hand: give the rows (all the same length) and the sheet point of the
        top-left corner. Every cell is read back. Needs: an active drawing.
        Changes: adds a table. Returns: `data` with `rows`, `columns`,
        `position_mm` and `cells`.

        Args:
            input_data: `rows` and `position_mm` are required.

        Returns:
            dict[str, Any]: The table, read back.
        """
        input_data = normalize_input(input_data, AddGeneralTableInput)
        require_capability(
            adapter,
            "add_general_table",
            "The active adapter does not support add_general_table; nothing was done.",
        )
        result = await adapter.add_general_table(
            input_data.rows, input_data.position_mm
        )
        require_success(result, "Failed to add the table")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added a {data.get('rows')} x {data.get('columns')} table at "
            f"{data.get('position_mm')} mm",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def edit_drawing_annotation(
        input_data: EditDrawingAnnotationInput,
    ) -> dict[str, Any]:
        """Change a drawing note's text, a dimension's prefix, suffix or callouts, or move either on the sheet.

        Move one named annotation with `x_mm` and `y_mm` or `position_mm`.
        Moves return `old_position_mm` and `new_position_mm` in sheet coordinates.
        Name it as `analyze_drawing_annotations` lists it. A dimension's value
        follows the model: change it there with `set_dimension`. The sheet
        format's own items are left to `update_title_block`. Needs: an
        active drawing. Changes: the annotation. Returns: `data` with `view`,
        `name`, `type`, `position_mm` and `text` (a note) or
        `dimension_text`, read back.

        Args:
            input_data: `name` and at least one change; `view` when views
                share the name.

        Returns:
            dict[str, Any]: The annotation, read back.
        """
        input_data = normalize_input(input_data, EditDrawingAnnotationInput)
        require_capability(
            adapter,
            "edit_drawing_annotation",
            "The active adapter does not support edit_drawing_annotation; nothing "
            "was changed.",
        )
        result = await adapter.edit_drawing_annotation(
            input_data.name,
            input_data.view,
            input_data.text,
            input_data.position_mm,
            input_data.dimension_text(),
        )
        require_success(result, "Failed to edit the annotation")
        data = result.data or {}
        if data.get("text") is not None:
            what = f"text {data['text']!r}"
        else:
            parts = {k: v for k, v in (data.get("dimension_text") or {}).items() if v}
            what = ", ".join(f"{k} {v!r}" for k, v in parts.items()) or "no extra text"
        return {
            "status": "success",
            "message": f"{data.get('name')} in {data.get('view')}: {what}, at "
            f"{data.get('position_mm')} mm",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def delete_drawing_annotation(
        input_data: DeleteDrawingAnnotationInput,
    ) -> dict[str, Any]:
        """Delete a note, dimension or other annotation from the active drawing.

        Name it as `analyze_drawing_annotations` lists it. Needs: an active
        drawing. Changes: deletes it. Returns: `data` with `deleted`,
        `count` and the `annotations` left.

        Args:
            input_data: `name` is required; `view` when views share the name.

        Returns:
            dict[str, Any]: What was deleted and what is left.
        """
        input_data = normalize_input(input_data, DeleteDrawingAnnotationInput)
        require_capability(
            adapter,
            "delete_drawing_annotation",
            "The active adapter does not support delete_drawing_annotation; "
            "nothing was deleted.",
        )
        result = await adapter.delete_drawing_annotation(
            input_data.name, input_data.view
        )
        require_success(result, "Failed to delete the annotation")
        data = result.data or {}
        gone = data.get("deleted") or {}
        return {
            "status": "success",
            "message": f"Deleted {gone.get('type')} {gone.get('name')} from "
            f"{gone.get('view')}; {data.get('count')} annotation(s) left",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def set_drawing_view_exploded(
        input_data: SetDrawingViewExplodedInput,
    ) -> dict[str, Any]:
        """Show an assembly drawing view exploded, or collapse it.

        The view shows the exploded view of the configuration it displays,
        so the assembly needs one (`add_explode_step`, saved) first. Needs:
        an active drawing with the view. Changes: how the view is shown.
        Returns: `data` with `view`, `exploded`, `scale`, `outline_mm` and
        `outline_before_mm` (an explode step of d mm widens it d x scale).

        Args:
            input_data: `view` is required; `exploded` defaults to true.

        Returns:
            dict[str, Any]: The view's state, read back.
        """
        input_data = normalize_input(input_data, SetDrawingViewExplodedInput)
        require_capability(
            adapter,
            "set_drawing_view_exploded",
            "The active adapter does not support set_drawing_view_exploded; "
            "nothing was changed.",
        )
        result = await adapter.set_drawing_view_exploded(
            input_data.view, input_data.exploded
        )
        require_success(result, "Failed to change the view")
        data = result.data or {}
        state = "exploded" if data.get("exploded") else "collapsed"
        return {
            "status": "success",
            "message": f"View {data.get('view')} {state}; outline "
            f"{data.get('outline_mm')} mm",
            "data": data,
            "execution_time": result.execution_time,
        }

    def _revisions_reply(result: AdapterResult[Any], what: str) -> dict[str, Any]:
        data = result.data or {}
        rows = "; ".join(
            f"{r.get('revision')} {r.get('description') or ''} ({r.get('date')})".strip()
            for r in data.get("revisions", [])
        )
        return {
            "status": "success",
            "message": f"{what}: {rows or 'no revisions'}; current "
            f"{data.get('current')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_surface_finish(input_data: AddSurfaceFinishInput) -> dict[str, Any]:
        """Attach a surface finish symbol (roughness Ra, machining, method) to an edge of a drawing view.

        Give the view and a model point on the edge of the surface (as
        `add_dimension` takes points); the symbol is attached to that edge.
        `machining` is 'required' (material removed), 'prohibited' or 'any'.
        Needs: an active drawing with the view (not a detail view). Changes:
        adds the symbol. Returns: `data` with the symbol read back (`view`,
        `machining`, `roughness`, `roughness_min`, `method`, `allowance`,
        `sampling_length`, `attached`) and the view's
        `surface_finish_count`.

        Args:
            input_data: `view`, `edge_point_mm` and `roughness` are required.

        Returns:
            dict[str, Any]: The symbol, read back.
        """
        input_data = normalize_input(input_data, AddSurfaceFinishInput)
        require_capability(
            adapter,
            "add_surface_finish",
            "The active adapter does not support add_surface_finish; nothing was "
            "added.",
        )
        result = await adapter.add_surface_finish(
            input_data.view,
            input_data.edge_point_mm,
            input_data.roughness,
            input_data.roughness_min,
            input_data.machining,
            input_data.method,
            input_data.allowance,
            input_data.sampling_length,
        )
        require_success(result, "Failed to add the surface finish symbol")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Added surface finish Ra {data.get('roughness')} "
            f"(machining {data.get('machining')}"
            + (f", {data['method']}" if data.get("method") else "")
            + f") on {data.get('view')}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_revisions() -> dict[str, Any]:
        """List the revision table of the active drawing's current sheet.

        Needs: an active drawing. Changes: nothing. Returns: `data` with
        `revisions` (each `revision`, `description`, `date`, `approved`,
        `zone`), `current` (the last revision), `count` and `table` (false
        when the sheet has no revision table).
        """
        require_capability(
            adapter,
            "list_revisions",
            "The active adapter does not support list_revisions.",
        )
        result = await adapter.list_revisions()
        require_success(result, "Failed to read the revision table")
        return _revisions_reply(
            result, f"{(result.data or {}).get('count')} revision(s)"
        )

    @mcp.tool()
    async def add_revision(input_data: AddRevisionInput) -> dict[str, Any]:
        """Add a revision to the revision table of the active drawing's current sheet.

        The table is made the first time. `revision` defaults to the next
        label (A first) and `date` to today. A label already in the table is
        refused. Needs: an active drawing. Changes: adds a row (and the table).
        Returns: `data` with `added`, every `revisions` row, `current`,
        `count` and `table_created`.

        Args:
            input_data: `description` is required; `revision`, `date`
                (YYYY-MM-DD) and `approved` are optional.

        Returns:
            dict[str, Any]: The revision table, read back.
        """
        input_data = normalize_input(input_data, AddRevisionInput)
        require_capability(
            adapter,
            "add_revision",
            "The active adapter does not support add_revision; nothing was added.",
        )
        result = await adapter.add_revision(
            input_data.description,
            input_data.revision,
            input_data.date,
            input_data.approved,
        )
        require_success(result, "Failed to add the revision")
        added = ((result.data or {}).get("added") or {}).get("revision")
        return _revisions_reply(result, f"Added revision {added}")

    @mcp.tool()
    async def update_sheet_format(input_data: UpdateSheetFormatInput) -> dict[str, Any]:
        """Set the active drawing's paper size, scale, projection angle or sheet format.

        A standard size (A3, B, ...) loads its standard sheet format with a
        title block; 'custom' takes width_mm and height_mm and has none; a
        `format_file` brings its own size. What is left out stays as it is;
        the views follow the sheet scale. Needs: an active drawing. Changes:
        the sheet. Returns: `data` with `paper_size`, `width_mm`, `height_mm`,
        `scale`, `projection` and `format_file` read back, and `previous`.

        Args:
            input_data: Any of `paper_size` (with `width_mm`/`height_mm` for
                custom), `scale`, `projection` and `format_file`.

        Returns:
            dict[str, Any]: The sheet, read back.
        """
        input_data = normalize_input(input_data, UpdateSheetFormatInput)
        require_capability(
            adapter,
            "update_sheet_format",
            "The active adapter does not support update_sheet_format; the sheet "
            "was not changed.",
        )
        result = await adapter.update_sheet_format(
            input_data.paper_size,
            input_data.width_mm,
            input_data.height_mm,
            input_data.scale,
            input_data.projection,
            input_data.format_file,
        )
        require_success(result, "Failed to set up the sheet")
        data = result.data or {}
        return {
            "status": "success",
            "message": f"Sheet {data.get('paper_size')} ({data.get('width_mm')} x "
            f"{data.get('height_mm')} mm), scale {data.get('scale')}, "
            f"{data.get('projection')} angle",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def auto_dimension_view(input_data: AutoDimensionViewInput) -> dict[str, Any]:
        """Dimension one drawing view automatically (baseline, chain or ordinate).

        SOLIDWORKS dimensions every edge it can in the view; read the values
        back from `data`. For the model's own design dimensions use
        `insert_model_dimensions`. Needs: an active drawing with the view.
        Changes: adds dimensions to the view. Returns: `data` with the
        dimensions `added` (each `name`, `kind`, `value`, `text`), `count` and
        `dimensions_in_view`.

        Args:
            input_data: `view` is required; `scheme` (baseline) is optional.

        Returns:
            dict[str, Any]: The dimensions added.
        """
        input_data = normalize_input(input_data, AutoDimensionViewInput)
        require_capability(
            adapter,
            "auto_dimension_view",
            "The active adapter does not support auto_dimension_view; no "
            "dimensions were added.",
        )
        result = await adapter.auto_dimension_view(input_data.view, input_data.scheme)
        require_success(result, "Failed to auto-dimension the view")
        data = result.data or {}
        values = ", ".join(str(d.get("text")) for d in data.get("added") or [])
        return {
            "status": "success",
            "message": f"Added {data.get('count', 0)} dimensions to {data.get('view')}: "
            f"{values}",
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def check_drawing_standards(input_data: dict[str, Any]) -> dict[str, Any]:
        """Check the active drawing against a drafting standard and score it.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. SolidWorks
        Design Checker does this today. Read-only. Returns: once available, the findings
        under `data`.

        Args:
            input_data: A mapping with the `standard` to check against.

        Returns:
            dict[str, Any]: The findings, or a `not_supported` error.
        """
        raise UnsupportedOperationError(
            "No adapter capability exists for checking drafting "
            "standards compliance; check_drawing_standards cannot "
            "inspect the drawing, so no compliance score was "
            "computed. Use SolidWorks Design Checker for this."
        )

    @mcp.tool()
    async def create_technical_drawing(
        input_data: DrawingCreationInput,
    ) -> dict[str, Any]:
        """Place a model's three standard views (front, top and side) on the active drawing sheet in one call.

        Use it to start a drawing's views quickly; for one view, use
        `create_drawing_view`, and to create and save a complete drawing from a model
        file, use `generate_drawing_package`. Views are laid out in third-angle
        projection. The template, sheet size, title and output path fields are not used
        yet. Needs: an open, active drawing and the model file on disk. Changes: adds
        three views to the sheet. Returns: `data` with `views` (the names added),
        `model_path`, `projection` and the view counts.

        Args:
            input_data: The model to draw. Give `model_file`; the other fields have
                defaults and are not used yet.

        Returns:
            dict[str, Any]: The views added.
        """
        require_capability(
            adapter,
            "create_technical_drawing",
            "Active adapter does not support create_technical_drawing; "
            "no drawing was created.",
        )
        result = await adapter.create_technical_drawing(input_data.model_dump())
        require_success(result, "Failed to create technical drawing")
        return {
            "status": "success",
            "message": "Technical drawing created successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_drawing_view(input_data: DrawingViewInput) -> dict[str, Any]:
        """Place one named view of a part or assembly on the active drawing sheet; the same as `create_drawing_view`.

        Prefer `create_drawing_view`; this tool reaches the same code and is kept for
        existing callers. It only adds views: `operation` values to update or remove a
        view are not acted on. Needs: an open, active drawing and the model file on
        disk. Changes: adds a view to the sheet. Returns: `data` with the view's `name`,
        `orientation`, `position`, `scale` as read back and the view counts.

        Args:
            input_data: The view. Give `model_file` and `view_type` (front, back, left, right, top, bottom, isometric (iso), trimetric, dimetric or current);
                `position` ([x, y] mm on the sheet) has a default, and without `scale`
                ("1:2" or 0.5) the view follows the sheet's.

        Returns:
            dict[str, Any]: The placed view.
        """
        require_capability(
            adapter,
            "add_drawing_view",
            "Active adapter does not support add_drawing_view; no view was added.",
        )
        result = await adapter.add_drawing_view(input_data.model_dump())
        require_success(result, "Failed to add drawing view")
        return {
            "status": "success",
            "message": "Drawing view added successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def add_annotation(input_data: AnnotationInput) -> dict[str, Any]:
        """Add an annotation (a note, balloon or surface-finish symbol) to the active drawing.

        Not available yet: no adapter implements it, so every call returns an error with
        `error_type: "not_supported"`. It is planned for a future release. For a text
        note today, use `add_note`; for GD&T, use `add_gtol` and `add_datum_tag`.
        Changes: once available, adds the annotation. Returns: once available, the
        annotation under `data`.

        Args:
            input_data: The annotation. `annotation_type` and `text` are required;
                the position and font fields have defaults.

        Returns:
            dict[str, Any]: The annotation, or a `not_supported` error.
        """
        require_capability(
            adapter,
            "add_annotation",
            "Active adapter does not support add_annotation; no annotation was added.",
        )
        result = await adapter.add_annotation(input_data.model_dump())
        require_success(result, "Failed to add annotation")
        return {
            "status": "success",
            "message": "Annotation added successfully",
            "data": result.data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def update_title_block(input_data: UpdateTitleBlockInput) -> dict[str, Any]:
        """Fill in the title block: title, drawing number, drawn/checked/approved by, date, revision, company.

        Each field is written as the property the standard title blocks read
        and read back; `title` goes to the model's Description (the part
        changes and needs saving). The reply says which sheet notes show each
        field; a field shown nowhere (`not_shown`) needs a format that reads
        it (update_sheet_format with a standard size). Needs: an active
        drawing (a view of the model for `title`). Changes: the properties.
        Returns: `data` with `fields` (each `property`, `on`, `value`,
        `shown`), `model_changed` and `not_shown`.

        Args:
            input_data: At least one field.

        Returns:
            dict[str, Any]: The fields, read back.
        """
        input_data = normalize_input(input_data, UpdateTitleBlockInput)
        require_capability(
            adapter,
            "update_title_block",
            "The active adapter does not support update_title_block; the title "
            "block was not changed.",
        )
        result = await adapter.update_title_block(input_data.fields())
        require_success(result, "Failed to update the title block")
        data = result.data or {}
        fields = ", ".join(
            f"{k} {v.get('value')!r}" for k, v in (data.get("fields") or {}).items()
        )
        hidden = data.get("not_shown") or []
        return {
            "status": "success",
            "message": f"Title block: {fields}"
            + (f"; not shown on this sheet: {', '.join(hidden)}" if hidden else ""),
            "data": data,
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def list_drawing_views() -> dict[str, Any]:
        """List the views on the active drawing, by name.

        Use it before `auto_center_marks`, `insert_model_dimensions` or any tool that
        takes a view name. Needs: an open, active drawing. Read-only. Returns: `views`
        (names, sheet formats left out) and `count`.
        """
        result = await adapter.list_drawing_views()
        require_success(result, context="Failed to list drawing views")
        views = list(result.data or [])
        return {
            "status": "success",
            "message": (
                f"{len(views)} view(s): {', '.join(views)}"
                if views
                else "The drawing has no views"
            ),
            "views": views,
            "count": len(views),
            "execution_time": result.execution_time,
        }

    @mcp.tool()
    async def auto_center_marks(
        input_data: AutoCenterMarksInput,
    ) -> dict[str, Any]:
        """Insert centre marks on the holes, slots and (optionally) fillets of one drawing view.

        Use it after placing views, before dimensioning holes. Adding none is still a
        success: the view may have no unmarked circular edges. Needs: an open drawing
        with the named view (see `list_drawing_views`). Changes: adds centre-mark
        annotations to the view. Returns: `data` with `center_marks_added` and the
        counts before and after.

        Args:
            input_data: The view. `view_name` is required; `mark_holes` and
                `mark_slots` default to on, `mark_fillets` to off.

        Returns:
            dict[str, Any]: The marks added.
        """
        require_capability(
            adapter,
            "auto_center_marks",
            "Active adapter does not support auto_center_marks; "
            "no centre marks were inserted.",
        )
        input_data = normalize_input(input_data, AutoCenterMarksInput)
        result = await adapter.auto_center_marks(
            input_data.view_name,
            input_data.mark_holes,
            input_data.mark_fillets,
            input_data.mark_slots,
        )
        require_success(result, context="Failed to insert centre marks")
        data = result.data if isinstance(result.data, dict) else {}
        added = data.get("center_marks_added")
        return {
            "status": "success",
            "message": (
                f"Inserted {added} centre mark(s) on {input_data.view_name}"
                if isinstance(added, int)
                else f"Ran centre-mark insertion on {input_data.view_name}"
            ),
            "data": data,
            "execution_time": result.execution_time,
        }

    tool_count = 41  # Number of tools registered
    return tool_count
