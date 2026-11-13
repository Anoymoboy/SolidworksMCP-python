"""Probe: where Trim/Extend's gap applies (end trim vs butt, option flags).

The overshooting X bar (x -100..400 at y = 150) is end-trimmed against the
Y bar (x = 0), and the L butt-joined, each with a 2 mm gap and options
0, 1, 2, 4, 8. The cut list lengths show whether the gap was applied.

    $env:PYTHONPATH = "src;spikes\\weldments"
    .venv\\Scripts\\python.exe spikes\\weldments\\probe_trim_gap.py
"""

from __future__ import annotations

import asyncio

from probe_trim_cap_gusset import body_at, build_groups, summary
from spike_weldment import dispatch_array, op

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter
from solidworks_mcp.adapters.solidworks import sheet_metal as sm


async def main() -> None:
    adapter = PyWin32Adapter({})
    await adapter.connect()
    import sys

    plan = ((("end_trim", 0), (9, 10, 12, 16, 24, 32)), (("miter", 1), (8,)), (("butt2", 3), (8,)))
    if sys.argv[1:] != ["more"]:
        plan = ((("end_trim", 0), (0, 1, 2, 4, 8)), (("butt1", 2), (0, 1, 2, 4, 8)))
    for (kind, end_cond), option_set in plan:
        for options in option_set:
            assert (await adapter.create_part()).is_success
            if kind == "end_trim":
                op(adapter, "b", lambda: build_groups(
                    adapter, [[([0, 0, 0], [0, 300, 0])], [([-100, 150, 0], [400, 150, 0])]]))
                trim_pt, bound_pt = [300, 175.4, 0], [0, 50, 25.4]
            else:
                op(adapter, "b", lambda: build_groups(
                    adapter, [[([0, 0, 0], [400, 0, 0]), ([0, 0, 0], [0, 300, 0])]]))
                trim_pt, bound_pt = [200, 25.4, 0], [25.4, 150, 0]

            def _trim(end_cond=end_cond, options=options, t=trim_pt, b=bound_pt):
                sm._flag(adapter.currentModel, "ForceRebuild3").ForceRebuild3(True)
                x_body, _ = body_at(adapter, t)
                bound, _ = body_at(adapter, b)
                fm = sm._flag(adapter.currentModel.FeatureManager, "InsertWeldmentTrimFeature2")
                f = fm.InsertWeldmentTrimFeature2(end_cond, options, 0.002,
                                                  dispatch_array([x_body]), dispatch_array([bound]))
                return None if f is None else f.Name

            r = op(adapter, "trim", _trim)
            boxes = op(adapter, "s", lambda: summary(adapter))["bodies"]
            print("GAP", kind, "opt", options, r, sorted(boxes))
            await adapter.close_model(False)


if __name__ == "__main__":
    asyncio.run(main())
