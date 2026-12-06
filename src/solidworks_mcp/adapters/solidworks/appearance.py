"""Colours of a part, one of its bodies or one face (add-appearance).

Measured live on SOLIDWORKS 2025 (``spikes/appearance/probe_appearance.py``;
``com-api-pitfalls.md`` #76): ``IModelDoc2.MaterialPropertyValues`` (the
part), ``IBody2.MaterialPropertyValues2`` (a body) and
``IFace2.MaterialPropertyValues`` (a face) hold nine numbers from 0 to 1:
red, green, blue, ambient, diffuse, specular, shininess, transparency,
emission. Written as a typed ``VT_ARRAY | VT_R8`` they stick and survive a
rebuild; a plain tuple through late binding writes zeros. A body or face
with no colour of its own reads ``None``; ``IBody2.RemoveMaterialProperty``
and ``IFace2.RemoveMaterialProperty2`` (1, None) take it off. Body order
changes on rebuild, so bodies and faces are picked by a point on them.
"""

from __future__ import annotations

import math
import re
from typing import Any

SCOPES = ("part", "body", "face")
#: Ambient, diffuse, specular, shininess (the part template's look).
_LIGHTING = [1.0, 1.0, 0.5, 0.4]

# ---- pure helpers ------------------------------------------------------------------


def parse_color(value: Any) -> list[float] | None:
    """``[r, g, b]`` (0 to 1) from ``"#RRGGBB"`` or ``[r, g, b]`` (0 to 255).

    ``None`` (or ``"none"``) asks for the colour to be removed.

    Raises:
        ValueError: For anything else.
    """
    if value is None or (isinstance(value, str) and value.strip().casefold() == "none"):
        return None
    if isinstance(value, str):
        text = value.strip()
        if re.fullmatch(r"#?[0-9a-fA-F]{6}", text):
            text = text.lstrip("#")
            return [int(text[i : i + 2], 16) / 255.0 for i in (0, 2, 4)]
    elif (
        isinstance(value, (list, tuple))
        and len(value) == 3
        and all(
            isinstance(v, (int, float))
            and not isinstance(v, bool)
            and math.isfinite(v)
            and 0 <= v <= 255
            for v in value
        )
    ):
        return [float(v) / 255.0 for v in value]
    raise ValueError(
        'color must be "#RRGGBB", [r, g, b] from 0 to 255, or "none" to remove it.'
    )


def check_transparency(value: Any) -> float:
    """Transparency from 0 (opaque) to 1.

    Raises:
        ValueError: Outside that.
    """
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or not math.isfinite(value)
        or not 0 <= value <= 1
    ):
        raise ValueError("transparency must be from 0 (opaque) to 1 (clear).")
    return float(value)


def appearance_request(
    color: Any, scope: Any = "part", point_mm: Any = None, transparency: Any = 0.0
) -> dict[str, Any]:
    """The checked request.

    Raises:
        ValueError: For a bad colour, scope, point or transparency.
    """
    rgb = parse_color(color)
    where = str(scope or "").strip().casefold()
    if where not in SCOPES:
        raise ValueError("scope must be one of: part, body, face.")
    point = None
    if where != "part":
        if (
            not isinstance(point_mm, (list, tuple))
            or len(point_mm) != 3
            or not all(
                isinstance(v, (int, float)) and not isinstance(v, bool)
                for v in point_mm
            )
        ):
            raise ValueError(
                f"point_mm must be a point [x, y, z] in mm on the {where} "
                "(list_faces gives points)."
            )
        point = [float(v) for v in point_mm]
    if rgb is None and where == "part":
        raise ValueError(
            "A part always has a colour: give one, or remove a body's or face's."
        )
    return {
        "rgb": rgb,
        "scope": where,
        "point_mm": point,
        "transparency": check_transparency(transparency),
    }


def values(rgb: list[float], transparency: float) -> list[float]:
    """The nine ``MaterialPropertyValues`` numbers."""
    return [*rgb, *_LIGHTING, transparency, 0.0]


def describe(scope: str, point: Any, raw: Any) -> dict[str, Any]:
    """A colour as the tool reports it (``None`` colour: none of its own)."""
    nums = None if raw is None else [float(v) for v in list(raw)]
    if not nums or len(nums) < 3:
        return {
            "scope": scope,
            "point_mm": point,
            "color": None,
            "rgb": None,
            "transparency": None,
        }
    rgb = [round(v * 255) for v in nums[:3]]
    return {
        "scope": scope,
        "point_mm": point,
        "color": "#" + "".join(f"{v:02X}" for v in rgb),
        "rgb": rgb,
        "transparency": round(nums[7], 4) if len(nums) > 7 else None,
    }


# ---- COM side ---------------------------------------------------------------------


def _target(adapter: Any, request: dict[str, Any]) -> tuple[Any, str]:
    """The object holding the colour and its property's name."""
    from .com_utils import flag
    from .io import _sw_type_info
    from .part_features import resolve_faces

    if request["scope"] == "part":
        return _sw_type_info.flagged(adapter.currentModel, "IModelDoc2"), (
            "MaterialPropertyValues"
        )
    face = _sw_type_info.flagged(
        resolve_faces(adapter, [request["point_mm"]])[0], "IFace2"
    )
    if request["scope"] == "face":
        flag(adapter, face, "RemoveMaterialProperty2")
        return face, "MaterialPropertyValues"
    flag(adapter, face, "GetBody")
    body = _sw_type_info.flagged(face.GetBody(), "IBody2")
    flag(adapter, body, "RemoveMaterialProperty")
    return body, "MaterialPropertyValues2"


class SolidWorksAppearanceMixin:
    """Colours of the active part, a body or a face."""

    currentModel: Any
    _attempt: Any
    _handle_com_operation: Any

    async def set_appearance(
        self,
        color: Any,
        scope: str = "part",
        point_mm: list[float] | None = None,
        transparency: float = 0.0,
    ) -> Any:
        """See ``SolidWorksAdapter.set_appearance``."""
        from ..base import AdapterResult, AdapterResultStatus
        from .com_utils import run_clean
        from .drawing_layout import put_array
        from .io import _doc_type
        from .simulation import _invalid

        try:
            request = appearance_request(color, scope, point_mm, transparency)
        except ValueError as exc:
            return _invalid(str(exc))
        if not self.currentModel:
            return AdapterResult(
                status=AdapterResultStatus.ERROR, error="No active model"
            )
        if _doc_type(self) != 1:
            return _invalid("set_appearance needs an active part.")

        def _paint() -> dict[str, Any]:
            obj, name = _target(self, request)
            rgb = request["rgb"]
            if rgb is None:
                if name == "MaterialPropertyValues2":
                    self._attempt(lambda: obj.RemoveMaterialProperty(1, None))
                else:
                    self._attempt(lambda: obj.RemoveMaterialProperty2(1, None))
            else:
                put_array(self, obj, name, values(rgb, request["transparency"]))
            got = describe(
                request["scope"],
                request["point_mm"],
                self._attempt(lambda: getattr(obj, name), default=None),
            )
            if rgb is None and got["color"] is not None:
                raise RuntimeError(
                    f"SOLIDWORKS did not remove the {request['scope']}'s colour."
                )
            if rgb is not None and (
                got["rgb"] != [round(v * 255) for v in rgb]
                or got["transparency"] != round(request["transparency"], 4)
            ):
                raise RuntimeError(
                    f"SOLIDWORKS did not set the {request['scope']}'s colour; it "
                    f"reads {got['color']}."
                )
            return got

        return run_clean(self, "set_appearance", _paint)
