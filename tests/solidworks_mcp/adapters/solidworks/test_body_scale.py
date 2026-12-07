"""Scaling a part (``body_scale``), pure and over fake COM.

The fakes follow the 2026-12-06 probe (com-api-pitfalls #96):
``InsertScale(type, uniform, x, y, z)`` and a volume that grows by the
product of the factors.
"""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import body_scale as bs
from solidworks_mcp.adapters.solidworks import io


def test_scale_request() -> None:
    assert bs.scale_request(2, "Origin") == {
        "factors": [2.0, 2.0, 2.0],
        "uniform": True,
        "about": "origin",
    }
    assert bs.scale_request([1, 2, 3], "centroid")["uniform"] is False
    for args, message in (
        ((0, "origin"), "factor must be a number"),
        ((True, "origin"), "factor must be a number"),
        (([1, 2], "origin"), "one number or three"),
        (([1, 2, 5000], "origin"), r"factor\[2\] must be"),
        ((2, "corner"), "about must be"),
    ):
        with pytest.raises(ValueError, match=message):
            bs.scale_request(*args)


class _Manager:
    def __init__(self, model: _Model) -> None:
        self.model = model

    def InsertScale(self, kind, uniform, x, y, z):  # noqa: N802, ANN001, ANN201
        self.model.calls.append((kind, uniform, x, y, z))
        if self.model.refuse:
            return None
        if not self.model.stuck:
            self.model.volume *= x * y * z
        return SimpleNamespace(Name="Scale1")


class _Model:
    def __init__(self, volume: float = 6000.0, kind: int = 1) -> None:
        self.volume, self.kind = volume, kind
        self.calls: list[Any] = []
        self.refuse = self.stuck = False
        self.FeatureManager = _Manager(self)

    def GetType(self) -> int:  # noqa: N802
        return self.kind


class _Adapter(bs.SolidWorksScaleBodyMixin):
    def __init__(self, model: Any = "default") -> None:
        self.currentModel = _Model() if model == "default" else model
        self.mass_fails = False

    def _attempt(self, fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror the adapter
            return default

    def _handle_com_operation(self, name: str, fn: Any) -> Any:
        try:
            return AdapterResult(status=AdapterResultStatus.SUCCESS, data=fn())
        except Exception as exc:  # noqa: BLE001 - mirror the adapter
            return AdapterResult(status=AdapterResultStatus.ERROR, error=str(exc))

    def _get_attr_or_call(self, obj: Any, name: str) -> Any:
        value = getattr(obj, name)
        return value() if callable(value) else value

    async def get_mass_properties(self) -> Any:
        if self.mass_fails:
            return AdapterResult(status=AdapterResultStatus.ERROR, error="no mass")
        return AdapterResult(
            status=AdapterResultStatus.SUCCESS,
            data=SimpleNamespace(volume=self.currentModel.volume),
        )


@pytest.fixture(autouse=True)
def _plain(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )


@pytest.mark.asyncio
async def test_scales() -> None:
    adapter = _Adapter()
    made = await adapter.scale_body([1, 2, 3], "centroid")
    uniform = await _Adapter().scale_body(2)

    assert made.data == {
        "feature": "Scale1",
        "factors": [1.0, 2.0, 3.0],
        "about": "centroid",
        "volume_before_mm3": 6000.0,
        "volume_after_mm3": 36000.0,
        "volume_ratio": 6.0,
    }
    assert adapter.currentModel.calls == [(0, False, 1.0, 2.0, 3.0)]
    assert uniform.data["volume_after_mm3"] == 48000.0


@pytest.mark.asyncio
async def test_scale_refusals() -> None:
    bad = await _Adapter().scale_body(0)
    none = await _Adapter(model=None).scale_body(2)
    drawing = await _Adapter(model=_Model(kind=3)).scale_body(2)
    empty = await _Adapter(model=_Model(volume=0.0)).scale_body(2)
    failing = _Adapter()
    failing.mass_fails = True
    no_mass = await failing.scale_body(2)
    refusing = _Adapter()
    refusing.currentModel.refuse = True
    refused = await refusing.scale_body(2)
    stuck_adapter = _Adapter()
    stuck_adapter.currentModel.stuck = True
    stuck = await stuck_adapter.scale_body(2)

    class _Late(_Adapter):
        async def get_mass_properties(self) -> Any:
            if self.currentModel.calls:
                return AdapterResult(status=AdapterResultStatus.ERROR, error="late")
            return await super().get_mass_properties()

    late = await _Late().scale_body(2)

    assert "factor must be" in (bad.error or "")
    assert none.error == "No active model"
    assert drawing.error == "scale_body works on a part."
    assert "no solid body" in (empty.error or "")
    assert no_mass.error == "no mass"
    assert "did not scale the part" in (refused.error or "")
    assert "not x8: the scale did not take" in (stuck.error or "")
    assert late.error == "late"
