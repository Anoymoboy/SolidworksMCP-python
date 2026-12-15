"""Measurements and comparisons shared by import and export validation."""

import math
from typing import Any

# SOLIDWORKS 2025 swconst, swFileLoadError_e. LoadFile4 has one out
# parameter. Its legacy warning bits differ from swFileLoadWarning_e.
_ERRORS = {
    1: "The translator reported a general error.",
    2: "The file was not found.",
    1024: "The file type is invalid.",
    8192: "The file comes from a newer version.",
    65536: "A document with the same title is open.",
    131072: "The file uses Liquid Machines protection.",
    262144: "System resources are low.",
    524288: "Display data is missing.",
    1048576: "An add-in interrupted the load.",
    2097152: "The file needs repair.",
    4194304: "Critical file data needs repair.",
    8388608: "SOLIDWORKS is busy.",
    16777216: "SOLIDWORKS Connected is offline.",
}
# Legacy error-mask bit -> corresponding swFileLoadWarning_e bit.
_LEGACY = {
    4: 1,
    8: 2,
    16: 4,
    32: 8,
    64: 16,
    128: 32,
    256: 64,
    512: 128,
    2048: 256,
    4096: 512,
    16384: 1024,
    32768: 2048,
}
_WARNINGS = {
    1: "The file ID differs.",
    2: "The file is read-only.",
    4: "Another process is sharing the file.",
    8: "The drawing needs an ANSI update.",
    16: "The sheet scale needs updating.",
    32: "The model needs rebuilding.",
    64: "The base part was not loaded.",
    128: "The file was already open.",
    256: "Rapid Draft applies only to drawings.",
    512: "View-only restrictions apply.",
    1024: "A drawing view references a missing configuration.",
    2048: "Drawing surface finish symbols need conversion.",
}


def diagnostics(code: int, surfaces: int) -> dict[str, Any]:
    """Decode the LoadFile4 mask without treating errors as warning codes."""
    errors = [msg for bit, msg in _ERRORS.items() if code & bit]
    warnings = [_WARNINGS[w] for bit, w in _LEGACY.items() if code & bit]
    unknown = code & ~sum(_ERRORS) & ~sum(_LEGACY)
    if unknown:
        errors.append(f"Unknown load flags ({unknown}).")
    problems = errors + warnings
    if surfaces:
        noun = "body" if surfaces == 1 else "bodies"
        problems.append(f"{surfaces} surface {noun} did not knit into solids.")
    return {
        "load_code": code,
        "errors": errors,
        "warnings": warnings,
        "problems": problems,
    }


def keep_indices(names: list[str], selectors: list[str | int]) -> set[int]:
    """Resolve every selector before changing the part."""
    keep = set()
    for item in selectors:
        hits = [i for i, name in enumerate(names) if item == name or item == i + 1]
        if len(hits) != 1:
            raise ValueError(
                f"Invalid import body {item!r}. Choose a unique name or index from 1 to {len(names)}."
            )
        keep.add(hits[0])
    if not keep:
        raise ValueError("Invalid import body list. Choose at least one body.")
    return keep


def compare(
    path: str, found: dict[str, Any], expected: dict[str, Any], tolerance: float
) -> dict[str, Any]:
    """Return a completed check even when the geometry differs."""
    volume = found["volume_mm3"]
    target = expected["volume_mm3"]
    if volume is None or target is None or not math.isfinite(volume):
        raise RuntimeError("Export check could not measure solid volume.")
    problems = list(found.get("problems", []))
    count = found["solid_bodies"]
    wanted = expected.get("solid_bodies")
    if count is not None and wanted is not None and count != wanted:
        problems.append(f"Expected {wanted} solid bodies and found {count}.")
    error = (
        abs(volume - target) * 100 / target if target else (0.0 if not volume else None)
    )
    if error is None or error > tolerance:
        problems.append(
            f"Expected {target:g} mm³ within {tolerance:g}% and measured {volume:g} mm³."
        )
    return {
        "file": path,
        "solid_bodies": count,
        "surface_bodies": found["surface_bodies"],
        "volume_mm3": volume,
        "expected_volume_mm3": target,
        "volume_error_pct": error,
        "matches": not problems,
        "problems": problems,
        **(
            {"triangle_count": found["triangle_count"]}
            if "triangle_count" in found
            else {}
        ),
    }
