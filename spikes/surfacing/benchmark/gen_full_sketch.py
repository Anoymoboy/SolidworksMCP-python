"""One-off: add_arc direction and add_ellipse angle_deg through every adapter layer."""
from pathlib import Path

ROOT = Path("src/solidworks_mcp/adapters")


def patch(path: Path, pairs: list[tuple[str, str]]) -> None:
    t = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert t.count(old) == 1, (path.name, old[:70], t.count(old))
        t = t.replace(old, new, 1)
    path.write_text(t, encoding="utf-8")


ARC_SIG = '''        end_x: float,
        end_y: float,
    ) -> AdapterResult[str]:'''
ARC_SIG_NEW = '''        end_x: float,
        end_y: float,
        direction: str = "counterclockwise",
    ) -> AdapterResult[str]:'''
ELL_SIG = '''        major_axis: float,
        minor_axis: float,
    ) -> AdapterResult[str]:'''
ELL_SIG_NEW = '''        major_axis: float,
        minor_axis: float,
        angle_deg: float = 0.0,
    ) -> AdapterResult[str]:'''

# base: signatures + docstrings
patch(ROOT / "base.py", [
    (ARC_SIG + '''
        """Add an arc to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            start_x (float): The start x value.
            start_y (float): The start y value.
            end_x (float): The end x value.
            end_y (float): The end y value.
''', ARC_SIG_NEW + '''
        """Add an arc to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            start_x (float): The start x value.
            start_y (float): The start y value.
            end_x (float): The end x value.
            end_y (float): The end y value.
            direction (str): ``counterclockwise`` (default) or ``clockwise``,
                the way the arc runs from start to end around its centre.
'''),
    (ELL_SIG + '''
        """Add an ellipse to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            major_axis (float): The major axis value.
            minor_axis (float): The minor axis value.
''', ELL_SIG_NEW + '''
        """Add an ellipse to the current sketch.

        Args:
            center_x (float): The center x value.
            center_y (float): The center y value.
            major_axis (float): The major axis value.
            minor_axis (float): The minor axis value.
            angle_deg (float): The major axis's angle from the sketch x axis.
'''),
])

# circuit breaker
patch(ROOT / "circuit_breaker.py", [
    (ARC_SIG + '''
        """Add arc through circuit breaker.''', ARC_SIG_NEW + '''
        """Add arc through circuit breaker.'''),
    ('''            lambda: self.adapter.add_arc(
                center_x,
                center_y,
                start_x,
                start_y,
                end_x,
                end_y,
            ),''', '''            lambda: self.adapter.add_arc(
                center_x,
                center_y,
                start_x,
                start_y,
                end_x,
                end_y,
                direction,
            ),'''),
    ('''        end_y (float): Arc end Y coordinate.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker(''', '''        end_y (float): Arc end Y coordinate.
            direction (str): ``counterclockwise`` or ``clockwise``.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_circuit_breaker('''),
    (ELL_SIG + '''
        """Add ellipse through circuit breaker."""''', ELL_SIG_NEW + '''
        """Add ellipse through circuit breaker."""'''),
    ('''            lambda: self.adapter.add_ellipse(
                center_x, center_y, major_axis, minor_axis
            ),
            input_dict={
                "center_x": center_x,
                "center_y": center_y,
                "major_axis": major_axis,
                "minor_axis": minor_axis,
            },''', '''            lambda: self.adapter.add_ellipse(
                center_x, center_y, major_axis, minor_axis, angle_deg
            ),
            input_dict={
                "center_x": center_x,
                "center_y": center_y,
                "major_axis": major_axis,
                "minor_axis": minor_axis,
                "angle_deg": angle_deg,
            },'''),
])

# connection pool
patch(ROOT / "connection_pool.py", [
    (ARC_SIG + '''
        """Add arc using pool.''', ARC_SIG_NEW + '''
        """Add arc using pool.'''),
    ('''            lambda adapter: adapter.add_arc(
                center_x,
                center_y,
                start_x,
                start_y,
                end_x,
                end_y,
            ),''', '''            lambda adapter: adapter.add_arc(
                center_x,
                center_y,
                start_x,
                start_y,
                end_x,
                end_y,
                direction,
            ),'''),
    ('''        end_y (float): Arc end Y coordinate.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool(''', '''        end_y (float): Arc end Y coordinate.
            direction (str): ``counterclockwise`` or ``clockwise``.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        return await self._execute_with_pool('''),
    ('''            lambda adapter: adapter.add_ellipse(
                center_x, center_y, major_axis, minor_axis
            ),''', '''            lambda adapter: adapter.add_ellipse(
                center_x, center_y, major_axis, minor_axis, angle_deg
            ),'''),
])
t = (ROOT / "connection_pool.py").read_text(encoding="utf-8")
i = t.index("    async def add_ellipse(")
j = t.index(") -> AdapterResult[str]:", i)
assert "minor_axis: float," in t[i:j]
t = t[:i] + t[i:j].replace("minor_axis: float,", "minor_axis: float,\n        angle_deg: float = 0.0,", 1) + t[j:]
(ROOT / "connection_pool.py").write_text(t, encoding="utf-8")

