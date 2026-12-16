"""Exercise the in-context edit and readback with late-bound stand-ins."""

from __future__ import annotations

from typing import Any
from unittest.mock import Mock, call

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import io, mold_cavity


class Assembly(mold_cavity.SolidWorksMoldCavityMixin):
    def __init__(self) -> None:
        self.currentModel = Mock()
        self.part = Mock()
        self.part.GetType.return_value = 1
        self.part.FeatureByPositionReverse.side_effect = [
            Mock(Name="Boss1"),
            Mock(Name="Cavity1", GetTypeName2=lambda: "Cavity"),
        ]
        self.part.Extension.CreateMassProperty.side_effect = [
            Mock(Volume=0.0006),
            Mock(Volume=0.00054),
        ]
        asm = self.currentModel
        asm.GetTitle.return_value = "a.b.SLDASM"
        asm.GetComponents.return_value = [
            Mock(Name2="Block", GetModelDoc2=lambda: self.part),
            Mock(Name2="A"),
            Mock(Name2="B"),
        ]
        asm.EditPart2.return_value = 0
        asm.InsertCavity4.return_value = None
        asm.Extension.SelectByID2.return_value = True

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        return fn()

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except (LookupError, ValueError, RuntimeError) as exc:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error=f"Error in {name}: {exc}"
            )


@pytest.fixture
def assembly(monkeypatch: pytest.MonkeyPatch) -> Assembly:
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    monkeypatch.setattr(io, "_as_com", lambda adapter, obj, interface: obj)
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(io._sw_type_info, "flag_members", lambda *args: None)
    monkeypatch.setattr(io, "_byref_int", lambda: "byref")
    monkeypatch.setattr(mold_cavity, "_null", lambda: "null")
    return Assembly()


@pytest.mark.asyncio
@pytest.mark.parametrize(
    ("about", "code"),
    [
        ("centroid", 0),
        ("component_origin", 1),
        ("mold_origin", 2),
        ("coordinate_system", 3),
    ],
)
async def test_cut(assembly: Assembly, about: str, code: int) -> None:
    result = await assembly.create_mold_cavity(" block ", ["a", "B"], 10, about)
    assert result.is_success, result.error
    assert result.data == {
        "feature": "Cavity1",
        "mold_component": "Block",
        "core_components": ["A", "B"],
        "volume_before_mm3": pytest.approx(600000),
        "volume_after_mm3": pytest.approx(540000),
        "removed_mm3": pytest.approx(60000),
    }
    asm = assembly.currentModel
    asm.GetComponents.assert_called_once_with(True)
    assert asm.method_calls[-9:] == [
        call.GetTitle(),
        call.Extension.SelectByID2(
            "Block@a.b", "COMPONENT", 0, 0, 0, False, 0, "null", 0
        ),
        call.EditPart2(True, False, "byref"),
        call.ClearSelection2(True),
        call.Extension.SelectByID2("A@a.b", "COMPONENT", 0, 0, 0, False, 0, "null", 0),
        call.Extension.SelectByID2("B@a.b", "COMPONENT", 0, 0, 0, True, 0, "null", 0),
        call.InsertCavity4(10, 10, 10, True, code, -1),
        call.EditAssembly(),
        call.ForceRebuild3(True),
    ]


@pytest.mark.asyncio
async def test_preflight(assembly: Assembly, monkeypatch: pytest.MonkeyPatch) -> None:
    for args in [
        (" ", ["A"]),
        ("Block", []),
        ("Block", [" "]),
        ("Block", ["block"]),
        ("Block", ["A"], -100),
        ("Block", ["A"], float("inf")),
        ("Block", ["A"], 0, "bad"),
    ]:
        assert (await assembly.create_mold_cavity(*args)).error
    assert "missing" in (await assembly.create_mold_cavity("Block", ["missing"])).error
    assembly.part.GetType.return_value = 2
    assert "resolved part" in (await assembly.create_mold_cavity("Block", ["A"])).error
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)
    assert "assembly" in (await assembly.create_mold_cavity("Block", ["A"])).error
    assembly.currentModel.EditPart2.assert_not_called()


@pytest.mark.asyncio
@pytest.mark.parametrize("stage", ["edit", "core", "insert", "old", "volume"])
async def test_failure_restores_assembly(assembly: Assembly, stage: str) -> None:
    asm = assembly.currentModel
    if stage == "edit":
        asm.EditPart2.return_value = 3
    elif stage == "core":
        asm.Extension.SelectByID2.side_effect = [True, False]
    elif stage == "insert":
        asm.InsertCavity4.side_effect = RuntimeError("insert failed")
    elif stage == "old":
        assembly.part.FeatureByPositionReverse.side_effect = [
            Mock(Name="Cavity1"),
            Mock(Name="Cavity1", GetTypeName2=lambda: "Cavity"),
        ]
    else:
        assembly.part.Extension.CreateMassProperty.side_effect = [
            Mock(Volume=1),
            Mock(Volume=1),
        ]
    result = await assembly.create_mold_cavity("Block", ["A"])
    assert result.error
    if stage == "old":
        assert "No new Cavity" in result.error
    assert asm.method_calls[-2:] == [call.EditAssembly(), call.ForceRebuild3(True)]


@pytest.mark.asyncio
async def test_bad_mass(assembly: Assembly) -> None:
    assembly.part.Extension.CreateMassProperty.side_effect = [Mock(Volume=0)]
    assert "volume" in (await assembly.create_mold_cavity("Block", ["A"])).error
