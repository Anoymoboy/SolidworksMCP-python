"""Focused coverage tests for solidworks_mcp.config."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import pytest
from pydantic import ValidationError

from solidworks_mcp import config as config_module
from solidworks_mcp.config import AdapterType, SolidWorksMCPConfig, load_config


def _clear_config_env(monkeypatch: pytest.MonkeyPatch) -> None:
    """Clear SolidWorks MCP env vars so tests remain isolated."""
    for key in list(os.environ):
        if key.startswith("SOLIDWORKS_MCP_"):
            monkeypatch.delenv(key, raising=False)


def test_from_env_parses_json_list_fields(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JSON-encoded list env values should be coerced before model validation."""
    _clear_config_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                f"SOLIDWORKS_MCP_DATA_DIR={tmp_path / 'data'}",
                'SOLIDWORKS_MCP_CORS_ORIGINS=["http://localhost:3000","https://example.com"]',
                'SOLIDWORKS_MCP_ALLOWED_HOSTS=["localhost","example.com"]',
                'SOLIDWORKS_MCP_API_KEYS=["alpha","beta"]',
            ]
        ),
        encoding="utf-8",
    )

    config = SolidWorksMCPConfig.from_env(str(env_file))

    assert config.cors_origins == ["http://localhost:3000", "https://example.com"]
    assert config.allowed_hosts == ["localhost", "example.com"]
    assert config.api_keys == ["alpha", "beta"]


def test_from_env_invalid_json_list_bubbles_to_validation(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Invalid JSON list syntax should be left untouched for Pydantic to reject."""
    _clear_config_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                f"SOLIDWORKS_MCP_DATA_DIR={tmp_path / 'data'}",
                'SOLIDWORKS_MCP_CORS_ORIGINS=["http://localhost",invalid]',
            ]
        ),
        encoding="utf-8",
    )

    with pytest.raises(ValidationError):
        SolidWorksMCPConfig.from_env(str(env_file))


def test_from_env_environment_overrides_env_file(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Process env values should override env-file values for the same field."""
    _clear_config_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                f"SOLIDWORKS_MCP_DATA_DIR={tmp_path / 'file-data'}",
                "SOLIDWORKS_MCP_HOST=10.0.0.1",
                'SOLIDWORKS_MCP_ALLOWED_HOSTS=["filehost"]',
            ]
        ),
        encoding="utf-8",
    )

    monkeypatch.setenv("SOLIDWORKS_MCP_DATA_DIR", str(tmp_path / "env-data"))
    monkeypatch.setenv("SOLIDWORKS_MCP_HOST", "127.0.0.9")
    monkeypatch.setenv("SOLIDWORKS_MCP_ALLOWED_HOSTS", '["envhost"]')

    config = SolidWorksMCPConfig.from_env(str(env_file))

    assert config.host == "127.0.0.9"
    assert config.allowed_hosts == ["envhost"]
    assert config.data_dir == tmp_path / "env-data"


def test_from_env_json_parse_failure_returns_original_value(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """JSON parse failures inside list coercion should fall back to the raw env string."""
    _clear_config_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                f"SOLIDWORKS_MCP_DATA_DIR={tmp_path / 'data'}",
                'SOLIDWORKS_MCP_ALLOWED_HOSTS=["localhost"]',
            ]
        ),
        encoding="utf-8",
    )

    original_loads = json.loads

    def boom(value: str):
        if value == '["localhost"]':
            raise ValueError("bad json")
        return original_loads(value)

    monkeypatch.setattr(json, "loads", boom)

    with pytest.raises(ValidationError):
        SolidWorksMCPConfig.from_env(str(env_file))


@pytest.mark.parametrize(
    ("field_name", "field_value"),
    [
        ("complexity_parameter_threshold", 0),
        ("complexity_score_threshold", 0.0),
        ("response_cache_ttl_seconds", 0),
        ("response_cache_max_entries", 0),
    ],
)
def test_config_numeric_lower_bounds(field_name: str, field_value: float | int) -> None:
    """Lower-bound validators should reject invalid configuration values."""
    with pytest.raises(ValidationError):
        SolidWorksMCPConfig(**{field_name: field_value})


@pytest.mark.parametrize(
    ("field_name", "field_value"),
    [
        ("complexity_parameter_threshold", 1),
        ("complexity_score_threshold", 1.0),
        ("response_cache_max_entries", 1),
    ],
)
def test_config_numeric_lower_bounds_accept_valid_values(
    field_name: str, field_value: float | int
) -> None:
    """Lower-bound validators should return valid values unchanged."""
    config = SolidWorksMCPConfig(**{field_name: field_value})
    assert getattr(config, field_name) == field_value