# mock
patch(ROOT / "mock_adapter.py", [
    (ARC_SIG + '''
        """Mock adding a circular arc to sketch.

        Args:
            center_x (float): Arc centre X.
            center_y (float): Arc centre Y.
            start_x (float): Arc start point X.
            start_y (float): Arc start point Y.
            end_x (float): Arc end point X.
            end_y (float): Arc end point Y.
''', ARC_SIG_NEW + '''
        """Mock adding a circular arc to sketch.

        Args:
            center_x (float): Arc centre X.
            center_y (float): Arc centre Y.
            start_x (float): Arc start point X.
            start_y (float): Arc start point Y.
            end_x (float): Arc end point X.
            end_y (float): Arc end point Y.
            direction (str): ``counterclockwise`` or ``clockwise``.
'''),
    ('''        """Mock adding a circular arc to sketch.''', '''        """Mock adding a circular arc to sketch (direction checked only).'''),
    (ELL_SIG + '''
        """Mock adding an axis-aligned ellipse to sketch.

        Args:
            center_x (float): Ellipse centre X in millimetres.
            center_y (float): Ellipse centre Y in millimetres.
            major_axis (float): Full major-axis length in millimetres.
            minor_axis (float): Full minor-axis length in millimetres.
''', ELL_SIG_NEW + '''
        """Mock adding an ellipse to sketch.

        Args:
            center_x (float): Ellipse centre X in millimetres.
            center_y (float): Ellipse centre Y in millimetres.
            major_axis (float): Full major-axis length in millimetres.
            minor_axis (float): Full minor-axis length in millimetres.
            angle_deg (float): Major axis angle from the sketch x axis.
'''),
])
t = (ROOT / "mock_adapter.py").read_text(encoding="utf-8")
anchor = '''            direction (str): ``counterclockwise`` or ``clockwise``.

        Returns:
            AdapterResult[str]: The result produced by the operation.
        """
        if not self._current_sketch:'''
assert t.count(anchor) == 1
t = t.replace(anchor, anchor.replace('        if not self._current_sketch:', '''        if direction not in ARC_DIRECTIONS:
            return AdapterResult(
                status=AdapterResultStatus.ERROR,
                error=f"direction must be one of {sorted(ARC_DIRECTIONS)}",
            )
        if not self._current_sketch:'''), 1)
(ROOT / "mock_adapter.py").write_text(t, encoding="utf-8")

