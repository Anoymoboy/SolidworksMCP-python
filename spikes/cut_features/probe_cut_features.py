r"""Probe: revolved, swept and lofted cuts (add-cut-features, task 1.1).

One case per process, in process through the adapter:

    $env:PYTHONPATH = "src"
    .venv\Scripts\python.exe -u spikes\cut_features\probe_cut_features.py <case>

Only documents the probe opened are closed, without saving.

Cases: revolve, sweep, circular, loft.
"""

from __future__ import annotations

import asyncio
import glob
import math
import sys

from solidworks_mcp.adapters.base import ExtrusionParameters, RevolveParameters
from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import part_features as pf
from solidworks_mcp.adapters.solidworks.com_utils import flag
from solidworks_mcp.adapters.solidworks.features import (
    _profile_feature_names,
    _select_named_feature,
)
from solidworks_mcp.adapters.solidworks.io import _sw_type_info

CASES = ("revolve", "sweep", "circular", "loft")


def p(*a):
    print(*a, flush=True)


def template():
    found = sorted(
        glob.glob(r"C:\ProgramData\SOLIDWORKS\SOLIDWORKS 20*\templates\Part.PRTDOT")
    )
    return found[-1] if found else None


def tryp(label, fn):
    try:
        got = fn()
        p(label, got)
        return got
    except Exception as exc:  # noqa: BLE001 - a probe reports every failure
        p(label, "raised", repr(exc)[:300])
        return None


def manager(a):
    fm = _sw_type_info.flagged(a.currentModel.FeatureManager, "IFeatureManager")
    flag(a, fm, "FeatureRevolve2", "InsertCutSwept5", "InsertCutBlend")
    return fm


def volume(a, label, hand=None):
    snap = pf.snapshot(a)
    p(
        f"[{label}] volume",
        snap["volume_mm3"],
        "bodies",
        snap["body_count"],
        "hand",
        hand,
    )
    return snap["volume_mm3"]


def newest(a, label):
    feat, name = pf.newest_feature(a)
    p(f"[{label}] newest feature", name)


async def block(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 40)).is_success
    assert (await a.exit_sketch()).is_success
    assert (await a.create_extrusion(ExtrusionParameters(depth=20))).is_success
    box = pf.snapshot(a)["box_size_mm"]
    p("block box", box)


async def case_revolve(a):
    assert (await a.create_part(template=template())).is_success
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(0, 0, 60, 10)).is_success
    assert (await a.add_centerline(0, 0, 60, 0)).is_success
    assert (await a.exit_sketch()).is_success
    r = await a.create_revolve(RevolveParameters(angle=360))
    p("shaft", r.is_success, r.error)
    v0 = volume(a, "shaft", round(math.pi * 100 * 60, 2))
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(20, 8, 30, 10)).is_success
    assert (await a.add_centerline(0, 0, 60, 0)).is_success
    assert (await a.exit_sketch()).is_success
    names = _profile_feature_names(a)
    p("sketches", names)
    fm = manager(a)
    a.currentModel.ClearSelection2(True)
    tryp("select groove sketch", lambda: _select_named_feature(a, names[-1], 0, False))
    got = tryp(
        "FeatureRevolve2(cut)",
        lambda: fm.FeatureRevolve2(
            True,
            True,
            False,
            True,
            False,
            False,
            0,
            0,
            2 * math.pi,
            0.0,
            False,
            False,
            0.0,
            0.0,
            0,
            0.0,
            0.0,
            True,
            False,
            True,
        ),
    )
    p("  returned", type(got).__name__)
    newest(a, "after revolve cut")
    v1 = volume(a, "after revolve cut")
    p(
        "removed",
        None if v0 is None or v1 is None else round(v0 - v1, 3),
        "hand",
        round(math.pi * 36 * 10, 3),
    )


