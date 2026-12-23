"""Mass properties per assembly component (``component_mass``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #75): the
assembly's ``CreateMassProperty2`` with one component as ``SelectedItems``
measures that component; with nothing selected, the whole assembly.
"""

from __future__ import annotations

from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import component_mass as cm
from solidworks_mcp.adapters.solidworks import documentation, io, sheet_metal

# ---- pure helpers ------------------------------------------------------------------


def test_names_request() -> None:
    assert cm.names_request(None) is None
    assert cm.names_request([" plate-1 ", "block-1"]) == ["plate-1", "block-1"]
    for bad in ([], "plate-1", [""], [3]):
        with pytest.raises(ValueError, match="components must be a list"):
            cm.names_request(bad)


def test_pick() -> None:
    assert cm.pick(["a-1", "b-1"], None) == ["a-1", "b-1"]
    assert cm.pick(["a-1", "b-1"], ["B-1"]) == ["b-1"]
    with pytest.raises(
        LookupError, match="No component named 'c-1'; the assembly has: a-1"
    ):
        cm.pick(["a-1"], ["c-1"])
    with pytest.raises(LookupError, match="has: no components"):
        cm.pick([], ["c-1"])


def test_row_and_summary() -> None:
    plate = cm.row("plate-1", "p.sldprt", "Steel", 0.0702, 9e-6, 7800.0, (0.08, 0, 0))
    bare = cm.row("x-1", "", "", None, None, None, None)
    assert plate == {
        "name": "plate-1",
        "path": "p.sldprt",
        "material": "Steel",
        "mass_kg": 0.0702,
        "mass_g": 70.2,
        "volume_mm3": 9000.0,
        "density_kg_m3": 7800.0,
        "center_of_mass_mm": [80.0, 0.0, 0.0],
    }
    assert bare["path"] is None and bare["center_of_mass_mm"] is None
    assert bare["density_kg_m3"] is None and bare["mass_kg"] == 0.0
    out = cm.summarise([plate], 0.0942)
    assert out["count"] == 1 and out["assembly_mass_g"] == 94.2
    assert plate["share_pct"] == pytest.approx(74.522, abs=0.001)
    assert cm.summarise([bare], 0)["components"][0]["share_pct"] is None


# ---- fake COM ----------------------------------------------------------------------

_MASS = {"plate-1": (0.0702, 9e-6, 7800.0), "block-1": (0.024, 2.4e-5, 1000.0)}


class _Props:
    def __init__(self) -> None:
        self.SelectedItems: Any = None
        self.Mass, self.Volume, self.Density = 0.0942, 3.3e-5, 2854.5
        self.CenterOfMass = (0.06, 0.0, 0.0)

    def Recalculate(self) -> bool:  # noqa: N802
        picked = list(self.SelectedItems)
        if len(picked) == 1:
            (comp,) = picked
            self.Mass, self.Volume, self.Density = _MASS[comp.name]
            self.CenterOfMass = comp.centre
        else:
            self.Mass = sum(_MASS[c.name][0] for c in picked)
        return True


class _Part:
    def __init__(self, kind: int, material: str) -> None:
        self.kind, self.material = kind, material

    def GetType(self) -> int:  # noqa: N802
        return self.kind

    def GetMaterialPropertyName2(self, config: str, database: Any) -> str:  # noqa: N802
        return self.material


class _Comp:
    def __init__(self, name: str, doc: Any, centre: tuple[float, ...]) -> None:
        self.name, self.doc, self.centre = name, doc, centre

    def GetModelDoc2(self) -> Any:  # noqa: N802
        return self.doc

    def GetPathName(self) -> str:  # noqa: N802
        return f"C:\\parts\\{self.name}.sldprt"


class _Ext:
    def __init__(self, asm: _Asm) -> None:
        self.asm = asm

    def CreateMassProperty2(self) -> Any:  # noqa: N802
        return None if self.asm.no_props else _Props()


class _Asm:
    def __init__(self) -> None:
        self.no_props = False
        self.Extension = _Ext(self)
        self.pairs: list[tuple[str, Any]] = [
            ("plate-1", _Comp("plate-1", _Part(1, "Plain Carbon Steel"), (0.08, 0, 0))),
            ("block-1", _Comp("block-1", _Part(1, ""), (0.0, 0.0, 0.0))),
            ("sub-1", None),
        ]


