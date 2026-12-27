"""Tests for src/solidworks_mcp/agents/smoke_test.py CLI — targeting 100% coverage."""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest
from typer.testing import CliRunner

import solidworks_mcp.agents.smoke_test as smoke_test
from solidworks_mcp.agents.schemas import RecoverableFailure

SchemaChoice = smoke_test.SchemaChoice
_ensure_provider_credentials = smoke_test._ensure_provider_credentials
_resolve_model = smoke_test._resolve_model
app = smoke_test.app

runner = CliRunner()


def _strip_ansi(text: str) -> str:
    """Remove ANSI escape codes from text (so assertions are CI-safe)."""
    return re.sub(r"\x1b\[[0-9;]*m", "", text)


# ---------------------------------------------------------------------------
# _resolve_model
# ---------------------------------------------------------------------------


class TestResolveModel:
    """Test resolve model."""

    def test_anthropic_prefix(self):
        """Test anthropic prefix."""

        model = _resolve_model(
            anthropic=True,
            claude_model="claude-sonnet-4-6",
            model=None,
        )
        assert model == "anthropic:claude-sonnet-4-6"

    def test_anthropic_custom_model(self):
        """Test anthropic custom model."""

        model = _resolve_model(
            anthropic=True,
            claude_model="claude-opus-4-6",
            model=None,
        )
        assert model == "anthropic:claude-opus-4-6"

    def test_explicit_model_string(self):
        """Test explicit model string."""

        model = _resolve_model(
            anthropic=False,
            claude_model="claude-sonnet-4-6",
            model="openai:gpt-4.1",
        )
        assert model == "openai:gpt-4.1"

    def test_raises_when_no_provider(self):
        """Test raises when no provider."""

        import typer

        with pytest.raises(typer.BadParameter):
            _resolve_model(
                anthropic=False,
                claude_model="claude-sonnet-4-6",
                model=None,
            )


# ---------------------------------------------------------------------------
# _ensure_provider_credentials
# ---------------------------------------------------------------------------


class TestEnsureProviderCredentials:
    """Test ensure provider credentials."""

    def test_anthropic_missing_key_raises(self, monkeypatch):
        """Test anthropic missing key raises."""

        monkeypatch.delenv("ANTHROPIC_API_KEY", raising=False)
        import typer

        with pytest.raises(typer.BadParameter, match="ANTHROPIC_API_KEY"):
            _ensure_provider_credentials("anthropic:claude-sonnet-4-6")

    def test_anthropic_with_key_set_passes(self, monkeypatch):
        """Test anthropic with key set passes."""

        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")
        _ensure_provider_credentials("anthropic:claude-sonnet-4-6")  # should not raise

    def test_openai_missing_key_raises(self, monkeypatch):
        """Test openai missing key raises."""

        monkeypatch.delenv("OPENAI_API_KEY", raising=False)
        import typer

        with pytest.raises(typer.BadParameter, match="OPENAI_API_KEY"):
            _ensure_provider_credentials("openai:gpt-4.1")

    def test_openai_with_key_set_passes(self, monkeypatch):
        """Test openai with key set passes."""

        monkeypatch.setenv("OPENAI_API_KEY", "sk-openai-test")
        _ensure_provider_credentials("openai:gpt-4.1")  # should not raise

    def test_unknown_provider_passes_silently(self):
        """Unrecognized model prefixes don't raise — not our responsibility."""
        _ensure_provider_credentials("someother:model")


# ---------------------------------------------------------------------------
# SchemaChoice enum
# ---------------------------------------------------------------------------


class TestSchemaChoice:
    """Test schema choice."""

    def test_manufacturability_value(self):
        """Test manufacturability value."""

        assert SchemaChoice.manufacturability == "manufacturability"

    def test_docs_value(self):
        """Test docs value."""

        assert SchemaChoice.docs == "docs"

    def test_is_str(self):
        """Test is str."""

        assert isinstance(SchemaChoice.manufacturability, str)


# ---------------------------------------------------------------------------
# CLI integration via typer.testing.CliRunner
# ---------------------------------------------------------------------------


