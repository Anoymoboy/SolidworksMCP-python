"""The bench vise demo: a working mechanism, from a brief to its drawings.

One live test, recorded for the top of the README and the Demos page
(``docs/demos.md#bench-vise``). It opens on the prompt, then runs every tool
call of ``scripts/demo_bench_vise.py``'s ``build()`` (the same function, so
the demo and the script cannot drift apart) through the registered MCP tools,
each call a captioned frame:

- the body: an extruded side profile, lugs, the guide way, Hole Wizard holes,
  fillets and a chamfer, then a static study with the clamping force;
- the sliding jaw, a serrated jaw plate (one groove, patterned), and the
  lead screw with a thread cut by sweeping its section along a helix;
- the handle, its knob, the retaining pin and a countersunk screw;
- the assembly: twelve components, sixteen mates, no interference, the jaw
  swept over its travel, open and closed poses, an exploded view, a
  cut-away and a STEP file;
- two drawings: the assembly with a BOM and balloons, and the body with a
  section along the screw.

The numbers are SOLIDWORKS', read back by the tools; the test requires the
ones a hand calculation gives (volumes, the thread's metal, the jaw's gap at
every pose) and the story the rest tell (the body holds the clamping force,
nothing collides).

Record it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_bench_vise_demo.py `
        -CaptureDir docs/assets/demos/bench-vise -Record -PromptSeconds 12

Collected only with ``SOLIDWORKS_MCP_RUN_REAL_INTEGRATION=1`` on Windows (see
``tests/live/conftest.py``). Needs SOLIDWORKS Simulation.
"""

from __future__ import annotations

import importlib.util
import json
import os
import sys
import textwrap
from pathlib import Path
from typing import Any

import pytest

from tests.live.evidence import evidence, starting

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_bench_vise.py"

PROMPT = (
    "Design a bench vise with 100 mm jaws that opens 100 mm. A cast-iron body "
    "with the fixed jaw, a guide way and four M10 mounting holes. A sliding jaw "
    "driven by a 16 mm screw with a real 4 mm pitch thread and a T-handle, and "
    "a pin that pulls the jaw back. Serrated steel jaw plates on countersunk M5 "
    "screws. Check that the body takes a 10 kN clamping force with a safety "
    "factor of at least 4 and that the fixed jaw moves less than 0.05 mm. Prove "
    "the jaw slides over its whole travel without a collision and keep open and "
    "closed poses. Then give me an exploded view, a cut-away, an assembly "
    "drawing with a BOM, a body drawing with a section, and a STEP file."
)
_PROMPT_MAX_LINES = 14
_PROMPT_WRAP_CHARS = 70

#: swStandardViews_e (swconst.tlb): the isometric view.
_ISO_VIEW = 7
#: Calls after which the camera turns to the isometric view and fits the model.
_LOOK_AFTER = {
    "create_extrusion",
    "create_cut_extrude",
    "create_revolve",
    "create_cut_sweep",
    "create_helix",
    "add_hole",
    "add_fillet",
    "add_chamfer",
    "pattern_linear",
    "insert_component",
    "insert_components",
    "add_mate",
    "add_explode_step",
    "set_exploded",
    "set_model_section",
    "activate_configuration",
}

_FILES = (
    "Body.SLDPRT",
    "SlidingJaw.SLDPRT",
    "JawPlate.SLDPRT",
    "LeadScrew.SLDPRT",
    "Handle.SLDPRT",
    "Knob.SLDPRT",
    "Pin.SLDPRT",
    "JawScrew.SLDPRT",
    "BenchVise.SLDASM",
    "BenchVise.step",
    "BenchVise.png",
    "BenchVise-exploded.png",
    "BenchVise-section.png",
    "BV-100.SLDDRW",
    "BV-100.pdf",
    "BV-101.SLDDRW",
    "BV-101.pdf",
)


def _load_script() -> Any:
    """Import ``scripts/demo_bench_vise.py``, which is not a package."""
    spec = importlib.util.spec_from_file_location("demo_bench_vise", _SCRIPT)
    assert spec is not None and spec.loader is not None, _SCRIPT
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("demo_bench_vise", module)
    spec.loader.exec_module(module)
    return module


def _look(adapter: Any, view: int) -> None:
    """Point the camera for the demo: a standard view, zoomed to fit.

    Staging for the recording, not a tool call: an agent does not need it.
    """
    model = adapter.currentModel
    if model is None:
        return
    adapter._attempt(lambda: model.ShowNamedView2("", view), default=None)
    adapter._zoom_to_fit(model)


