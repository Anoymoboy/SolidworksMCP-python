"""Part, body and face colours (``appearance``), pure and over fake COM.

The fakes follow the 2026-12-05 probe (com-api-pitfalls #76): the colour is
nine numbers written as a typed array; a body or face without its own
colour reads ``None``; ``RemoveMaterialProperty``/``2`` take it off.
"""

from __future__ import annotations

import sys
import types
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import appearance as ap
from solidworks_mcp.adapters.solidworks import io, part_features

# ---- pure helpers ------------------------------------------------------------------


def test_parse_color() -> None:
    assert ap.parse_color("#FF0000") == [1.0, 0.0, 0.0]
    assert ap.parse_color("00ff00") == [0.0, 1.0, 0.0]
    assert ap.parse_color([0, 0, 255]) == [0.0, 0.0, 1.0]
    assert ap.parse_color(None) is None and ap.parse_color(" None ") is None
    for bad in ("red", "#FFF", [1, 2], [0, 0, 256], [True, 0, 0], 5):
        with pytest.raises(ValueError, match="color must be"):
            ap.parse_color(bad)


def test_request() -> None:
    made = ap.appearance_request("#C0C0C0", " Face ", [1, 2, 3], 0.25)
    assert made["scope"] == "face" and made["point_mm"] == [1.0, 2.0, 3.0]
    assert ap.appearance_request([1, 2, 3])["point_mm"] is None
    with pytest.raises(ValueError, match="scope must be one of"):
        ap.appearance_request("#000000", "edge")
    with pytest.raises(ValueError, match="point_mm must be a point"):
        ap.appearance_request("#000000", "body", [1, 2])
    with pytest.raises(ValueError, match="A part always has a colour"):
        ap.appearance_request("none")
    for bad in (-0.1, 1.5, True, "0"):
        with pytest.raises(ValueError, match="transparency must be"):
            ap.appearance_request("#000000", transparency=bad)


def test_describe() -> None:
    raw = ap.values([1.0, 0.5, 0.0], 0.3)
    assert ap.describe("body", [1.0, 2.0, 3.0], raw) == {
        "scope": "body",
        "point_mm": [1.0, 2.0, 3.0],
        "color": "#FF8000",
        "rgb": [255, 128, 0],
        "transparency": 0.3,
    }
    assert ap.describe("face", None, None)["color"] is None
    assert ap.describe("face", None, [0.1, 0.2, 0.3])["transparency"] is None


# ---- fake COM ----------------------------------------------------------------------


class _Ole:
    def __init__(self, holder: Any) -> None:
        self.holder = holder

    def GetIDsOfNames(self, name: str) -> str:  # noqa: N802
        return name

    def Invoke(self, name, lcid, flags, ret, arr):  # noqa: N802, ANN001, ANN201
        if not self.holder.stuck:
            setattr(self.holder, name, tuple(arr.value))


class _Holder:
    stuck = False

    def __init__(self) -> None:
        self._oleobj_ = _Ole(self)


class _Body(_Holder):
    def __init__(self) -> None:
        super().__init__()
        self.MaterialPropertyValues2: Any = None

    def RemoveMaterialProperty(self, opt: int, names: Any) -> bool:  # noqa: N802
        if not self.stuck:
            self.MaterialPropertyValues2 = None
        return True


class _Face(_Holder):
    def __init__(self, body: _Body) -> None:
        super().__init__()
        self.body = body
        self.MaterialPropertyValues: Any = None

    def GetBody(self) -> _Body:  # noqa: N802
        return self.body

    def RemoveMaterialProperty2(self, opt: int, names: Any) -> bool:  # noqa: N802
        if not self.stuck:
            self.MaterialPropertyValues = None
        return True


class _Part(_Holder):
    def __init__(self) -> None:
        super().__init__()
        self.MaterialPropertyValues: Any = (0.8, 0.8, 0.9, 1, 1, 0.5, 0.3, 0, 0)
        self.body = _Body()
        self.face = _Face(self.body)


class _Mixin(ap.SolidWorksAppearanceMixin):
    def __init__(self) -> None:
        self.currentModel: Any = _Part()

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
def part(monkeypatch: pytest.MonkeyPatch) -> _Mixin:
    monkeypatch.setitem(
        sys.modules,
        "pythoncom",
        types.SimpleNamespace(DISPATCH_PROPERTYPUT=4, VT_ARRAY=0x2000, VT_R8=5),
    )
    client = types.SimpleNamespace(
        VARIANT=lambda kind, value: types.SimpleNamespace(value=value)
    )
    monkeypatch.setitem(sys.modules, "win32com", types.SimpleNamespace(client=client))
    monkeypatch.setitem(sys.modules, "win32com.client", client)
    monkeypatch.setattr(io._sw_type_info, "flagged", lambda obj, name: obj)
    monkeypatch.setattr(
        "solidworks_mcp.adapters.solidworks.com_utils.flag", lambda *a: None
    )
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 1)

    def faces(adapter: Any, items: list[Any]) -> list[Any]:
        if items[0] == [99.0, 99.0, 99.0]:
            raise LookupError(
                "Face [99.0, 99.0, 99.0] is not a face of the active part"
            )
        return [adapter.currentModel.face]

    monkeypatch.setattr(part_features, "resolve_faces", faces)
    return _Mixin()


@pytest.mark.asyncio
async def test_part_body_and_face(part: _Mixin) -> None:
    doc = part.currentModel

    whole = await part.set_appearance("#FF0000")
    body = await part.set_appearance([0, 0, 255], "body", [50, 10, 10], 0.3)
    face = await part.set_appearance("#00FF00", "face", [10, 10, 10])
    cleared = await part.set_appearance("none", "face", [10, 10, 10])
    unbody = await part.set_appearance(None, "body", [50, 10, 10])

    assert whole.data["color"] == "#FF0000" and whole.data["scope"] == "part"
    assert body.data["rgb"] == [0, 0, 255] and body.data["transparency"] == 0.3
    assert face.data["color"] == "#00FF00"
    assert cleared.data["color"] is None and doc.face.MaterialPropertyValues is None
    assert unbody.data["color"] is None and doc.body.MaterialPropertyValues2 is None


@pytest.mark.asyncio
async def test_refusals(part: _Mixin, monkeypatch: pytest.MonkeyPatch) -> None:
    doc = part.currentModel

    bad = await part.set_appearance("red")
    off = await part.set_appearance("#000000", "face", [99, 99, 99])
    _Holder.stuck = True
    try:
        stuck = await part.set_appearance("#123456")
        doc.face.MaterialPropertyValues = (0.1, 0.1, 0.1)
        kept = await part.set_appearance("none", "face", [1, 2, 3])
    finally:
        _Holder.stuck = False
    monkeypatch.setattr(io, "_doc_type", lambda adapter: 2)
    assembly = await part.set_appearance("#000000")
    part.currentModel = None
    nothing = await part.set_appearance("#000000")

    assert "color must be" in (bad.error or "")
    assert "is not a face of the active part" in (off.error or "")
    assert "did not set the part's colour; it reads #CCCCE6" in (stuck.error or "")
    assert "did not remove the face's colour" in (kept.error or "")
    assert "needs an active part" in (assembly.error or "")
    assert nothing.error == "No active model"