class _Mixin(cm.SolidWorksComponentMassMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Asm()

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


@pytest.fixture
def assembly(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    monkeypatch.setattr(io, "_component_pairs", lambda adapter, asm: asm.pairs)
    monkeypatch.setattr(sheet_metal, "_dispatch_array", lambda items: list(items))
    monkeypatch.setattr(documentation, "_byref_bstr", lambda: None)
    return _Mixin()


@pytest.mark.asyncio
async def test_every_component(assembly: _Mixin) -> None:
    measured = await assembly.get_component_mass_properties()

    data = measured.data
    plate, block = data["components"]
    assert plate["mass_g"] == 70.2 and plate["material"] == "Plain Carbon Steel"
    assert plate["center_of_mass_mm"] == [80.0, 0.0, 0.0]
    assert plate["path"] == "C:\\parts\\plate-1.sldprt"
    assert block["material"] is None and block["density_kg_m3"] == 1000.0
    assert data["listed_mass_g"] == 94.2 and data["assembly_mass_g"] == 94.2


@pytest.mark.asyncio
async def test_chosen_components(assembly: _Mixin) -> None:
    measured = await assembly.get_component_mass_properties(["BLOCK-1"])

    assert [c["name"] for c in measured.data["components"]] == ["block-1"]
    assert measured.data["assembly_mass_g"] == 94.2


def test_material_of_other_documents(assembly: _Mixin) -> None:
    assert cm.material_of(assembly, _Comp("sub-1", _Part(2, "x"), (0, 0, 0))) is None
    assert cm.material_of(assembly, _Comp("gone-1", None, (0, 0, 0))) is None


@pytest.mark.asyncio
async def test_refusals(assembly: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    bad = await assembly.get_component_mass_properties([])
    unknown = await assembly.get_component_mass_properties(["nope-1"])
    assembly.currentModel.no_props = True
    no_props = await assembly.get_component_mass_properties()
    assembly.currentModel = _Asm()
    assembly.currentModel.pairs = [("x", None)]
    empty = await assembly.get_component_mass_properties()
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    part = await assembly.get_component_mass_properties()
    assembly.currentModel = None
    nothing = await assembly.get_component_mass_properties()

    assert "components must be a list" in (bad.error or "")
    assert "No component named 'nope-1'" in (unknown.error or "")
    assert "gave no mass properties" in (no_props.error or "")
    assert "no components to measure" in (empty.error or "")
    assert "needs an active assembly" in (part.error or "")
    assert nothing.error == "No active model"


def test_within() -> None:
    assert cm.within("Arm-1", ["Arm-1"]) and cm.within("Arm-1/Pin-1", ["B-1", "Arm-1"])
    assert not cm.within("Arm-10/Pin-1", ["Arm-1"])
    assert not cm.within("Arm-1", ["Arm-1/Pin-1"])


@pytest.mark.asyncio
@pytest.mark.parametrize("breaks", [False, True])
async def test_the_kept_selection_ends_on_the_whole_assembly(
    assembly: _Mixin, monkeypatch: pytest.MonkeyPatch, breaks: bool
) -> None:
    """SOLIDWORKS keeps the last ``SelectedItems``: a later mass reading (an
    override, an STL check) measured only the component listed last."""
    asked: list[list[str]] = []
    recalculate = _Props.Recalculate

    def recording(props: _Props) -> bool:
        asked.append([c.name for c in props.SelectedItems])
        return recalculate(props)

    def material(*_: Any) -> str:
        if breaks:
            raise RuntimeError("lost the part")
        return "Steel"

    monkeypatch.setattr(_Props, "Recalculate", recording)
    monkeypatch.setattr(cm, "material_of", material)
    assembly.currentModel.pairs = assembly.currentModel.pairs[:2]

    result = await assembly.get_component_mass_properties(["block-1"])

    assert result.is_success is not breaks
    assert ["block-1"] in asked and asked[-1] == ["plate-1", "block-1"]