async def case_sweep(a, circular=False):
    await block(a)
    v0 = volume(a, "block", 48000)
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_line(0, 0, 60, 0)).is_success
    assert (await a.exit_sketch()).is_success
    path = _profile_feature_names(a)[-1]
    profile = None
    if not circular:
        assert (await a.create_sketch("Right")).is_success
        assert (await a.add_circle(0, 0, 3)).is_success
        assert (await a.exit_sketch()).is_success
        profile = _profile_feature_names(a)[-1]
    p("path", path, "profile", profile)
    fm = manager(a)
    a.currentModel.ClearSelection2(True)
    if profile:
        tryp(
            "select profile mark 1", lambda: _select_named_feature(a, profile, 1, False)
        )
    tryp(
        "select path mark 4",
        lambda: _select_named_feature(a, path, 4, profile is not None),
    )
    got = tryp(
        "InsertCutSwept5",
        lambda: fm.InsertCutSwept5(
            False,
            False,
            0,
            False,
            False,
            0,
            0,
            False,
            0.0,
            0.0,
            0,
            0,
            True,
            True,
            0.0,
            True,
            False,
            False,
            False,
            circular,
            0.006 if circular else 0.0,
            0,
        ),
    )
    p("  returned", type(got).__name__)
    newest(a, "after swept cut")
    v1 = volume(a, "after swept cut")
    p(
        "removed",
        None if v0 is None or v1 is None else round(v0 - v1, 3),
        "hand (quarter) ",
        round(math.pi * 9 * 60 / 4, 3),
    )


async def case_circular(a):
    await case_sweep(a, circular=True)


async def case_loft(a):
    await block(a)
    v0 = volume(a, "block", 48000)
    assert (await a.create_sketch("Front")).is_success
    assert (await a.add_rectangle(20, 10, 40, 30)).is_success
    assert (await a.exit_sketch()).is_success
    first = _profile_feature_names(a)[-1]
    plane = await a.create_reference_plane("Front Plane", offset=10)
    p("plane", plane.is_success, plane.data, plane.error)
    assert (await a.create_sketch(plane.data["name"])).is_success
    assert (await a.add_rectangle(25, 15, 35, 25)).is_success
    assert (await a.exit_sketch()).is_success
    second = _profile_feature_names(a)[-1]
    p("profiles", first, second)
    fm = manager(a)
    a.currentModel.ClearSelection2(True)
    tryp("select first mark 1", lambda: _select_named_feature(a, first, 1, False))
    tryp("select second mark 1", lambda: _select_named_feature(a, second, 1, True))
    got = tryp(
        "InsertCutBlend",
        lambda: fm.InsertCutBlend(
            False, True, False, 1.0, 0, 0, False, 0.0, 0.0, 0, True, True
        ),
    )
    p("  returned", type(got).__name__)
    newest(a, "after lofted cut")
    v1 = volume(a, "after lofted cut")
    p(
        "removed",
        None if v0 is None or v1 is None else round(v0 - v1, 3),
        "hand",
        round(10 / 3 * (400 + 100 + 200), 3),
    )


def open_titles(a):
    docs = a._attempt(lambda: a.swApp.GetDocuments(), default=None) or []
    titles = []
    for doc in docs:
        doc = _sw_type_info.flagged(doc, "IModelDoc2")
        flag(a, doc, "GetTitle")
        title = a._attempt(lambda d=doc: d.GetTitle())
        if title:
            titles.append(str(title))
    return titles


async def main(case):
    a = PyWin32Adapter({})
    await a.connect()
    before = set(open_titles(a))
    p("already open (left alone)", sorted(before))
    try:
        await globals()[f"case_{case}"](a)
    finally:
        for title in open_titles(a):
            if title not in before:
                p(
                    "close",
                    title,
                    a._attempt(lambda t=title: a.swApp.CloseDoc(t), default="X"),
                )
        await a.disconnect()


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in CASES:
        sys.exit(f"usage: probe_cut_features.py {{{'|'.join(CASES)}}}")
    asyncio.run(main(sys.argv[1]))
