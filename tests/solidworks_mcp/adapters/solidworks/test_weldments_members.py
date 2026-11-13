"""Unit tests for reading and editing a structural member over a fake part.

The fake member feature holds ``IStructuralMemberFeatureData``-like data and
renames itself after its profile when an edit is committed, as SOLIDWORKS
does. The profile library is the real folder fixture from ``test_weldments``.
"""

from __future__ import annotations

import math
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import features as feat
from solidworks_mcp.adapters.solidworks import weldments as wm
from solidworks_mcp.adapters.solidworks.weldments import (
    check_member_edit,
    profile_from_path,
)

from .test_weldments import _Harness, _Model, _Segment, library  # noqa: F401


class _Group:
    def __init__(self, names: list[str]) -> None:
        self.Segments = tuple(_Segment(n) for n in names)
        self.ApplyCornerTreatment = True
        self.CornerTreatmentType = 1
        self.GapWithinGroup = 0.0
        self.GapForOtherGroups = 0.0
        self.Angle = 0.0


class _Data:
    def __init__(self, path: str) -> None:
        self.WeldmentProfilePath = path
        self.ConfigurationName = "2 x 2 x 0.25"
        self.Groups: Any = (_Group(["Line1", "Line2"]), _Group(["Line3"]))
        self.accessed = 0
        self.released = 0

    def AccessSelections(self, model, component):
        self.accessed += 1
        return True

    def ReleaseSelectionAccess(self):
        self.released += 1


class _Sub:
    def __init__(self, subs: list[Any], kind: str, selectable: bool = True) -> None:
        self.subs = subs
        self.kind = kind
        self.selectable = selectable

    def GetTypeName2(self):
        return self.kind

    def GetNextSubFeature(self):
        index = self.subs.index(self)
        return self.subs[index + 1] if index + 1 < len(self.subs) else None

    def Select2(self, append, mark):
        return self.selectable


class _Member:
    def __init__(self, path: str, kind: str = "WeldMemberFeat") -> None:
        self.Name = "square tube 2 x 2 x 0.25(1)"
        self.kind = kind
        self.data = _Data(path)
        self.modify_ok = True
        self.modified: list[Any] = []
        self.subs: list[Any] = []
        self.subs.extend(
            [_Sub(self.subs, "RefPlane"), _Sub(self.subs, "ProfileFeature")]
        )

    def GetFirstSubFeature(self):
        return self.subs[0] if self.subs else None

    def GetTypeName2(self):
        return self.kind

    def GetDefinition(self):
        return self.data

    def ModifyDefinition(self, data, model, component):
        self.modified.append(data)
        if self.modify_ok:
            kind = data.WeldmentProfilePath.rsplit("\\\\", 1)[-1].rsplit("\\", 1)[-1]
            kind = kind.rsplit("/", 1)[-1][: -len(".sldlfp")]
            self.Name = f"{kind} {data.ConfigurationName}(1)"
        return self.modify_ok


class _MemberModel(_Model):
    def __init__(self, member: _Member | None) -> None:
        super().__init__()
        self.member = member
        self.bodies = [object()] * 3
        self.rebuilt = 0

    def FeatureByName(self, name):
        if self.member is not None and name == self.member.Name:
            return self.member
        return super().FeatureByName(name)

    def ForceRebuild3(self, _top):
        self.rebuilt += 1

    def BlankSketch(self):
        self.blanked = getattr(self, "blanked", 0) + 1


@pytest.fixture(autouse=True)
def _fakes(monkeypatch) -> None:
    monkeypatch.setattr(wm, "_dispatch_array", tuple)
    monkeypatch.setattr(feat, "_null_callout", lambda: None)


def _member_part(library: str, kind: str = "WeldMemberFeat") -> _MemberModel:  # noqa: F811
    path = f"{library}\\ansi inch\\square tube.sldlfp".replace("/", "\\")
    return _MemberModel(_Member(path, kind))


# ---- pure helpers -------------------------------------------------------------------


def test_profile_from_path_reads_both_layouts() -> None:
    root = r"C:\Lib"
    assert profile_from_path(root, r"c:\lib\ansi inch\square tube.sldlfp") == (
        "ansi inch",
        "square tube",
    )
    assert profile_from_path(root, r"C:\Lib\old\angle\1 x 1.sldlfp") == ("old", "angle")
    assert profile_from_path(root, r"C:\Other\x.sldlfp") == (None, None)
    assert profile_from_path(root, r"C:\Lib\a\b\c\d.sldlfp") == (None, None)


@pytest.mark.parametrize(
    ("args", "problem"),
    [
        ((None, None, None, []), "Nothing to change"),
        ((None, "iso", None, []), "needs both standard and profile_type"),
        ((None, None, None, [{"group": 0}]), "a number from 1"),
        ((None, None, None, [{"group": 1}, {"group": 1}]), "changed more than once"),
        (
            (None, None, None, [{"group": 1, "corner_treatment": "butt"}]),
            "is not one of",
        ),
        (
            (None, None, None, [{"group": 1, "gap_other_groups_mm": -1}]),
            "not be negative",
        ),
    ],
)
def test_member_edits_are_checked(args, problem) -> None:
    assert problem in check_member_edit(*args)


