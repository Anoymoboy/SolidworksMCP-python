"""Tests for the tool error classifier (spec: tools/error-boundary)."""

from __future__ import annotations

import pytest

from solidworks_mcp.tools.error_classifier import (
    DISP_E_MEMBERNOTFOUND,
    DISP_E_TYPEMISMATCH,
    INTERNAL,
    OPERATION_FAILED,
    RPC_E_DISCONNECTED,
    RPC_S_CALL_FAILED,
    RPC_S_SERVER_UNAVAILABLE,
    ErrorClassifier,
    ErrorRule,
    extract_hresult,
)


class _ComError(Exception):
    """Stand-in for ``pywintypes.com_error`` (args[0] is the HRESULT)."""


@pytest.fixture
def classifier() -> ErrorClassifier:
    return ErrorClassifier()


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("A boundary cut needs an existing solid body", "invalid_input"),
        (
            "Error in save_file: Failed to save file: SolidWorks did not write "
            "C:\\p\\a.sldprt (Save3 error 2: the file is read-only); its changes "
            "are still unsaved.",
            "save_failed",
        ),
        (
            "Failed to save file: this document has never been saved, so it has no "
            "file yet.",
            "save_failed",
        ),
        (
            "Failed to save as: C:\\p\\b.sldprt is open in SolidWorks with unsaved "
            "changes.",
            "save_failed",
        ),
        (
            "C:\\o\\p.pdf is in use and was not replaced: close it in the program "
            "that has it open",
            "invalid_input",
        ),
        (
            "file_path must end in .sldprt (got 'a.jpg'); nothing was written.",
            "invalid_input",
        ),
        (
            "model_path C:\\p\\a.sldprt is not the active document (never saved)",
            "invalid_input",
        ),
        (
            "D1@LPattern1 is a count: give a whole number, not 2.5.",
            "invalid_input",
        ),
        (
            "SOLIDWORKS built no boundary cut: solid volume unchanged",
            "feature_not_built",
        ),
        (
            "SOLIDWORKS built no boundary boss from direction 1 ['Sketch1']",
            "feature_not_built",
        ),
        ("Could not measure boundary feature solid volume", "operation_failed"),
        ("arc_condition needs an arc endpoint.", "invalid_input"),
        ("Give x_mm and y_mm together or use position_mm alone.", "invalid_input"),
        (
            "features must be a nonempty list of feature or sketch names.",
            "invalid_input",
        ),
        (
            "create_route builds electrical harnesses only: x.sldprt started a piping route",
            "routing_not_electrical",
        ),
        ("Cannot remove imported dimension D1@Boss in Front.", "operation_failed"),
        ("Arc condition failed at endpoint 1.", "operation_failed"),
        (
            "COM error in add_line: (-2147023174, 'The RPC server is unavailable.', None, None)",
            "solidworks_unavailable",
        ),
        (
            f"COM error in close_model: ({RPC_E_DISCONNECTED}, 'disconnected', None, None)",
            "solidworks_unavailable",
        ),
        (
            f"COM error in create_part: ({RPC_S_CALL_FAILED}, 'call failed', None, None)",
            "solidworks_unavailable",
        ),
        ("samples must be a whole number from 2 to 1000.", "invalid_input"),
        ("reference_mm must be a model point [x, y, z] in mm.", "invalid_input"),
        ("Motion trace coordinates must be finite.", "invalid_input"),
        ("trace_motion_point works on an assembly.", "invalid_input"),
        ("SOLIDWORKS could not restore motion time to 0.1 s.", OPERATION_FAILED),
        ("Not connected to SolidWorks", "solidworks_unavailable"),
        ("SolidWorks application is not connected", "solidworks_unavailable"),
        ("SolidWorks is not running in this session", "solidworks_unavailable"),
        ("Circuit breaker is open for select_feature", "circuit_open"),
        (
            "Body 'gone' is not a body of the study (use a body name from "
            "set_study_beams' reply or a point on the body, mm).",
            "invalid_input",
        ),
        ("Point [1.0, 2.0, 3.0] is on no body of the study", "invalid_input"),
        (
            "Body 'no such body' is not a body of the study (use a body name).",
            "invalid_input",
        ),
        ("element must be 'beam', 'truss' or 'solid', not 'shell'.", "invalid_input"),
        (
            "shear_factor_y applies to beams and trusses, not to element 'solid'.",
            "invalid_input",
        ),
        (
            "set_study_beams needs a static, frequency or buckling study; 'F' is "
            "other.",
            "invalid_input",
        ),
        (
            "modes applies to frequency and buckling studies, not to a static study.",
            "invalid_input",
        ),
        ("modes must be a whole number from 1 to 50 (got 0).", "invalid_input"),
        (
            "add_contact_set: contacts and connectors join components of an "
            "assembly, and the active document is a part.",
            "invalid_input",
        ),
        ("contact_type must be one of bonded, free (got 'glued').", "invalid_input"),
        (
            "faces_a and faces_b are both on Plate-1: a contact set joins two "
            "components, so put each group on a different one.",
            "invalid_input",
        ),
        (
            "A frequency study takes bonded contact sets only: SOLIDWORKS solves "
            "free as bonded there.",
            "invalid_input",
        ),
        ("shank_diameter_mm must be a positive number (got 0).", "invalid_input"),
        (
            "preload_n (a zero preload stops the solve in a SOLIDWORKS dialog; 1 N "
            "is negligible) must be a positive number (got 0).",
            "invalid_input",
        ),
        (
            "head_diameter_mm (8) must be larger than shank_diameter_mm (10).",
            "invalid_input",
        ),
        ("head_edge must be {'component': ...} (got [0, 0, 0]).", "invalid_input"),
        (
            "head_edge and nut_edge are both on A-1: a bolt joins two components, "
            "so put the head on one and the nut on the other.",
            "invalid_input",
        ),
        (
            "The study has no contact set between B-1 and A-1: SOLIDWORKS stops "
            "the solve of a bolt without one.",
            "invalid_input",
        ),
        ("SOLIDWORKS refused the pin: FaceNotCylindrical (6).", "invalid_input"),
        (
            "Edge {...}: [0, 0, 0] mm is on a face of A-1 but on none of its "
            "edges; give a point on the rim of the hole.",
            "invalid_input",
        ),
        (
            "Edge {...}: the edge of A-1 there is linear, not a hole's circular rim.",
            "invalid_input",
        ),
        (
            "SOLIDWORKS did not apply the bolt material 'Nope'; give a material.",
            "invalid_input",
        ),
        (
            "material must be a library material name, e.g. 'Alloy Steel'.",
            "invalid_input",
        ),
        (
            "adaptive applies to static studies only; a buckling study takes adaptive 'none'.",
            "invalid_input",
        ),
        (
            "study_type must be one of static, frequency, buckling (got 'x').",
            "invalid_input",
        ),
        ("The study has no bodies to treat as beams.", "invalid_input"),
        (
            "Face [1.0, 2.0, 3.0] is on 'pipe(1)[1]', which the study treats as a beam: support a frame through a solid body its beams touch, and load beams through add_load's beams.",
            "invalid_input",
        ),
        (
            "Study 'Frame' has no beams; call set_study_beams first, or give faces of a solid body.",
            "invalid_input",
        ),
        (
            "Body 'Boss-Extrude1' is not a beam in study 'Frame'; call set_study_beams to make it one, or load its faces.",
            "invalid_input",
        ),
        (
            "per_length applies to a force along beams (N/m); give beams, or leave per_length off for a force on faces.",
            "invalid_input",
        ),
        (
            "add_load needs faces (face_ids or mm points) or beams (beam names or mm points on them).",
            "invalid_input",
        ),
        ("Give faces or beams, not both.", "invalid_input"),
        (
            "A load on beams must be a force (load_type 'force'), not a pressure.",
            "invalid_input",
        ),
        (
            "A force on beams acts along a reference plane's normal; give direction as a plane name (e.g. 'Top Plane').",
            "invalid_input",
        ),
        (
            "beams must be 'all' or a list of body names and [x, y, z] mm points.",
            "invalid_input",
        ),
        (
            "acceleration_m_s2 must be a positive number (got 0); use reverse to flip the direction.",
            "invalid_input",
        ),
        (
            "acceleration_m_s2 must be a positive number (got -1); use reverse to flip the direction.",
            "invalid_input",
        ),
        (
            "direction must be a reference plane's name (e.g. 'Top Plane'); gravity acts along its normal.",
            "invalid_input",
        ),
        ("Circuit breaker is half_open for add_line", "circuit_open"),
        (
            f"COM error in x: ({DISP_E_MEMBERNOTFOUND}, 'Member not found.', None, None)",
            "com_member_not_found",
        ),
        ("Error in get_model_info: Member not found", "com_member_not_found"),
        (
            "SolidWorks built no feature from sketch 'Sketch2' (tried: the "
            "requested direction; direction flipped)",
            "feature_not_built",
        ),
        (
            f"COM error in x: ({DISP_E_TYPEMISMATCH}, 'Type mismatch.', None, None)",
            "com_type_mismatch",
        ),
        ("No active sketch", "no_active_sketch"),
        ("No active sketch to exit", "no_active_sketch"),
        ("No active model", "no_active_document"),
        ("No active document", "no_active_document"),
        ("Feature not found: Boss-Extrude9", "not_found"),
        ("Model file not found: C:/x.sldprt", "not_found"),
        ("Configuration 'X' does not exist", "not_found"),
        (
            "The selected face has no circular edges (face centre [30, 10, 20] mm).",
            "not_found",
        ),
        ("The selected face has no edges", "not_found"),
        ("No face found at point [1000, 1000, 1000] mm.", "not_found"),
        ("The active part has no solid body faces.", "not_found"),
        ("No view named 'Side'. Views: Front, Top", "not_found"),
        ("No sketch named 'Profile' in the part. Sketches: Sketch1", "not_found"),
        (
            "Error in import_dxf: x The call waited for a person to answer a "
            "SolidWorks dialog ('Import' (buttons: OK, Cancel): ...).",
            "dialog_waited",
        ),
        ("No drawing views found to dimension (pictorial ...)", "not_found"),
        (
            "This operation requires a drawing document (active document type is 1).",
            "wrong_document_type",
        ),
        ("select_face_edges requires an active part document", "wrong_document_type"),
        ("save_body_as_part requires an active part document", "wrong_document_type"),
        (
            "get_material needs an active part document (active document is drawing).",
            "wrong_document_type",
        ),
        (
            "list_model_dimensions needs an active part or assembly document",
            "wrong_document_type",
        ),
        ("No dimensions found on feature 'Fillet9'", "not_found"),
        ("No entity found for 'Edge<9>'; check the name", "not_found"),
        ("No .sldmat libraries found in: C:/x", "not_found"),
        ("The active part has no sheet-metal body", "not_found"),
        (
            "Error in get_mass_properties: The part has no solid body to weigh: "
            "its feature tree is rolled back or a feature failed",
            "no_solid_body",
        ),
        (
            "Error in create_base_flange: 'Gauge 99' is not in the gauge table; "
            "it lists Gauge 10, Gauge 12",
            "invalid_input",
        ),
        (
            "Gauge 14 has no 3 mm bend radius; the table lists 2, 4 mm",
            "invalid_input",
        ),
        (
            "SOLIDWORKS read no gauges from 'C:/x.xlsx'; give a sheet metal "
            "gauge table (.xlsx) that exists on this machine",
            "invalid_input",
        ),
        (
            "SOLIDWORKS Simulation is not available: the add-in could not be "
            "loaded from C:/SW/Simulation/cosworks.dll.",
            "simulation_unavailable",
        ),
        (
            "SOLIDWORKS Simulation is not available: the solve was refused: "
            "AuthorizationFailed (22).",
            "simulation_unavailable",
        ),
    ],
)
def test_known_messages_are_categorised(
    classifier: ErrorClassifier, message: str, expected: str
) -> None:
    result = classifier.classify(message)

    assert result.error_type == expected
    assert result.hint


