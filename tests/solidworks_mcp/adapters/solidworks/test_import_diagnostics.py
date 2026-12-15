"""Load flags, selector resolution and mismatch reports."""

import pytest

from solidworks_mcp.adapters.solidworks.import_diagnostics import (
    compare,
    diagnostics,
    keep_indices,
)


def test_codes():
    report = diagnostics(1024 | 128 | 33554432, 3)
    assert report["errors"] == [
        "The file type is invalid.",
        "Unknown load flags (33554432).",
    ]
    assert report["warnings"] == ["The model needs rebuilding."]
    assert report["problems"][-1] == "3 surface bodies did not knit into solids."
    with pytest.raises(ValueError):
        keep_indices(["A"], [])
    with pytest.raises(ValueError):
        keep_indices(["A", "A"], ["A"])


def test_compare():
    found = {"solid_bodies": 2, "surface_bodies": 0, "volume_mm3": 100.5}
    assert compare("x", found, {"volume_mm3": 100}, 0.5)["matches"]
    result = compare("x", found, {"volume_mm3": 0, "solid_bodies": 1}, 0)
    assert len(result["problems"]) == 2 and result["volume_error_pct"] is None
    with pytest.raises(RuntimeError):
        compare("x", found, {"volume_mm3": None}, 1)
