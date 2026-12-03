r"""Probe: the bodies of a frame part, read only (add-beam-simulation, task 5.2).

    .venv\Scripts\python.exe -I -u spikes\simulation\probe_beam_frame_layout.py <copy of the part>

Opens the part (use a copy), prints each solid body's name, mass, bounding
box, long axis and centreline end points (centre of mass +- half the extent
along the axis), the part's features and its studies, then closes it without
saving. Nothing is selected and nothing is changed.
"""

import asyncio
import sys

sys.path.insert(0, "src")

from solidworks_mcp.adapters.pywin32_adapter import PyWin32Adapter  # noqa: E402
from solidworks_mcp.adapters.solidworks import simulation_beams as B  # noqa: E402


def layout(sess):
    model = sess.flag(sess._adapter.currentModel, "GetBodies2")
    out = []
    for body in model.GetBodies2(0, False) or ():
        sess.flag(body, "GetMassProperties", "GetExtremePoint", "GetBodyBox")
        props = list(body.GetMassProperties(1.0))
        length = B._body_length_mm(sess, body)
        axes = B.principal_axes(props)
        centre = [v * 1000 for v in props[:3]]
        ends = None
        if length and axes:
            # Pick the axis whose extent matches the measured length.
            from solidworks_mcp.adapters.solidworks.io import _byref_double

            for axis in axes:
                pts = []
                for sign in (1, -1):
                    o = (_byref_double(), _byref_double(), _byref_double())
                    body.GetExtremePoint(
                        sign * axis[0], sign * axis[1], sign * axis[2], *o
                    )
                    pts.append([x.value * 1000 for x in o])
                extent = sum((pts[0][k] - pts[1][k]) * axis[k] for k in range(3))
                if abs(extent - length) < 1e-6:
                    ends = [
                        [
                            round(centre[k] + s * axis[k] * length / 2, 2)
                            for k in range(3)
                        ]
                        for s in (-1, 1)
                    ]
                    break
        box = [round(v * 1000, 2) for v in body.GetBodyBox()]
        out.append(
            {
                "name": body.Name,
                "volume_mm3": round(props[3] * 1e9, 1),
                "box_mm": box,
                "length_mm": round(length, 2) if length else None,
                "ends_mm": ends,
            }
        )
    return out


async def main(path):
    a = PyWin32Adapter({})
    await a.connect()
    opened = await a.open_model(path)
    print("open", opened.status, opened.error, flush=True)
    try:
        r = a._sim("probe_layout", layout)
        for row in r.data if r.is_success else [r.error]:
            print(row, flush=True)
        feats = await a.list_features()
        print(
            "features",
            str(feats.data if feats.is_success else feats.error)[:600],
            flush=True,
        )
        studies = await a.list_studies()
        print(
            "studies", studies.data if studies.is_success else studies.error, flush=True
        )
        mass = await a.get_mass_properties()
        print("mass kg", mass.data.mass if mass.is_success else mass.error, flush=True)
        mat = await a.get_material()
        print("material", mat.data if mat.is_success else mat.error, flush=True)
    finally:
        print("close", (await a.close_model(save=False)).status, flush=True)
        await a.disconnect()


asyncio.run(main(sys.argv[1]))