def test_hresult_from_exception_wins_over_unrelated_text(
    classifier: ErrorClassifier,
) -> None:
    exc = _ComError(RPC_S_SERVER_UNAVAILABLE, "text", None, None)

    result = classifier.classify("something odd", exc)

    assert result.error_type == "solidworks_unavailable"


def test_unrecognised_adapter_error_falls_back_to_operation_failed(
    classifier: ErrorClassifier,
) -> None:
    result = classifier.classify("Failed to create extrusion")

    assert result.error_type == OPERATION_FAILED
    assert "retry" in result.hint


def test_unrecognised_exception_uses_the_internal_fallback(
    classifier: ErrorClassifier,
) -> None:
    result = classifier.classify(
        "division by zero", ZeroDivisionError(), fallback=INTERNAL
    )

    assert result.error_type == INTERNAL
    assert "bug" in result.hint


def test_member_not_found_hint_names_unflagged_method_before_gen_py(
    classifier: ErrorClassifier,
) -> None:
    result = classifier.classify("Error in get_model_info: Member not found")

    # The common cause (an unflagged method) comes first; the stale gen_py
    # cache is only the fallback after a SolidWorks upgrade (#155).
    assert result.error_type == "com_member_not_found"
    assert result.hint.index("flagged") < result.hint.index("gen_py")
    assert "upgrade" in result.hint


