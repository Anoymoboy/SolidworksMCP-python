"""The shelf bracket demo: design a part, test it, change it until it passes.

One live test, recorded for the Demos page (``docs/demos.md#shelf-bracket``).
It opens on the prompt, then runs every tool call of
``scripts/demo_shelf_bracket.py``'s ``build()`` (the same function, so the
demo and the script cannot drift apart) through the registered MCP tools,
each call a captioned frame:

- a plain aluminium L bracket is modelled and loaded in a static study, and
  fails both limits;
- a gusset is added and the study is run again: it passes with room to spare;
- the plate and gusset are stepped down through the stock gauges, the study
  run again for each, until one fails; the last gauge that passed is kept;
- that design is solved in a buckling study as well;
- it is checked, saved, exported as STEP and drawn on an A3 sheet.

The numbers are SOLIDWORKS Simulation's, read back with ``get_study_results``;
the test only requires the story they tell (fail, pass, lighter until a gauge
fails, the lightest pass kept and stable).

Record it with::

    powershell -ExecutionPolicy Bypass -File tests\\scripts\\live_demo.ps1 `
        -Test tests/live/test_live_sw_shelf_bracket_demo.py `
        -CaptureDir docs/assets/demos/shelf-bracket -Record -PromptSeconds 12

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

_SCRIPT = Path(__file__).resolve().parents[2] / "scripts" / "demo_shelf_bracket.py"

PROMPT = (
    "I need a wall bracket for a shelf 200 mm deep, in 6061-T6 aluminium. Each "
    "bracket carries 250 N on its arm. Start with a plain L from 5 mm plate, 40 mm "
    "wide and 130 mm down the wall, with two M6 clearance holes for the wall and "
    "two 5 mm holes for the shelf, and test it. It must keep a safety factor of at "
    "least 2 against yield, and the tip of the arm may sag 1 mm at most. If it "
    "fails, fix the design. Then make it as light as stock plate allows (4, 3, 2 "
    "or 1.5 mm) while it still passes, and check the one you keep for buckling. "
    "Give me the part, a STEP file and a dimensioned drawing."
)
_PROMPT_MAX_LINES = 14
_PROMPT_WRAP_CHARS = 70

#: swStandardViews_e (swconst.tlb): the isometric view.
_ISO_VIEW = 7
#: Calls after which the camera turns to the isometric view and fits the part.
_LOOK_AFTER = {"create_extrusion", "add_rib"}


def _load_script() -> Any:
    """Import ``scripts/demo_shelf_bracket.py``, which is not a package."""
    spec = importlib.util.spec_from_file_location("demo_shelf_bracket", _SCRIPT)
    assert spec is not None and spec.loader is not None, _SCRIPT
    module = importlib.util.module_from_spec(spec)
    sys.modules.setdefault("demo_shelf_bracket", module)
    spec.loader.exec_module(module)
    return module


def _look(adapter: Any, view: int) -> None:
    """Point the camera for the demo: a standard view, zoomed to fit.

    Staging for the recording, not a tool call: an agent does not need it.
    """
    model = adapter.currentModel
    adapter._attempt(lambda: model.ShowNamedView2("", view), default=None)
    adapter._zoom_to_fit(model)


def _brief(result: dict[str, Any]) -> dict[str, Any]:
    """The part of a reply worth a caption: its message and what it measured."""
    shown: dict[str, Any] = {"message": result.get("message")}
    change = result.get("measured_change")
    if change:
        shown["volume_delta_mm3"] = change.get("volume_delta_mm3")
        shown["volume_after_mm3"] = change.get("volume_after_mm3")
    if "verdict" in result:
        shown["verdict"] = result["verdict"]
    data = result.get("data")
    if isinstance(data, dict) and "von_mises_mpa" in data:
        shown["max_von_mises_mpa"] = data["von_mises_mpa"]["max"]["value"]
        shown["factor_of_safety_min"] = data["factor_of_safety"]["min"]
        shown["displacement_mm"] = data["displacement_mm"]["max_resultant"]["value"]
    if isinstance(data, dict) and "critical_load_factor" in data:
        shown["buckling_load_factor"] = data["critical_load_factor"]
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
        if name in _LOOK_AFTER:
            _look(self.adapter, _ISO_VIEW)
        brief = _brief(result)
        brief["message"] = self._local(str(brief["message"]))
        evidence(label, brief, call=shown)
        return result

    def note(self, label: str, payload: Any) -> None:
        """A judgement made between calls (a design against the limits)."""
        evidence(f"the agent's check: {label}", payload)


@pytest.mark.asyncio
@pytest.mark.timeout(1800)  # paced for a demo: a hold on every frame
async def test_shelf_bracket_designed_by_simulation(
    scratch: Any, tmp_path: Path
) -> None:
    """A bracket that fails its load case is fixed, lightened to the limit and drawn."""
    script = _load_script()
    bracket = script.Bracket()
    adapter = scratch.adapter
    call = _Session(await script._tools(adapter), adapter, tmp_path)
    names = ("ShelfBracket.SLDPRT", "ShelfBracket.step", "SB-001.SLDDRW", "SB-001.pdf")
    scratch.written_files += [str(tmp_path / name) for name in names]

    evidence(
        "the prompt",
        textwrap.wrap(PROMPT, _PROMPT_WRAP_CHARS),
        max_lines=_PROMPT_MAX_LINES,
    )

    built = await script.build(bracket, tmp_path, call)

    for name in names:
        assert (tmp_path / name).is_file(), name
    plain, gusset, *lighter = built["designs"]
    kept = built["kept"]
    assert not plain["passes"], plain
    assert gusset["passes"], gusset
    # The search went on until a gauge failed, then kept the lightest pass.
    assert any(not d["passes"] for d in lighter), built
    assert kept["passes"] and kept["mass_g"] < gusset["mass_g"], built
    assert kept["mass_g"] == min(d["mass_g"] for d in built["designs"] if d["passes"])
    assert kept["factor_of_safety"] >= bracket.min_safety_factor
    assert kept["tip_sag_mm"] <= bracket.max_sag
    assert kept["buckling_load_factor"] >= bracket.min_buckling_factor
    assert call.results["verify_model"]["verdict"] == "pass"

    evidence(
        f"the drawing of the design kept: {len(call.calls)} tool calls, all successful",
        {
            "designs": [
                {
                    k: d[k]
                    for k in (
                        "design",
                        "factor_of_safety",
                        "tip_sag_mm",
                        "mass_g",
                        "passes",
                    )
                }
                for d in built["designs"]
            ],
            "kept": {k: kept[k] for k in ("design", "buckling_load_factor")},
            "saved": list(names),
        },
    )
