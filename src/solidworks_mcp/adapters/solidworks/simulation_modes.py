"""Frequency and buckling studies (add-frequency-buckling-studies).

Measured live on SOLIDWORKS 2025 (``spikes/simulation/probe_frequency_buckling.py``;
``com-api-pitfalls.md`` #55):

* ``CreateNewStudy3`` takes the analysis type (``swsAnalysisStudyType_e``):
  1 frequency, 2 buckling.
* The mode count is ``FrequencyStudyOptions.NoOfFrequencies`` (with
  ``Options`` 0, by count) or ``BucklingStudyOptions.BucklingModes``; both read
  back once set. SOLIDWORKS' defaults are 5 and 1.
* A load on a frequency study is used: it pre-stresses the part.

Pure helpers first (no COM, unit-tested directly), then the COM side.
"""

from __future__ import annotations

from typing import Any

#: ``swsAnalysisStudyType_e`` values of the study types the tools create.
ANALYSIS_TYPE_CODES = {"static": 0, "frequency": 1, "buckling": 2}
#: Study types that find modes (and take ``modes``).
MODAL_TYPES = ("frequency", "buckling")
#: SOLIDWORKS' default mode counts.
DEFAULT_MODES = {"frequency": 5, "buckling": 1}
#: The largest ``modes`` the tools accept.
MAX_MODES = 50
#: What a load does to a frequency study (in the load tools' replies).
PRESTRESS_NOTE = (
    "On a frequency study a load pre-stresses the part: compression lowers its "
    "natural frequencies and tension raises them."
)
_FREQUENCY_BY_COUNT = 0  # swsFrequencyStudyOption_e: a number of frequencies


def normalize_modes(study_type: str, modes: Any) -> int | None:
    """The mode count for a normalized ``study_type``.

    Args:
        study_type: ``static``, ``frequency`` or ``buckling``.
        modes: The requested count, or None for the type's default.

    Returns:
        int | None: The count; None for a static study.

    Raises:
        ValueError: ``modes`` on a static study, or not a whole number from 1
            to ``MAX_MODES``.
    """
    if study_type not in MODAL_TYPES:
        if modes is not None:
            raise ValueError(
                "modes applies to frequency and buckling studies, not to a "
                f"{study_type} study."
            )
        return None
    if modes is None:
        return DEFAULT_MODES[study_type]
    if isinstance(modes, bool) or not isinstance(modes, (int, float)):
        raise ValueError(
            f"modes must be a whole number from 1 to {MAX_MODES} (got {modes!r})."
        )
    if float(modes) != int(modes) or not 1 <= int(modes) <= MAX_MODES:
        raise ValueError(
            f"modes must be a whole number from 1 to {MAX_MODES} (got {modes!r})."
        )
    return int(modes)


def check_adaptive(study_type: str, adaptive: str) -> None:
    """Refuse an adaptive method on a frequency or buckling study.

    Raises:
        ValueError: When ``adaptive`` is not ``none`` on a modal study.
    """
    if study_type in MODAL_TYPES and adaptive != "none":
        raise ValueError(
            f"adaptive applies to static studies only; a {study_type} study takes "
            "adaptive 'none'."
        )


def with_prestress_note(data: dict[str, Any], study_type: str) -> dict[str, Any]:
    """``data`` with the pre-stress ``note`` when the study is a frequency study."""
    if study_type != "frequency":
        return data
    return {**data, "note": PRESTRESS_NOTE}


# ---- COM side ---------------------------------------------------------------------

_TYPE_NAMES = {code: name for name, code in ANALYSIS_TYPE_CODES.items()}


def study_kind(sess: Any, study: Any) -> str:
    """``static``, ``frequency``, ``buckling`` or ``other`` for an ``ICWStudy``."""
    code = sess._try(lambda: study.AnalysisType, 0)
    try:
        return _TYPE_NAMES.get(int(code), "other")
    except (TypeError, ValueError):
        return "other"


def set_study_modes(
    sess: Any, study: Any, study_type: str, modes: int | None
) -> int | None:
    """Set a modal study's mode count and return it as read back.

    Args:
        sess: The ``SimulationSession``.
        study: The ``ICWStudy``.
        study_type: Its normalized type.
        modes: The count to set, or None to leave the study's own.

    Returns:
        int | None: The count read back; None for a static study.
    """
    if study_type == "frequency":
        options = study.FrequencyStudyOptions
        if modes is not None:
            options.Options = _FREQUENCY_BY_COUNT
            options.NoOfFrequencies = modes
    elif study_type == "buckling":
        options = study.BucklingStudyOptions
        if modes is not None:
            options.BucklingModes = modes
    else:
        return None
    return study_modes(sess, study, study_type)


def study_modes(sess: Any, study: Any, study_type: str) -> int | None:
    """A modal study's mode count, or None (static, or unreadable)."""
    if study_type == "frequency":
        value = sess._try(lambda: study.FrequencyStudyOptions.NoOfFrequencies)
    elif study_type == "buckling":
        value = sess._try(lambda: study.BucklingStudyOptions.BucklingModes)
    else:
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None