def test_first_matching_rule_wins() -> None:
    rules = (
        ErrorRule("first", "h1", patterns=(r"boom",)),
        ErrorRule("second", "h2", patterns=(r"boom",)),
    )

    assert ErrorClassifier(rules).classify("boom").error_type == "first"


@pytest.mark.parametrize(
    ("message", "exc", "expected"),
    [
        ("COM error in a: (-2147352573, 'x', None, None)", None, DISP_E_MEMBERNOTFOUND),
        ("no code here", None, None),
        ("ignored", _ComError(-5, "x"), -5),
        (
            "COM error in a: (-2147352571, 'x')",
            _ComError("not-an-int"),
            DISP_E_TYPEMISMATCH,
        ),
    ],
)
def test_extract_hresult(
    message: str, exc: BaseException | None, expected: int | None
) -> None:
    assert extract_hresult(message, exc) == expected


def test_wrong_thread_is_its_own_category() -> None:
    from solidworks_mcp.tools.error_classifier import ErrorClassifier

    found = ErrorClassifier().classify(
        "get_model_info was called from thread 'w', but SolidWorks COM objects "
        "belong to the thread that called connect()."
    )

    assert found.error_type == "com_wrong_thread"
    assert "restart the MCP server" in found.hint


def test_no_solid_body_hint_names_the_rollback_and_rebuild() -> None:
    """A part with no body is mostly a rolled-back tree: say how to undo it."""
    found = ErrorClassifier().classify(
        "The part has no solid body to weigh: its feature tree is rolled back "
        "or a feature failed"
    )

    assert found.error_type == "no_solid_body"
    assert 'EditRollback(1, "")' in found.hint
    assert "rebuild_model" in found.hint


