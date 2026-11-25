"""One-off: create_boundary_surface takes model edges as curves and refuses end
conditions (surfacing-full-benchmark-gaps D1)."""
from pathlib import Path

ROOT = Path("src/solidworks_mcp/adapters")


def patch(path: Path, pairs: list[tuple[str, str]]) -> None:
    t = path.read_text(encoding="utf-8")
    for old, new in pairs:
        assert t.count(old) == 1, (path.name, old[:80], t.count(old))
        t = t.replace(old, new, 1)
    path.write_text(t, encoding="utf-8")


def resign(path: Path) -> None:
    """Retype direction1/direction2 and add end_conditions in one method."""
    t = path.read_text(encoding="utf-8")
    i = t.index("    async def create_boundary_surface(")
    j = t.index(") -> AdapterResult", i)
    sig = t[i:j]
    new = sig.replace("direction1: list[str],", "direction1: list[str | list[float]],").replace(
        "direction2: list[str] | None = None,",
        "direction2: list[str | list[float]] | None = None,\n        end_conditions: list[str] | None = None,",
    )
    assert new != sig, path.name
    t = t[:i] + new + t[j:]
    path.write_text(t, encoding="utf-8")


for name in ("base.py", "circuit_breaker.py", "connection_pool.py"):
    resign(ROOT / name)

patch(ROOT / "circuit_breaker.py", [
    ("lambda: self.adapter.create_boundary_surface(direction1, direction2),",
     "lambda: self.adapter.create_boundary_surface(\n                direction1, direction2, end_conditions\n            ),"),
    ('input_dict={"direction1": direction1, "direction2": direction2},',
     'input_dict={\n                "direction1": direction1,\n                "direction2": direction2,\n                "end_conditions": end_conditions,\n            },'),
])
patch(ROOT / "connection_pool.py", [
    ("lambda adapter: adapter.create_boundary_surface(direction1, direction2),",
     "lambda adapter: adapter.create_boundary_surface(\n                direction1, direction2, end_conditions\n            ),"),
])
patch(ROOT / "base.py", [
    ("            direction2 (list[str] | None): see the ``create_boundary_surface`` tool.\n",
     "            direction2 (list[str | list[float]] | None): see the ``create_boundary_surface`` tool.\n"
     "            end_conditions (list[str] | None): see the ``create_boundary_surface`` tool.\n"),
    ("            direction1 (list[str]): see the ``create_boundary_surface`` tool.\n",
     "            direction1 (list[str | list[float]]): see the ``create_boundary_surface`` tool.\n"),
])

# real adapter
S = ROOT / "solidworks" / "surfacing.py"
patch(S, [
    ('''    async def create_boundary_surface(
        self,
        direction1: list[str],
        direction2: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary surface between curves in one or two directions; see base."""
        problem = check_names(direction1, "direction1")
        if not problem and direction2:
            problem = check_names(direction2, "direction2")
        if not problem and len(direction1) + len(direction2 or []) < 2:
            problem = "A boundary surface needs at least two curves in all"
        if problem:
            return _error(problem)

        def _act(model: Any) -> str:
            for index, name in enumerate(direction1):
                self._sf_select_feature(model, name, 1, append=index > 0)
            for name in direction2 or []:
                self._sf_select_feature(model, name, 2)''', '''    async def create_boundary_surface(
        self,
        direction1: list[str | list[float]],
        direction2: list[str | list[float]] | None = None,
        end_conditions: list[str] | None = None,
    ) -> AdapterResult[dict[str, Any]]:
        """Build a boundary surface between curves in one or two directions; see base."""
        problem = check_boundary(direction1, direction2, end_conditions)
        if problem:
            return _error(problem)

        def _select(model: Any, curve: str | list[float], mark: int, append: bool) -> None:
            if isinstance(curve, str):
                self._sf_select_feature(model, curve, mark, append=append)
            else:
                self._sf_select_entity(model, self._sf_pick(model, "edge", curve), mark)

        def _act(model: Any) -> str:
            for index, curve in enumerate(direction1):
                _select(model, curve, 1, index > 0)
            for curve in direction2 or []:
                _select(model, curve, 2, True)'''),
])
t = S.read_text(encoding="utf-8")
anchor = "\ndef check_names("
assert t.count(anchor) == 1
t = t.replace(anchor, '''
#: End conditions a boundary surface curve can name. Only ``none`` can be
#: built through the API (design.md D1); the rest need the SOLIDWORKS GUI.
BOUNDARY_END_CONDITIONS = (
    "none",
    "direction_vector",
    "normal_to_profile",
    "tangency_to_face",
    "curvature_to_face",
)


def check_boundary(
    direction1: Any, direction2: Any, end_conditions: Any
) -> str | None:
    """A problem with ``create_boundary_surface``'s curves or end conditions."""
    curves = []
    for what, given in (("direction1", direction1), ("direction2", direction2 or [])):
        if what == "direction1" and not given:
            return "direction1 needs at least one curve"
        for curve in given:
            if isinstance(curve, str):
                if not curve.strip():
                    return f"{what} has an empty curve name"
            elif check_points([curve], 1, what):
                return f"{what} curves are names or [x, y, z] edge points in mm"
            curves.append(curve)
    if len(curves) < 2:
        return "A boundary surface needs at least two curves in all"
    for condition in end_conditions or []:
        if condition not in BOUNDARY_END_CONDITIONS:
            return f"end_conditions must be among {list(BOUNDARY_END_CONDITIONS)}"
        if condition != "none":
            return (
                f"End condition {condition!r} cannot be set through the SOLIDWORKS "
                "API (it is ignored or refused); build the surface with 'none', "
                "then set the condition in SOLIDWORKS (edit the Boundary-Surface "
                "feature)"
            )
    return None

''' + anchor, 1)
S.write_text(t, encoding="utf-8")
print("ok")
