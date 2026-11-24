"""One-off: create_sweep (solid) takes profile, guides and orientation."""
from pathlib import Path


def patch(path: str, pairs: list[tuple[str, str]]) -> None:
    p = Path(path)
    t = p.read_text(encoding="utf-8")
    for o, n in pairs:
        assert t.count(o) == 1, (path, o[:70], t.count(o))
        t = t.replace(o, n, 1)
    p.write_text(t, encoding="utf-8")


patch("src/solidworks_mcp/adapters/base.py", [(
    '''        twist_angle (float): The twist angle value.
    """

    path: str
    twist_along_path: bool = False
    twist_angle: float = 0.0
    merge_result: bool = True
''', '''        twist_angle (float): The twist angle value.
        profile (str | None): The profile sketch; the last sketch drawn
            that is not the path when omitted.
        guide_curves (list[str] | None): Guide sketches or curves.
        guide_edge_points_mm (list[list[float]] | None): A point on each
            model edge used as a guide, in mm.
        orientation (str): How the profile turns (``follow_path``,
            ``keep_normal_constant``, ``follow_path_and_first_guide``,
            ``follow_first_and_second_guide``); ignored with a twist.
    """

    path: str
    twist_along_path: bool = False
    twist_angle: float = 0.0
    merge_result: bool = True
    profile: str | None = None
    guide_curves: list[str] | None = None
    guide_edge_points_mm: list[list[float]] | None = None
    orientation: str = "follow_path"
''')])

patch("src/solidworks_mcp/adapters/solidworks/features.py", [
    ('''    if not getattr(params, "path", None):
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Sweep requires a 'path' sketch name",
        )

    def _sweep_operation() -> SolidWorksFeature:''', '''    if not getattr(params, "path", None):
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error="Sweep requires a 'path' sketch name",
        )
    from .surfacing import SWEEP_ORIENTATIONS, check_sweep

    problem = check_sweep(
        params.guide_curves, params.guide_edge_points_mm, params.orientation
    )
    if problem:
        return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)

    def _sweep_operation() -> SolidWorksFeature:'''),
    ('''        profile_name = None
        last = getattr(adapter, "_last_sketch_name", None)
        if last and last != path_name and last in sketch_names:
            profile_name = last''', '''        profile_name = params.profile
        last = getattr(adapter, "_last_sketch_name", None)
        if profile_name is None and last and last != path_name and last in sketch_names:
            profile_name = last'''),
    ('''        if not _select_named_feature(adapter, path_name, 4, True):
            raise Exception(f"Failed to select sweep path: {path_name}")

        twist = bool(getattr(params, "twist_along_path", False))
        twist_angle_deg = float(getattr(params, "twist_angle", 0.0))
        # swTwistControlType_e: 0 = follow path, 8 = constant twist along path.
        twist_ctrl = 8 if twist else 0''', '''        if not _select_named_feature(adapter, path_name, 4, True):
            raise Exception(f"Failed to select sweep path: {path_name}")
        for guide in params.guide_curves or []:
            if not _select_named_feature(adapter, guide, 2, True):
                raise Exception(f"Failed to select guide curve: {guide}")
        for point in params.guide_edge_points_mm or []:
            x, y, z = (v / 1000.0 for v in point)
            if not _select_edge_by_coord(adapter, x, y, z, True, 2):
                raise Exception(f"No model edge at {point} mm to use as a guide")

        twist = bool(getattr(params, "twist_along_path", False))
        twist_angle_deg = float(getattr(params, "twist_angle", 0.0))
        # swTwistControlType_e: 8 = constant twist along path; otherwise the
        # orientation (0 follow path, 1 keep normal constant, 2-3 guides).
        twist_ctrl = 8 if twist else SWEEP_ORIENTATIONS[params.orientation]'''),
    ('''                "twist_angle": twist_angle_deg,
                "merge_result": bool(getattr(params, "merge_result", True)),
            },
            properties={"created": datetime.now().isoformat()},''', '''                "twist_angle": twist_angle_deg,
                "merge_result": bool(getattr(params, "merge_result", True)),
                "guide_curves": list(params.guide_curves or []),
                "guide_edges": len(params.guide_edge_points_mm or []),
                "orientation": params.orientation,
            },
            properties={"created": datetime.now().isoformat()},'''),
])

patch("src/solidworks_mcp/adapters/mock_adapter.py", [(
    '''        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        feature_id = f"Boss-Sweep{len(self._features) + 1}"''', '''        if not self._current_model:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        from .solidworks.surfacing import check_sweep

        problem = check_sweep(
            params.guide_curves, params.guide_edge_points_mm, params.orientation
        )
        if problem:
            return AdapterResult(status=AdapterResultStatus.ERROR, error=problem)

        await asyncio.sleep(self._delays["feature_operation"])
        self._operation_count += 1

        feature_id = f"Boss-Sweep{len(self._features) + 1}"''')])

patch("src/solidworks_mcp/tools/modeling.py", [
    ('''    merge_result: bool = Field(default=True, description="Merge with existing geometry")


class CreateLoftInput(BaseModel):''', '''    merge_result: bool = Field(default=True, description="Merge with existing geometry")
    profile: str | None = Field(
        default=None,
        description=(
            "The closed profile sketch; by default the last sketch drawn "
            "that is not the path."
        ),
    )
    guide_curves: list[str] | None = Field(
        default=None,
        description="Guide sketches or curves the profile follows (they must touch it).",
    )
    guide_edge_points_mm: list[list[float]] | None = Field(
        default=None,
        description="Model edges used as guides: a point on each, [x, y, z] in mm.",
    )
    orientation: Literal[
        "follow_path",
        "keep_normal_constant",
        "follow_path_and_first_guide",
        "follow_first_and_second_guide",
    ] = Field(
        default="follow_path",
        description="How the profile turns along the path; ignored with a twist.",
    )


class CreateLoftInput(BaseModel):'''),
    ('''            twist_angle=input_data.twist_angle,
            merge_result=input_data.merge_result,
        )
        result = await adapter.create_sweep(params)''', '''            twist_angle=input_data.twist_angle,
            merge_result=input_data.merge_result,
            profile=input_data.profile,
            guide_curves=input_data.guide_curves,
            guide_edge_points_mm=input_data.guide_edge_points_mm,
            orientation=input_data.orientation,
        )
        result = await adapter.create_sweep(params)'''),
    ('''        the sketch you closed last that isn't the path. Needs: an open part with both''',
     '''        the sketch you closed last that isn't the path, or `profile`. Guides
        (`guide_curves`, or model edges by `guide_edge_points_mm`) stretch the
        profile where they touch it, e.g. a handle that widens to the middle.
        Needs: an open part with both'''),
])
print("ok")