def test_a_good_member_edit_passes() -> None:
    assert check_member_edit("3 x 3", None, None, []) is None
    assert (
        check_member_edit(None, "iso", "pipe", [{"group": 2, "rotation_deg": 5}])
        is None
    )


# ---- read ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_get_structural_member_reads_profile_and_groups(library) -> None:  # noqa: F811
    model = _member_part(library)
    model.member.data.Groups[1].ApplyCornerTreatment = False
    model.member.data.Groups[1].GapForOtherGroups = 0.01
    model.member.data.Groups[1].Angle = math.radians(45)
    result = await _Harness(model, library=library).get_structural_member(
        "square tube 2 x 2 x 0.25(1)"
    )
    assert result.is_success, result.error
    data = result.data
    assert (data["standard"], data["profile_type"], data["size"]) == (
        "ansi inch",
        "square tube",
        "2 x 2 x 0.25",
    )
    assert data["groups"] == [
        {
            "group": 1,
            "segments": ["Line1", "Line2"],
            "corner_treatment": "miter",
            "gap_within_group_mm": 0.0,
            "gap_other_groups_mm": 0.0,
            "rotation_deg": 0.0,
            "align_with_segment": None,
            "align_axis": None,
        },
        {
            "group": 2,
            "segments": ["Line3"],
            "corner_treatment": "none",
            "gap_within_group_mm": 0.0,
            "gap_other_groups_mm": 10.0,
            "rotation_deg": 45.0,
            "align_with_segment": None,
            "align_axis": None,
        },
    ]
    assert model.member.data.released == 1


@pytest.mark.asyncio
async def test_a_member_outside_the_library_has_no_standard(library) -> None:  # noqa: F811
    model = _MemberModel(_Member(r"D:\custom\bar.sldlfp"))
    result = await _Harness(model, library=library).get_structural_member(
        "square tube 2 x 2 x 0.25(1)"
    )
    assert (result.data["standard"], result.data["profile_type"]) == (None, None)


@pytest.mark.asyncio
async def test_read_errors(library) -> None:  # noqa: F811
    harness = _Harness(_MemberModel(None), library=library)
    assert "No feature named 'x'" in (await harness.get_structural_member("x")).error
    weldment = _member_part(library, kind="WeldmentFeature")
    result = await _Harness(weldment, library=library).get_structural_member(
        "square tube 2 x 2 x 0.25(1)"
    )
    assert "is not a structural member (it is WeldmentFeature)" in result.error
    other = _Harness(_Model(doc_type=3))
    assert "needs an active part" in (await other.get_structural_member("x")).error


# ---- edit ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_a_size_change_keeps_the_profile_and_reports_the_rename(library) -> None:  # noqa: F811
    model = _member_part(library)
    harness = _Harness(model, library=library)
    result = await harness.edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="3 x 3 x 0.25"
    )
    assert result.is_success, result.error
    assert result.data["feature"] == "square tube 3 x 3 x 0.25(1)"
    assert result.data["renamed_from"] == "square tube 2 x 2 x 0.25(1)"
    assert result.data["size"] == "3 x 3 x 0.25"
    assert result.data["members"][0]["length_mm"] == 550.8
    assert result.data["body_count"] == 3
    assert model.rebuilt == 1


@pytest.mark.asyncio
async def test_group_changes_are_written_back(library) -> None:  # noqa: F811
    model = _member_part(library)
    harness = _Harness(model, library=library)
    result = await harness.edit_structural_member(
        "square tube 2 x 2 x 0.25(1)",
        groups=[
            {"group": 1, "corner_treatment": "none", "gap_within_group_mm": 5},
            {
                "group": 2,
                "corner_treatment": "miter",
                "gap_other_groups_mm": 10,
                "rotation_deg": 90,
            },
        ],
    )
    assert result.is_success, result.error
    assert result.data["renamed_from"] is None
    first, second = model.member.data.Groups
    assert (first.ApplyCornerTreatment, first.GapWithinGroup) == (False, 0.005)
    assert second.ApplyCornerTreatment is True and second.CornerTreatmentType == 1
    assert second.GapForOtherGroups == pytest.approx(0.01)
    assert second.Angle == pytest.approx(math.pi / 2)


@pytest.mark.asyncio
async def test_a_new_profile_comes_from_the_library(library) -> None:  # noqa: F811
    model = _member_part(library)
    harness = _Harness(model, library=library)
    result = await harness.edit_structural_member(
        "square tube 2 x 2 x 0.25(1)",
        size="1 x 1",
        standard="old",
        profile_type="angle",
    )
    assert result.is_success, result.error
    assert model.member.data.WeldmentProfilePath.endswith("1 x 1.sldlfp")
    assert model.member.data.ConfigurationName == ""


