"""Unit tests for saving a custom weldment profile, over a fake part.

The fake part's ``SaveAs3`` writes an empty file at the path, as SOLIDWORKS
would; the library is the real folder fixture from ``test_weldments``.
"""

from __future__ import annotations

import os
from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.base import AdapterResult, AdapterResultStatus
from solidworks_mcp.adapters.solidworks import features as feat
from solidworks_mcp.adapters.solidworks.weldments import (
    check_profile_names,
    profile_description,
)

from .test_weldments import _Harness, _Model, library  # noqa: F401


class _ProfileModel(_Model):
    def __init__(self, sketch_kind: str = "ProfileFeature") -> None:
        super().__init__()
        self.sketch_kind = sketch_kind
        self.save_code = 0
        self.writes = True
        self.saved: list[str] = []
        self.selected: list[str] = []
        self.Extension = SimpleNamespace(SelectByID2=self._select)

    def _select(self, name, kind, x, y, z, append, mark, callout, option):
        self.selected.append((name, kind))
        return True

    def FeatureByName(self, name):
        if name != "Sketch1":
            return None
        return SimpleNamespace(GetTypeName2=lambda: self.sketch_kind)

    def SaveAs3(self, path, version, options):
        self.saved.append(path)
        if self.writes:
            with open(path, "w", encoding="utf-8") as handle:
                handle.write("")
        return self.save_code


class _ProfileHarness(_Harness):
    def __init__(self, model: Any, library: str) -> None:  # noqa: F811
        super().__init__(model, library=library)
        self.properties: list[tuple[str, str]] = []
        self.property_ok = True
        self.closed = 0

    async def set_custom_property(self, name, value, configuration=None):
        self.properties.append((name, value))
        if not self.property_ok:
            return AdapterResult(status=AdapterResultStatus.ERROR, error="read-only")
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data={})

    async def close_model(self, save=False):
        self.closed += 1
        return AdapterResult(status=AdapterResultStatus.SUCCESS, data=None)


@pytest.fixture(autouse=True)
def _null(monkeypatch) -> None:
    monkeypatch.setattr(feat, "_null_callout", lambda: None)


_ARGS = ("Sketch1", "mcp", "flat tube", "40 x 20 x 3")


# ---- pure helpers -------------------------------------------------------------------


@pytest.mark.parametrize(
    ("names", "problem"),
    [
        (("", "t", "s"), "standard must be a name"),
        (("a", " t", "s"), "profile_type must be a name"),
        (("a", "t", "s "), "size must be a name"),
        (("a/b", "t", "s"), "may not contain"),
        (("a", "t", ".."), "may not contain"),
    ],
)
def test_profile_names_are_checked(names, problem) -> None:
    assert problem in check_profile_names(*names)


def test_good_profile_names_pass() -> None:
    assert check_profile_names("my profiles", "flat tube", "40 x 20 x 3") is None


def test_the_description_defaults_to_type_and_size() -> None:
    assert (
        profile_description("flat tube", "40 x 20 x 3", None) == "FLAT TUBE 40 X 20 X 3"
    )
    assert profile_description("flat tube", "x", "  My tube ") == "My tube"


# ---- saving -------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_profile_is_saved_described_and_closed(library) -> None:  # noqa: F811
    model = _ProfileModel()
    harness = _ProfileHarness(model, library)
    result = await harness.create_weldment_profile(*_ARGS)
    assert result.is_success, result.error
    path = os.path.join(library, "mcp", "flat tube", "40 x 20 x 3.sldlfp")
    assert result.data == {
        "path": path,
        "standard": "mcp",
        "profile_type": "flat tube",
        "size": "40 x 20 x 3",
        "description": "FLAT TUBE 40 X 20 X 3",
        "profile_document_closed": True,
    }
    assert os.path.exists(path)
    assert harness.properties == [("DESCRIPTION", "FLAT TUBE 40 X 20 X 3")]
    assert model.selected == [("Sketch1", "SKETCH")]
    assert harness.closed == 1


@pytest.mark.asyncio
async def test_an_existing_size_needs_overwrite(library) -> None:  # noqa: F811
    harness = _ProfileHarness(_ProfileModel(), library)
    assert (await harness.create_weldment_profile(*_ARGS)).is_success
    again = await _ProfileHarness(_ProfileModel(), library).create_weldment_profile(
        *_ARGS
    )
    assert "already exists; give overwrite true" in again.error
    model = _ProfileModel()
    over = await _ProfileHarness(model, library).create_weldment_profile(
        *_ARGS, "MY TUBE", overwrite=True
    )
    assert over.data["description"] == "MY TUBE"
    assert len(model.saved) == 1


@pytest.mark.asyncio
async def test_a_configured_type_of_the_same_name_is_refused(library) -> None:  # noqa: F811
    result = await _ProfileHarness(_ProfileModel(), library).create_weldment_profile(
        "Sketch1", "ansi inch", "square tube", "9 x 9"
    )
    assert "already holds profile type 'square tube'" in result.error


@pytest.mark.parametrize(
    ("setup", "problem"),
    [
        ("open_sketch", "A sketch is still open"),
        ("no_sketch", "Sketch 'Sketch9' not found"),
        ("3d_sketch", "is not a 2D sketch (it is 3DProfileFeature)"),
    ],
)
@pytest.mark.asyncio
async def test_the_sketch_is_checked_before_anything_is_written(
    library,  # noqa: F811
    setup,
    problem,
) -> None:
    model = _ProfileModel(
        "3DProfileFeature" if setup == "3d_sketch" else "ProfileFeature"
    )
    if setup == "open_sketch":
        model.active = object()
    harness = _ProfileHarness(model, library)
    name = "Sketch9" if setup == "no_sketch" else "Sketch1"
    result = await harness.create_weldment_profile(name, "mcp", "flat tube", "1")
    assert problem in result.error
    assert harness.properties == [] and model.saved == []


@pytest.mark.asyncio
async def test_a_failed_save_is_reported(library) -> None:  # noqa: F811
    model = _ProfileModel()
    model.writes = False
    model.save_code = 3
    result = await _ProfileHarness(model, library).create_weldment_profile(*_ARGS)
    assert "did not save the profile" in result.error
    assert "returned 3" in result.error


@pytest.mark.asyncio
async def test_a_refused_description_stops_the_save(library) -> None:  # noqa: F811
    model = _ProfileModel()
    harness = _ProfileHarness(model, library)
    harness.property_ok = False
    result = await harness.create_weldment_profile(*_ARGS)
    assert result.error == "read-only"
    assert model.saved == []


@pytest.mark.asyncio
async def test_bad_names_and_documents_are_refused(library) -> None:  # noqa: F811
    harness = _ProfileHarness(_ProfileModel(), library)
    assert (
        "may not contain"
        in (await harness.create_weldment_profile("Sketch1", "a/b", "t", "s")).error
    )
    other = _ProfileHarness(_Model(doc_type=3), library)
    assert "needs an active part" in (await other.create_weldment_profile(*_ARGS)).error
