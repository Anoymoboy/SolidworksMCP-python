"""Frequency and buckling helpers (adapters/solidworks/simulation_modes.py)."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any

import pytest

from solidworks_mcp.adapters.solidworks import simulation_modes as modes


class _Sess:
    """The one ``SimulationSession`` member the helpers use."""

    @staticmethod
    def _try(fn: Any, default: Any = None) -> Any:
        try:
            return fn()
        except Exception:  # noqa: BLE001 - mirror SimulationSession._try
            return default


def test_normalize_modes_defaults_and_limits() -> None:
    assert modes.normalize_modes("frequency", None) == 5
    assert modes.normalize_modes("buckling", None) == 1
    assert modes.normalize_modes("frequency", 50) == 50
    assert modes.normalize_modes("buckling", 3.0) == 3
    assert modes.normalize_modes("static", None) is None
    with pytest.raises(ValueError, match="not to a static study"):
        modes.normalize_modes("static", 2)
    for bad in (0, 51, 2.5, True, "3"):
        with pytest.raises(ValueError, match="whole number from 1 to 50"):
            modes.normalize_modes("frequency", bad)


def test_check_adaptive() -> None:
    modes.check_adaptive("static", "h")
    modes.check_adaptive("frequency", "none")
    with pytest.raises(ValueError, match="a buckling study takes adaptive 'none'"):
        modes.check_adaptive("buckling", "h")


def test_with_prestress_note() -> None:
    data = {"name": "Force-1"}
    assert modes.with_prestress_note(data, "static") is data
    assert modes.with_prestress_note(data, "buckling") is data
    noted = modes.with_prestress_note(data, "frequency")
    assert noted == {"name": "Force-1", "note": modes.PRESTRESS_NOTE}
    assert "note" not in data


def test_study_kind() -> None:
    sess = _Sess()
    for code, name in ((0, "static"), (1, "frequency"), (2, "buckling"), (3, "other")):
        assert modes.study_kind(sess, SimpleNamespace(AnalysisType=code)) == name
    assert modes.study_kind(sess, SimpleNamespace(AnalysisType="x")) == "other"
    assert modes.study_kind(sess, SimpleNamespace(AnalysisType=None)) == "other"


def test_set_and_read_study_modes() -> None:
    sess = _Sess()
    study = SimpleNamespace(
        FrequencyStudyOptions=SimpleNamespace(NoOfFrequencies=5, Options=1),
        BucklingStudyOptions=SimpleNamespace(BucklingModes=1),
    )
    assert modes.set_study_modes(sess, study, "frequency", 4) == 4
    assert study.FrequencyStudyOptions.Options == 0
    assert modes.set_study_modes(sess, study, "buckling", 3) == 3
    assert modes.set_study_modes(sess, study, "buckling", None) == 3  # left as is
    assert modes.set_study_modes(sess, study, "frequency", None) == 4
    assert modes.set_study_modes(sess, study, "static", 4) is None
    assert modes.study_modes(sess, study, "static") is None
    unreadable = SimpleNamespace()
    assert modes.study_modes(sess, unreadable, "frequency") is None
    assert modes.study_modes(sess, unreadable, "buckling") is None