# real adapter: mixin wrappers + impls
S = ROOT / "solidworks" / "sketch.py"
patch(S, [
    ('''        end_x: float,
        end_y: float,
    ) -> AdapterResult[str]:
        return _add_arc_impl(self, center_x, center_y, start_x, start_y, end_x, end_y)''',
     '''        end_x: float,
        end_y: float,
        direction: str = "counterclockwise",
    ) -> AdapterResult[str]:
        return _add_arc_impl(
            self, center_x, center_y, start_x, start_y, end_x, end_y, direction
        )'''),
    ('''    async def add_ellipse(
        self, center_x: float, center_y: float, major_axis: float, minor_axis: float
    ) -> AdapterResult[str]:
        return _add_ellipse_impl(self, center_x, center_y, major_axis, minor_axis)''',
     '''    async def add_ellipse(
        self,
        center_x: float,
        center_y: float,
        major_axis: float,
        minor_axis: float,
        angle_deg: float = 0.0,
    ) -> AdapterResult[str]:
        return _add_ellipse_impl(
            self, center_x, center_y, major_axis, minor_axis, angle_deg
        )'''),
    ('''    end_x: float,
    end_y: float,
) -> AdapterResult[str]:
    """Add a circular arc to the active sketch.

    Calls ``SketchManager.CreateArc`` with a counter-clockwise direction
    flag (``1``).  All coordinates must lie in the sketch plane; the Z
    component is always forced to ``0``.''', '''    end_x: float,
    end_y: float,
    direction: str = "counterclockwise",
) -> AdapterResult[str]:
    """Add a circular arc to the active sketch.

    Calls ``SketchManager.CreateArc`` with direction ``1``
    (counter-clockwise, the default) or ``-1`` (clockwise).  All coordinates
    must lie in the sketch plane; the Z component is always forced to ``0``.'''),
    ('''        end_y: Arc end point Y in **millimetres**.

    Returns:''', '''        end_y: Arc end point Y in **millimetres**.
        direction: ``counterclockwise`` or ``clockwise`` from start to end.

    Returns:'''),
    ('''    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _arc_operation() -> str:''', '''    if direction not in ARC_DIRECTIONS:
        return AdapterResult(
            status=AdapterResultStatus.ERROR,
            error=f"direction must be one of {sorted(ARC_DIRECTIONS)}",
        )
    if not adapter.currentSketchManager:
        return AdapterResult(status=AdapterResultStatus.ERROR, error="No active sketch")

    def _arc_operation() -> str:'''),
    ('''            end_y / 1000.0,
            0,
            1,
        )
        if not arc:''', '''            end_y / 1000.0,
            0,
            ARC_DIRECTIONS[direction],
        )
        if not arc:'''),
    ('''    major_axis: float,
    minor_axis: float,
) -> AdapterResult[str]:
    """Add an axis-aligned ellipse to the active sketch.

    Calls ``SketchManager.CreateEllipse`` with the major-axis endpoint on the
    positive X direction from the centre and the minor-axis endpoint on the
    positive Y direction.  The ellipse is therefore axis-aligned and cannot
    be rotated via this function.''', '''    major_axis: float,
    minor_axis: float,
    angle_deg: float = 0.0,
) -> AdapterResult[str]:
    """Add an ellipse to the active sketch.

    Calls ``SketchManager.CreateEllipse`` with the major-axis endpoint at
    ``angle_deg`` from the sketch X axis (0 = along +X) and the minor-axis
    endpoint 90 degrees further round.'''),
    ('''        minor_axis: Full minor-axis length in **millimetres** (half is used
            as the offset from centre).

    Returns:''', '''        minor_axis: Full minor-axis length in **millimetres** (half is used
            as the offset from centre).
        angle_deg: Major axis angle from the sketch X axis, in degrees.

    Returns:'''),
    ('''        ellipse = adapter.currentSketchManager.CreateEllipse(
            center_x / 1000.0,
            center_y / 1000.0,
            0,
            (center_x + major_axis / 2) / 1000.0,
            center_y / 1000.0,
            0,
            center_x / 1000.0,
            (center_y + minor_axis / 2) / 1000.0,
            0,
        )''', '''        (mx, my), (nx, ny) = ellipse_axis_points(
            center_x, center_y, major_axis, minor_axis, angle_deg
        )
        ellipse = adapter.currentSketchManager.CreateEllipse(
            center_x / 1000.0,
            center_y / 1000.0,
            0,
            mx / 1000.0,
            my / 1000.0,
            0,
            nx / 1000.0,
            ny / 1000.0,
            0,
        )'''),
])
t = S.read_text(encoding="utf-8")
anchor = "\ndef _is_3d_sketch(adapter: Any) -> bool:"
assert t.count(anchor) == 1
t = t.replace(anchor, '''
ARC_DIRECTIONS = {"counterclockwise": 1, "clockwise": -1}


def ellipse_axis_points(
    center_x: float,
    center_y: float,
    major_axis: float,
    minor_axis: float,
    angle_deg: float,
) -> tuple[tuple[float, float], tuple[float, float]]:
    """The major- and minor-axis end points (mm) of an ellipse at ``angle_deg``."""
    angle = math.radians(angle_deg)
    cos, sin = math.cos(angle), math.sin(angle)
    major = (center_x + cos * major_axis / 2, center_y + sin * major_axis / 2)
    minor = (center_x - sin * minor_axis / 2, center_y + cos * minor_axis / 2)
    return major, minor

''' + anchor, 1)
if "\nimport math\n" not in t:
    t = t.replace("from __future__ import annotations\n", "from __future__ import annotations\n\nimport math\n", 1)
S.write_text(t, encoding="utf-8")

M = ROOT / "mock_adapter.py"
t = M.read_text(encoding="utf-8")
if "import ARC_DIRECTIONS" not in t:
    anchor = "from .base import"
    assert anchor in t
    t = t.replace(anchor, "from .solidworks.sketch import ARC_DIRECTIONS\n" + anchor, 1)
M.write_text(t, encoding="utf-8")
print("ok")
