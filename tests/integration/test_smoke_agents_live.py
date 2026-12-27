"""Live smoke tests for agent harness — marked `smoke`, excluded from CI."""

from __future__ import annotations

import os

import pytest

from solidworks_mcp.agents.harness import run_validated_prompt
from solidworks_mcp.agents.schemas import (
    DocsPlan,
    ManufacturabilityReview,
    RecoverableFailure,
)


async def _run_or_skip(**kwargs):
    """Wrap run_validated_prompt and skip the test on auth/connection/outage errors."""
    from pydantic_ai.exceptions import (
        ModelAPIError,
        ModelHTTPError,
        UnexpectedModelBehavior,
    )

    try:
        return await run_validated_prompt(**kwargs)
    except UnexpectedModelBehavior as exc:
        # A non-JSON body (an outage page) is the provider being
        # unavailable. Anything else - e.g. output that fails validation - is a
        # real failure and still raises.
        if "expected JSON data" in str(exc):
            pytest.skip(
                "LLM provider returned a non-JSON reply (outage page) — retry later"
            )
        raise
    except ModelHTTPError as exc:
        if exc.status_code == 401:
            pytest.skip("LLM credentials rejected with 401 — check ANTHROPIC_API_KEY")
        raise
    except ModelAPIError:
        pytest.skip("LLM API connection error — check network or API availability")


# ---------------------------------------------------------------------------
# Skip guard — skip entire module if no credentials are available
# ---------------------------------------------------------------------------


_MODEL = "anthropic:claude-sonnet-4-6"

_skip_no_credentials = pytest.mark.skipif(
    not os.getenv("ANTHROPIC_API_KEY"),
    reason="No LLM credentials available (ANTHROPIC_API_KEY required)",
)


# ---------------------------------------------------------------------------
# Live tests — all marked `smoke` so CI never runs them
# ---------------------------------------------------------------------------


@pytest.mark.smoke
@_skip_no_credentials
@pytest.mark.asyncio
async def test_print_architect_manufacturability(tmp_path):
    """Solidworks-print-architect returns a valid ManufacturabilityReview."""
    db = tmp_path / "live_test.sqlite3"

    result = await _run_or_skip(
        agent_file_name="solidworks-print-architect.agent.md",
        model_name=_MODEL,
        user_prompt=(
            "Design a PLA snap-fit battery cover for a 220x220x250 bed. "
            "Give tolerance and orientation guidance."
        ),
        result_type=ManufacturabilityReview,
        max_retries_on_recoverable=1,
        db_path=db,
    )

    assert not isinstance(result, RecoverableFailure), (
        f"Agent returned RecoverableFailure: {result.explanation}"
    )
    assert isinstance(result, ManufacturabilityReview)
    assert len(result.summary) >= 10
    assert result.orientation_guidance
    assert result.build_volume_check


@pytest.mark.smoke
@_skip_no_credentials
@pytest.mark.asyncio
async def test_mcp_skill_docs_schema(tmp_path):
    """Solidworks-mcp-skill-docs returns a valid DocsPlan."""
    db = tmp_path / "live_test_docs.sqlite3"

    result = await _run_or_skip(
        agent_file_name="solidworks-mcp-skill-docs.agent.md",
        model_name=_MODEL,
        user_prompt=(
            "Plan a tutorial page showing how to create a bracket "
            "in SolidWorks using the MCP server tools."
        ),
        result_type=DocsPlan,
        max_retries_on_recoverable=1,
        db_path=db,
    )

    assert not isinstance(result, RecoverableFailure), (
        f"Agent returned RecoverableFailure: {result.explanation}"
    )
    assert isinstance(result, DocsPlan)
    assert result.audience
    assert result.objective


@pytest.mark.smoke
@_skip_no_credentials
@pytest.mark.asyncio
async def test_research_validator_manufacturability(tmp_path):
    """Solidworks-research-validator returns a valid ManufacturabilityReview."""
    db = tmp_path / "live_test_validator.sqlite3"

    result = await _run_or_skip(
        agent_file_name="solidworks-research-validator.agent.md",
        model_name=_MODEL,
        user_prompt=(
            "Verify UV-stabilized PETG guidance for an outdoor FDM/FFF enclosure "
            "that sees up to 55 C service temperature and about 8 hours of direct "
            "sun per day. Provide heat resistance, UV stability, and recommended "
            "wall thickness guidance."
        ),
        result_type=ManufacturabilityReview,
        max_retries_on_recoverable=1,
        db_path=db,
    )

    assert not isinstance(result, RecoverableFailure), (
        f"Agent returned RecoverableFailure: {result.explanation}"
    )
    assert isinstance(result, ManufacturabilityReview)


@pytest.mark.smoke
@_skip_no_credentials
@pytest.mark.asyncio
async def test_print_architect_docs_schema(tmp_path):
    """Solidworks-print-architect can also produce a valid DocsPlan."""
    db = tmp_path / "live_test_docs2.sqlite3"

    result = await _run_or_skip(
        agent_file_name="solidworks-print-architect.agent.md",
        model_name=_MODEL,
        user_prompt=(
            "Plan a tutorial page for designing a 3D printed hinge "
            "in SolidWorks with correct tolerances."
        ),
        result_type=DocsPlan,
        max_retries_on_recoverable=1,
        db_path=db,
    )

    assert not isinstance(result, RecoverableFailure), (
        f"Agent returned RecoverableFailure: {result.explanation}"
    )
    assert isinstance(result, DocsPlan)


@pytest.mark.smoke
@_skip_no_credentials
@pytest.mark.asyncio
async def test_results_persisted_to_sqlite(tmp_path):
    """Successful live run writes an agent_run record to SQLite."""
    db = tmp_path / "persist_test.sqlite3"

    await _run_or_skip(
        agent_file_name="solidworks-print-architect.agent.md",
        model_name=_MODEL,
        user_prompt="Design a simple ABS bracket for a 250x210 bed.",
        result_type=ManufacturabilityReview,
        max_retries_on_recoverable=1,
        db_path=db,
    )

    from sqlmodel import Session, create_engine, select

    from solidworks_mcp.agents.history_db import AgentRun, init_db

    init_db(db)
    engine = create_engine(f"sqlite:///{db}")
    with Session(engine) as session:
        runs = session.exec(select(AgentRun)).all()
    engine.dispose()

    assert len(runs) >= 1
    assert any(r.status == "success" for r in runs)