@pytest.mark.asyncio
async def test_a_size_outside_the_library_uses_the_file_sizes(library) -> None:  # noqa: F811
    model = _MemberModel(_Member(r"D:\custom\square tube.sldlfp"))
    harness = _Harness(model, library=library)
    ok = await harness.edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="3 X 3 X 0.25"
    )
    assert ok.data["size"] == "3 x 3 x 0.25"
    model = _MemberModel(_Member(r"D:\custom\square tube.sldlfp"))
    bad = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="9"
    )
    assert "Size '9' is not a size of D:\\custom\\square tube.sldlfp" in bad.error


@pytest.mark.asyncio
async def test_edit_errors_leave_the_part_unchanged(library) -> None:  # noqa: F811
    harness = _Harness(_Model(doc_type=2))
    assert (
        "needs an active part"
        in (await harness.edit_structural_member("x", size="1")).error
    )
    harness = _Harness(_member_part(library), library=library)
    assert "Nothing to change" in (await harness.edit_structural_member("x")).error

    model = _member_part(library)
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", groups=[{"group": 3, "rotation_deg": 1}]
    )
    assert "group 3 is out of range; the member has 2 group(s)" in result.error
    assert model.member.modified == [] and model.member.data.released == 1

    model = _member_part(library)
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="9 x 9"
    )
    assert "is not a size of 'square tube'" in result.error

    model = _member_part(library)
    model.member.modify_ok = False
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="3 x 3 x 0.25"
    )
    assert "SOLIDWORKS refused the edit" in result.error
    assert model.member.data.released == 1


class _TreeFeature:
    def __init__(self, tree: list[Any], name: str, kind: str, selectable: bool = True):
        self.tree = tree
        self.Name = name
        self.kind = kind
        self.selectable = selectable

    def GetTypeName2(self):
        return self.kind

    def GetNextFeature(self):
        index = self.tree.index(self)
        return self.tree[index + 1] if index + 1 < len(self.tree) else None

    def Select2(self, append, mark):
        self.tree.selected = self if self.selectable else None
        return self.selectable


class _Tree(list):
    selected: Any = None


class _TreeModel(_MemberModel):
    """A member whose size edit leaves a stray sketch at the top of the tree."""

    def __init__(self, member: _Member, stray_selectable: bool = True) -> None:
        super().__init__(member)
        self.tree = _Tree()
        self.tree.extend(
            [
                _TreeFeature(self.tree, "3DSketch1", "3DProfileFeature"),
                _TreeFeature(self.tree, "Sketch5", "ProfileFeature"),
            ]
        )
        modify = member.ModifyDefinition

        def _modify(data, model, component):
            ok = modify(data, model, component)
            self.tree.insert(
                1,
                _TreeFeature(self.tree, "Sketch11", "ProfileFeature", stray_selectable),
            )
            return ok

        member.ModifyDefinition = _modify

    def FirstFeature(self):
        return self.tree[0] if self.tree else None

    def EditDelete(self):
        if self.tree.selected is not None:
            self.tree.remove(self.tree.selected)
            self.tree.selected = None
        return True


@pytest.mark.asyncio
async def test_a_size_edit_removes_the_stray_profile_sketch(library) -> None:  # noqa: F811
    path = _member_part(library).member.data.WeldmentProfilePath
    model = _TreeModel(_Member(path))
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="3 x 3 x 0.25"
    )
    assert result.is_success, result.error
    assert result.data["removed_stray_sketches"] == ["Sketch11"]
    assert [f.Name for f in model.tree] == ["3DSketch1", "Sketch5"]
    # The member's own new profile sketch is hidden again.
    assert model.blanked == 1


@pytest.mark.asyncio
async def test_a_group_edit_hides_nothing_and_an_unselectable_sketch_stays(
    library,  # noqa: F811
) -> None:
    model = _member_part(library)
    await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", groups=[{"group": 1, "rotation_deg": 5}]
    )
    assert getattr(model, "blanked", 0) == 0
    model = _member_part(library)
    model.member.subs[1].selectable = False
    await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="3 x 3 x 0.25"
    )
    assert getattr(model, "blanked", 0) == 0


@pytest.mark.asyncio
async def test_a_stray_sketch_that_cannot_be_selected_is_left(library) -> None:  # noqa: F811
    path = _member_part(library).member.data.WeldmentProfilePath
    model = _TreeModel(_Member(path), stray_selectable=False)
    result = await _Harness(model, library=library).edit_structural_member(
        "square tube 2 x 2 x 0.25(1)", size="3 x 3 x 0.25"
    )
    assert result.data["removed_stray_sketches"] == []
    assert [f.Name for f in model.tree] == ["3DSketch1", "Sketch11", "Sketch5"]