@pytest.mark.parametrize(
    "why",
    [
        "an equation may drive it; see list_equations",
        'equation 0 drives it: "D1@S" = "W" / 2; change that with edit_equation',
    ],
)
def test_a_dimension_that_reads_back_differently_points_to_the_equations(
    classifier: ErrorClassifier, why: str
) -> None:
    found = classifier.classify(f"D1@S was set to 25 mm but reads back 10.0 mm ({why})")

    assert found.error_type == OPERATION_FAILED
    assert "list_equations" in found.hint


def test_a_busy_session_says_to_wait(classifier: ErrorClassifier) -> None:
    found = classifier.classify(
        "Failed to add hole: Error in add_hole: SolidWorks session busy: another "
        "client is using SolidWorks (process 10) and was not done within 30 s. Wait "
        "until it has finished, then repeat the call. Nothing was done."
    )
    assert found.error_type == "session_busy"
    assert "do not restart SolidWorks" in found.hint


def test_a_document_conflict_points_to_activate_document(
    classifier: ErrorClassifier,
) -> None:
    """It mentions "no active document" too, which is another category."""
    found = classifier.classify(
        "Failed to save file: Error in save_file: Document conflict: this session "
        'works on "C:\\a.SLDPRT", but SolidWorks has no active document.'
    )
    assert found.error_type == "document_conflict"
    assert "activate_document" in found.hint


@pytest.mark.parametrize(
    ("message", "expected"),
    [
        (
            "Failed to save as: C:\\p\\b.sldprt is open in SolidWorks and whether it "
            "has unsaved changes could not be read.",
            "save_failed",
        ),
        (
            "Failed to close: C:\\p\\b.sldprt is still open after CloseDoc.",
            "document_still_open",
        ),
        (
            "Failed to close: C:\\p\\b.sldprt could not be confirmed as closed.",
            "document_still_open",
        ),
        (
            "Restart refused: SolidWorks counts 3 open document(s) but lists 2, so "
            "unsaved work could be missed.",
            "unsaved_documents",
        ),
    ],
)
def test_refusals_that_protect_open_work(
    classifier: ErrorClassifier, message: str, expected: str
) -> None:
    assert classifier.classify(message).error_type == expected


@pytest.mark.parametrize("what", ["Study 'S'", "Flow project 'Pipe'"])
def test_results_of_an_older_geometry(classifier: ErrorClassifier, what: str) -> None:
    found = classifier.classify(
        f"Failed to read the study results: {what} results are out of date: the "
        "model's geometry is not the one they were solved for, so they were not "
        "returned. Call run_study, then read them again."
    )
    assert found.error_type == "results_outdated"
    assert "run_study" in found.hint and "run_flow_project" in found.hint


@pytest.mark.parametrize(
    "message",
    [
        "SOLIDWORKS gave no valid interference count (None), so whether anything "
        "overlaps is unknown.",
        "SOLIDWORKS did not take the interference option IgnoreHiddenBodies = False "
        "(it reads None), so nothing was checked.",
        "SOLIDWORKS did not give the assembly's components, so how many there are "
        "is unknown.",
    ],
)
def test_an_answer_that_was_not_measured(
    classifier: ErrorClassifier, message: str
) -> None:
    assert classifier.classify(message).error_type == "not_measured"


@pytest.mark.parametrize(
    "message",
    [
        "The 3MF file has the unit 'furlong'; known: millimeter.",
        "A 3MF triangle uses the same vertex twice.",
        "3MF object '1' refers to itself.",
        "'a.3mf' holds 2 models and does not say which 3MF model is the one to build.",
        "STL export failed for C:\\out\\a.stl: SolidWorks wrote a - P-1.STL instead of "
        "one file with a mesh in it (SaveAs3 returned 0).",
        "STL preference restore failed: ('Toggle', 72): busy",
    ],
)
def test_an_export_that_is_not_usable(
    classifier: ErrorClassifier, message: str
) -> None:
    assert classifier.classify(message).error_type == OPERATION_FAILED
