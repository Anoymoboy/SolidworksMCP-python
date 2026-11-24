"""One-off: create_filled_surface curvature_control and optimize_surface (D5)."""
from pathlib import Path

ROOT = Path("src/solidworks_mcp")
A = ROOT / "adapters"

OLD_SIG = '''    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
    ) -> AdapterResult[dict[str, Any]]:'''
NEW_SIG = '''    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:'''


def patch(path: Path, pairs: list[tuple[str, str]]) -> None:
    t = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert t.count(old) == 1, (path.name, old[:80], t.count(old))
        t = t.replace(old, new, 1)
    path.write_text(t, encoding="utf-8")


patch(A / "base.py", [
    (OLD_SIG, NEW_SIG),
    ("            edge_points_mm (list[list[float]]): see the ``create_filled_surface`` tool.\n",
     "            edge_points_mm (list[list[float]]): see the ``create_filled_surface`` tool.\n"
     "            curvature_control (str): see the ``create_filled_surface`` tool.\n"
     "            optimize_surface (bool): see the ``create_filled_surface`` tool.\n"),
])
patch(A / "circuit_breaker.py", [
    (OLD_SIG, NEW_SIG),
    ('''            lambda: self.adapter.create_filled_surface(edge_points_mm),
            input_dict={"edge_points_mm": edge_points_mm},''',
     '''            lambda: self.adapter.create_filled_surface(
                edge_points_mm, curvature_control, optimize_surface
            ),
            input_dict={
                "edge_points_mm": edge_points_mm,
                "curvature_control": curvature_control,
                "optimize_surface": optimize_surface,
            },'''),
])
patch(A / "connection_pool.py", [
    (OLD_SIG, NEW_SIG),
    ("            lambda adapter: adapter.create_filled_surface(edge_points_mm),",
     "            lambda adapter: adapter.create_filled_surface(\n"
     "                edge_points_mm, curvature_control, optimize_surface\n            ),"),
])
patch(A / "mock_surfacing.py", [
    ('''    async def create_filled_surface(
        self, edge_points_mm: list[list[float]]
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a filled patch."""
        problem = check_points(edge_points_mm, 1, "edge_points_mm")''',
     '''    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Mock: a filled patch (curvature control is checked, not modelled)."""
        problem = check_points(edge_points_mm, 1, "edge_points_mm") or check_choice(
            curvature_control, FILL_CONTROLS, "curvature_control"
        )'''),
])
t = (A / "mock_surfacing.py").read_text(encoding="utf-8")
t = t.replace("from .solidworks.surface_edits import (\n", "from .solidworks.surface_edits import (\n    FILL_CONTROLS,\n", 1)
if "    check_choice,\n" not in t:
    t = t.replace("    check_boundary,\n", "    check_boundary,\n    check_choice,\n", 1)
(A / "mock_surfacing.py").write_text(t, encoding="utf-8")

E = A / "solidworks" / "surface_edits.py"
patch(E, [
    ('''    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
    ) -> AdapterResult[dict[str, Any]]:
        """Patch a boundary of edges with a filled surface; see base."""
        problem = check_points(edge_points_mm, 1, "edge_points_mm")
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_edges(model, edge_points_mm, 1)
            _flag(model.FeatureManager, "InsertFillSurface2").InsertFillSurface2(
                1,  # Resolutions
                0,  # Options
                None,  # VPatchBoundaries
                None,  # VCurvatureControlType
                None,  # VFaces
                None,  # VConstraintCurves
            )''', '''    async def create_filled_surface(
        self,
        edge_points_mm: list[list[float]],
        curvature_control: str = "contact",
        optimize_surface: bool = False,
    ) -> AdapterResult[dict[str, Any]]:
        """Patch a boundary of edges with a filled surface; see base."""
        problem = check_points(edge_points_mm, 1, "edge_points_mm") or check_choice(
            curvature_control, FILL_CONTROLS, "curvature_control"
        )
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            self._sf_select_edges(model, edge_points_mm, 1)
            controls = _int_array(
                [FILL_CONTROLS[curvature_control]] * len(edge_points_mm)
            )
            _flag(model.FeatureManager, "InsertFillSurface2").InsertFillSurface2(
                1,  # Resolutions
                FILL_OPTIMIZE if optimize_surface else 0,  # Options
                None,  # VPatchBoundaries
                controls,  # VCurvatureControlType, one per edge
                None,  # VFaces
                None,  # VConstraintCurves
            )'''),
])
t = E.read_text(encoding="utf-8")
anchor = "\nclass "
i = t.index(anchor)
t = t[:i] + '''

#: ``swContactType_e`` for each fill boundary edge.
FILL_CONTROLS = {"contact": 0, "tangent": 1, "curvature": 2}

#: ``swFeatureFillSurfaceOptions_e.swOptimizeSurface``.
FILL_OPTIMIZE = 1


def _int_array(values: list[int]) -> Any:
    """A ``VT_ARRAY | VT_I4`` VARIANT (a plain list off Windows)."""
    try:
        import pythoncom
        import win32com.client as win32com_client
    except ImportError:
        return list(values)
    return win32com_client.VARIANT(pythoncom.VT_ARRAY | pythoncom.VT_I4, list(values))
''' + t[i:]
E.write_text(t, encoding="utf-8")

T = ROOT / "tools" / "surfacing.py"
patch(T, [
    ('''    edge_points_mm: list[list[float]] = Field(
        min_length=1,
        description=f"A point on each edge of the loop to patch, {_POINT}.",
    )


class ThickenSurfaceInput(CompatInput):''', '''    edge_points_mm: list[list[float]] = Field(
        min_length=1,
        description=f"A point on each edge of the loop to patch, {_POINT}.",
    )
    curvature_control: Literal["contact", "tangent", "curvature"] = Field(
        default="contact",
        description="How the patch meets the faces along every boundary edge.",
    )
    optimize_surface: bool = Field(
        default=False, description="Optimize the patch (a simpler, smoother surface)."
    )


class ThickenSurfaceInput(CompatInput):'''),
    ('''        result = await adapter.create_filled_surface(input_data.edge_points_mm)''',
     '''        result = await adapter.create_filled_surface(
            input_data.edge_points_mm,
            input_data.curvature_control,
            input_data.optimize_surface,
        )'''),
])
print("ok")