class TestCLIApp:
    """Test cliapp."""

    def _make_agent_dir(self, tmp_path: Path) -> Path:
        """Test make agent dir."""

        agents_dir = tmp_path / ".github" / "agents"
        agents_dir.mkdir(parents=True)
        agent_file = agents_dir / "test-agent.agent.md"
        agent_file.write_text(
            "---\nname: Test\n---\nYou are a test agent.\n", encoding="utf-8"
        )
        return tmp_path

    def test_help_output(self):
        """Test help output."""

        result = runner.invoke(app, ["--help"])
        assert result.exit_code == 0
        assert "agent-file" in _strip_ansi(result.output)

    def test_missing_required_args(self):
        """Test missing required args."""

        result = runner.invoke(app, [])
        # No args → shows help (no_args_is_help=True); exit code is 0 or 2 depending on Typer version
        assert result.exit_code in (0, 2)

    def test_run_manufacturability_success(self, tmp_path: Path, monkeypatch):
        """Test run manufacturability success."""

        cwd = self._make_agent_dir(tmp_path)
        monkeypatch.chdir(cwd)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

        from solidworks_mcp.agents.schemas import ManufacturabilityReview

        review = ManufacturabilityReview(
            summary="CLI test summary here.",
            orientation_guidance="Flat on bed.",
            build_volume_check="Fits envelope.",
        )

        with patch.object(
            smoke_test,
            "run_validated_prompt",
            new=AsyncMock(return_value=review),
        ):
            result = runner.invoke(
                app,
                [
                    "--agent-file",
                    "test-agent.agent.md",
                    "--anthropic",
                    "--schema",
                    "manufacturability",
                    "--prompt",
                    "Design a snap-fit cover.",
                ],
            )

        assert result.exit_code == 0
        assert "summary" in result.output

    def test_run_docs_schema(self, tmp_path: Path, monkeypatch):
        """Test run docs schema."""

        cwd = self._make_agent_dir(tmp_path)
        monkeypatch.chdir(cwd)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

        from solidworks_mcp.agents.schemas import DocsPlan

        plan = DocsPlan(
            audience="CAD engineers",
            objective="Document bracket workflow.",
        )

        with patch.object(
            smoke_test,
            "run_validated_prompt",
            new=AsyncMock(return_value=plan),
        ):
            result = runner.invoke(
                app,
                [
                    "--agent-file",
                    "test-agent.agent.md",
                    "--anthropic",
                    "--schema",
                    "docs",
                    "--prompt",
                    "Plan a tutorial.",
                ],
            )

        assert result.exit_code == 0
        assert "audience" in result.output

    def test_run_prints_recoverable_failure_label(self, tmp_path: Path, monkeypatch):
        """Test run prints recoverable failure label."""

        cwd = self._make_agent_dir(tmp_path)
        monkeypatch.chdir(cwd)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

        failure = RecoverableFailure(
            explanation="Could not produce schema output.",
            should_retry=False,
        )

        with patch.object(
            smoke_test,
            "run_validated_prompt",
            new=AsyncMock(return_value=failure),
        ):
            result = runner.invoke(
                app,
                [
                    "--agent-file",
                    "test-agent.agent.md",
                    "--anthropic",
                    "--schema",
                    "manufacturability",
                    "--prompt",
                    "Prompt that fails.",
                ],
            )

        assert "RecoverableFailure" in result.output

    def test_anthropic_flag_routes_correctly(self, tmp_path: Path, monkeypatch):
        """Test anthropic flag routes correctly."""

        cwd = self._make_agent_dir(tmp_path)
        monkeypatch.chdir(cwd)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

        from solidworks_mcp.agents.schemas import ManufacturabilityReview

        review = ManufacturabilityReview(
            summary="Anthropic CLI test summary.",
            orientation_guidance="Flat on bed.",
            build_volume_check="Fits envelope.",
        )

        captured_model = []

        async def _mock_run(**kwargs):
            """Test mock run."""

            captured_model.append(kwargs.get("model_name"))
            return review

        with patch.object(smoke_test, "run_validated_prompt", new=_mock_run):
            result = runner.invoke(
                app,
                [
                    "--agent-file",
                    "test-agent.agent.md",
                    "--anthropic",
                    "--claude-model",
                    "claude-sonnet-4-6",
                    "--schema",
                    "manufacturability",
                    "--prompt",
                    "Test.",
                ],
            )

        assert result.exit_code == 0
        assert captured_model[0] == "anthropic:claude-sonnet-4-6"

    def test_max_retries_passed_through(self, tmp_path: Path, monkeypatch):
        """Test max retries passed through."""

        cwd = self._make_agent_dir(tmp_path)
        monkeypatch.chdir(cwd)
        monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-test")

        from solidworks_mcp.agents.schemas import ManufacturabilityReview

        review = ManufacturabilityReview(
            summary="Retries test summary here.",
            orientation_guidance="Flat on bed.",
            build_volume_check="Fits envelope.",
        )

        captured_retries = []

        async def _mock_run(**kwargs):
            """Test mock run."""

            captured_retries.append(kwargs.get("max_retries_on_recoverable"))
            return review

        with patch.object(smoke_test, "run_validated_prompt", new=_mock_run):
            result = runner.invoke(
                app,
                [
                    "--agent-file",
                    "test-agent.agent.md",
                    "--anthropic",
                    "--schema",
                    "manufacturability",
                    "--max-retries-on-recoverable",
                    "3",
                    "--prompt",
                    "Test.",
                ],
            )

        assert result.exit_code == 0
        assert captured_retries[0] == 3


# ---------------------------------------------------------------------------
# main() entry point
# ---------------------------------------------------------------------------


class TestMainEntryPoint:
    """Test main entry point."""

    def test_main_is_callable(self):
        """Test main is callable."""

        from solidworks_mcp.agents.smoke_test import main

        assert callable(main)


# ---------------------------------------------------------------------------
# Import at module top avoids repetitive imports in tests
# ---------------------------------------------------------------------------