def test_from_env_non_string_value_passthrough(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Non-string values from dotenv parsing should bypass JSON coercion."""
    _clear_config_env(monkeypatch)
    env_file = tmp_path / ".env"
    env_file.write_text("SOLIDWORKS_MCP_HOST=ignored\n", encoding="utf-8")

    monkeypatch.setattr(
        config_module,
        "dotenv_values",
        lambda _: {
            "SOLIDWORKS_MCP_DATA_DIR": str(tmp_path / "data"),
            "SOLIDWORKS_MCP_HOST": Path(tmp_path / "host"),
        },
    )

    with pytest.raises(ValidationError):
        SolidWorksMCPConfig.from_env(str(env_file))


def test_config_log_path_passthrough(tmp_path) -> None:
    """An explicit log_file should be preserved."""
    log_file = tmp_path / "logs" / "server.log"
    config = SolidWorksMCPConfig(log_file=log_file)
    assert config.log_file == log_file


_ALIASES = [
    ("enable_circuit_breaker", "circuit_breaker_enabled", True, False),
    ("enable_connection_pooling", "connection_pooling", False, True),
    ("connection_pool_size", "max_connections", 5, 9),
    ("enable_rate_limiting", "rate_limit_enabled", True, False),
]


@pytest.mark.parametrize(("name", "alias", "default", "other"), _ALIASES)
def test_each_spelling_of_a_setting_counts(name, alias, default, other) -> None:
    """The documented name was overwritten by its alias's default."""
    config = SolidWorksMCPConfig()
    assert (getattr(config, name), getattr(config, alias)) == (default, default)
    for given in ({name: other}, {alias: other}, {name: other, alias: default}):
        config = SolidWorksMCPConfig(**given)
        assert (getattr(config, name), getattr(config, alias)) == (other, other), given


def test_the_documented_setting_names_work_from_the_environment(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv("SOLIDWORKS_MCP_ENABLE_CIRCUIT_BREAKER", "false")
    monkeypatch.setenv("SOLIDWORKS_MCP_ENABLE_RATE_LIMITING", "false")
    config = SolidWorksMCPConfig.from_env()
    assert config.enable_circuit_breaker is False
    assert config.enable_rate_limiting is False


def test_list_settings_accept_comma_separated_values(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv("SOLIDWORKS_MCP_ALLOWED_HOSTS", "cad-pc, cad-pc.lan ,")
    monkeypatch.setenv("SOLIDWORKS_MCP_CORS_ORIGINS", "https://a.example")
    config = SolidWorksMCPConfig.from_env()
    assert config.allowed_hosts == ["cad-pc", "cad-pc.lan"]
    assert config.cors_origins == ["https://a.example"]


def test_the_environment_applies_on_top_of_a_json_config(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """So a key can stay out of the file."""
    _clear_config_env(monkeypatch)
    config_file = tmp_path / "config.json"
    config_file.write_text(
        json.dumps({"port": 9000, "log_level": "WARNING"}), encoding="utf-8"
    )
    monkeypatch.setenv("SOLIDWORKS_MCP_API_KEY", "from-the-environment")
    monkeypatch.setenv("SOLIDWORKS_MCP_PORT", "9100")
    config = load_config(str(config_file))
    assert config.port == 9100
    assert config.log_level == "WARNING"
    assert config.api_key is not None
    assert config.api_key.get_secret_value() == "from-the-environment"


@pytest.mark.parametrize("value", ["true", "1", "YES"])
def test_use_mock_solidworks_selects_the_mock_adapter(
    value, tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The variable the docs name was ignored: such a run drove real SolidWorks."""
    from solidworks_mcp.adapters.factory import AdapterFactory

    _clear_config_env(monkeypatch)
    json_file = tmp_path / "config.json"
    json_file.write_text("{}", encoding="utf-8")
    monkeypatch.setenv("USE_MOCK_SOLIDWORKS", value)
    for config in (load_config(), load_config(str(json_file))):
        assert config.mock_solidworks is True
        chosen = AdapterFactory()._determine_adapter_type(config)
        assert chosen == AdapterType.MOCK


def test_use_mock_solidworks_from_a_file_and_off(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_config_env(monkeypatch)
    env_file = tmp_path / "mock.env"
    env_file.write_text("USE_MOCK_SOLIDWORKS=true\n", encoding="utf-8")
    monkeypatch.delenv("USE_MOCK_SOLIDWORKS", raising=False)
    assert load_config(str(env_file)).mock_solidworks is True
    assert load_config().mock_solidworks is False
    monkeypatch.setenv("USE_MOCK_SOLIDWORKS", "false")
    assert load_config(str(env_file)).mock_solidworks is False


def test_settings_nothing_reads_are_named(
    tmp_path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _clear_config_env(monkeypatch)
    env_file = tmp_path / "server.env"
    env_file.write_text("SOLIDWORKS_MCP_DB_LOGGING=true\n", encoding="utf-8")
    monkeypatch.setenv("SOLIDWORKS_MCP_PROT", "9000")
    monkeypatch.setenv("SOLIDWORKS_MCP_ENABLE_PDM", "true")
    monkeypatch.setenv("SOLIDWORKS_MCP_HEADLESS", "1")
    monkeypatch.setenv("SOLIDWORKS_MCP_LOG_LEVEL", "INFO")

    notes = load_config(str(env_file)).unknown_settings()

    assert len(notes) == 3
    assert notes[0] == (
        "Setting db_logging is not used from a config file. Set the environment "
        "variable SOLIDWORKS_MCP_DB_LOGGING instead."
    )
    assert notes[1].startswith("Setting enable_pdm (SOLIDWORKS_MCP_ENABLE_PDM) is not")
    assert notes[2] == (
        "Setting prot (SOLIDWORKS_MCP_PROT) is not used. Did you mean port?"
    )


def test_every_variable_the_source_reads_is_a_known_setting() -> None:
    """A new os.getenv("SOLIDWORKS_MCP_...") must not be reported as unused."""
    source = Path(config_module.__file__).parent
    read = {
        name.lower()
        for path in source.rglob("*.py")
        for name in re.findall(
            r"SOLIDWORKS_MCP_([A-Z][A-Z_]*[A-Z])", path.read_text(encoding="utf-8")
        )
    }
    known = set(SolidWorksMCPConfig.model_fields) | config_module._ENVIRONMENT_ONLY
    assert "headless" in read
    assert sorted(read - known) == []


def test_soc_and_docs_index_defaults() -> None:
    """New knobs default to safe values: SoC logging off, index auto-refresh on."""
    config = SolidWorksMCPConfig()
    assert config.soc_logging_enabled is False
    assert config.soc_session_id is None
    assert config.soc_db_path is None
    assert config.docs_index_auto_refresh is True
    assert config.docs_index_max_age_days == 21


def test_soc_logging_env_toggle_and_generated_session_id(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """SOLIDWORKS_MCP_SOC_LOGGING_ENABLED=true flips it on; an id is generated."""
    _clear_config_env(monkeypatch)
    monkeypatch.setenv("SOLIDWORKS_MCP_SOC_LOGGING_ENABLED", "true")
    config = SolidWorksMCPConfig.from_env()
    assert config.soc_logging_enabled is True
    assert config.soc_session_id and config.soc_session_id.startswith("soc-")


def test_soc_logging_env_explicit_session_id(monkeypatch: pytest.MonkeyPatch) -> None:
    _clear_config_env(monkeypatch)
    monkeypatch.setenv("SOLIDWORKS_MCP_SOC_LOGGING_ENABLED", "1")
    monkeypatch.setenv("SOLIDWORKS_MCP_SOC_SESSION_ID", "my-bracket")
    config = SolidWorksMCPConfig.from_env()
    assert config.soc_session_id == "my-bracket"


class TestConfigValidatorCoverage:
    """Test config validator coverage."""

    def test_log_file_defaults_when_none(self):
        """Lines 258-264 — log_file=None triggers set_log_file to derive path."""
        cfg = SolidWorksMCPConfig(mock_solidworks=True, log_file=None)
        assert cfg.log_file is not None
        assert cfg.log_file.name == "server.log"

    def test_validate_port_too_low_raises(self):
        """Lines 336-338 — port < 1 raises ValidationError."""
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            SolidWorksMCPConfig(mock_solidworks=True, port=0)

    def test_validate_port_too_high_raises(self):
        """Lines 336-338 — port > 65535 raises ValidationError."""
        from pydantic import ValidationError

        with pytest.raises(ValidationError):
            SolidWorksMCPConfig(mock_solidworks=True, port=70000)

    def test_validate_port_boundary_valid(self):
        """Test validate port boundary valid."""

        cfg = SolidWorksMCPConfig(mock_solidworks=True, port=1)
        assert cfg.port == 1
        cfg2 = SolidWorksMCPConfig(mock_solidworks=True, port=65535)
        assert cfg2.port == 65535

    def test_load_config_no_args_calls_from_env(self, monkeypatch):
        """Line 417 — load_config() with no path falls back to from_env()."""
        monkeypatch.delenv("SOLIDWORKS_MCP_CONFIG", raising=False)
        cfg = load_config(None)
        assert isinstance(cfg, SolidWorksMCPConfig)

    def test_load_config_json_file(self, tmp_path):
        """Line 414 — load_config from JSON file."""
        import json

        cfg_file = tmp_path / "config.json"
        cfg_file.write_text(json.dumps({"mock_solidworks": True, "port": 9000}))
        cfg = load_config(str(cfg_file))
        assert cfg.port == 9000

    def test_validate_adapter_type_passthrough(self):
        """Line 328 — validate_adapter_type just returns the value."""
        cfg = SolidWorksMCPConfig(mock_solidworks=True, adapter_type=AdapterType.MOCK)
        assert cfg.adapter_type == AdapterType.MOCK