def _brief(result: dict[str, Any]) -> dict[str, Any]:
    """The part of a reply worth a caption: its message and what it measured."""
    shown: dict[str, Any] = {"message": result.get("message")}
    change = result.get("measured_change")
    if change:
        shown["volume_after_mm3"] = change.get("volume_after_mm3")
    if "verdict" in result:
        shown["verdict"] = result["verdict"]
    data = result.get("data")
    if isinstance(data, dict):
        if "first_collision" in data:
            shown["first_collision"] = data["first_collision"]
        if "von_mises_mpa" in data:
            shown["max_von_mises_mpa"] = data["von_mises_mpa"]["max"]["value"]
            shown["factor_of_safety_min"] = data["factor_of_safety"]["min"]
    return shown


class _Session:
    """Calls the registered MCP tools; each call is a captioned frame.

    Takes the place of the script's ``Session`` in ``build()``. Paths under
    the test's folder are shown relative to it, so no local path is
    published in a caption.
    """

    def __init__(self, tools: dict[str, Any], adapter: Any, folder: Path) -> None:
        self.tools = tools
        self.adapter = adapter
        self.prefix = str(folder) + os.sep
        self.calls: list[dict[str, Any]] = []
        self.results: dict[str, dict[str, Any]] = {}

    def _local(self, text: str) -> str:
        """``text`` without the test folder, as plain or JSON-escaped text."""
        for prefix, shown in ((self.prefix, ""), (self.prefix.rstrip(os.sep), ".")):
            text = text.replace(json.dumps(prefix)[1:-1], shown).replace(prefix, shown)
        return text

    async def __call__(
        self, name: str, args: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        """Call one tool, caption it, and require success."""
        label = f"tool call {len(self.calls) + 1}: {name}"
        shown = self._local(f"{name}({json.dumps(args or {}, ensure_ascii=False)})")
        starting(label, shown)
        tool = self.tools[name]
        result: dict[str, Any] = await (tool() if args is None else tool(args))
        self.calls.append({"tool": name, "args": args or {}})
        self.results[name] = result
        assert result.get("status") == "success", f"{name}: {result.get('message')}"
        assert result.get("verdict") != "fail", f"{name}: {result.get('message')}"
        if name in _LOOK_AFTER:
            _look(self.adapter, _ISO_VIEW)
        brief = _brief(result)
        brief["message"] = self._local(str(brief["message"]))
        evidence(label, brief, call=shown)
        return result

    def note(self, label: str, payload: Any) -> None:
        """A judgement made between calls (a number against a hand calculation)."""
        evidence(f"the agent's check: {label}", payload)


@pytest.mark.asyncio
@pytest.mark.timeout(3600)  # paced for a demo: a hold on every frame
async def test_bench_vise_from_brief_to_drawings(scratch: Any, tmp_path: Path) -> None:
    """Eight parts become a vise that moves, holds its load and is drawn."""
    script = _load_script()
    vise = script.Vise()
    adapter = scratch.adapter
    call = _Session(await script._tools(adapter), adapter, tmp_path)
    scratch.written_files += [str(tmp_path / name) for name in _FILES]

    evidence(
        "the prompt",
        textwrap.wrap(PROMPT, _PROMPT_WRAP_CHARS),
        max_lines=_PROMPT_MAX_LINES,
    )

    built = await script.build(vise, tmp_path, call)

    for name in _FILES:
        assert (tmp_path / name).is_file(), name
    check = built["clamp_check"]
    assert check["passes"], check
    assert check["factor_of_safety"] >= vise.min_safety_factor
    assert check["jaw_movement_mm"] <= vise.max_jaw_movement
    thread = built["thread"]
    assert thread["removed_mm3"] == pytest.approx(thread["by_hand_mm3"], rel=0.03)
    sweep = built["assembly"]["sweep"]
    assert sweep["collisions"] == 0, sweep
    # The plates' gap at each pose is the jaw opening: 2 mm to fully open.
    assert sweep["jaw_gap_mm"][0] == pytest.approx(2.0, abs=0.05)
    assert sweep["jaw_gap_mm"][-1] == pytest.approx(vise.opening, abs=0.05)
    assert call.results["verify_model"]["verdict"] == "pass"
    assert call.results["verify_configuration_poses"]["status"] == "success"
    assert built["assembly"]["mass_kg"] > 0

    _look(adapter, _ISO_VIEW)
    evidence(
        f"the vise: {len(call.calls)} tool calls, all successful",
        {
            "clamp_check": check,
            "thread": thread,
            "travel": sweep,
            "vise_mass_kg": built["assembly"]["mass_kg"],
            "saved": list(_FILES),
        },
    )
