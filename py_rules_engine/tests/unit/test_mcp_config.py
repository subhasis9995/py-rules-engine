import pytest
from pydantic import ValidationError

from rules_engine_mcp.config import (
    NLQSettings,
    MCPSettings,
    get_nlq_settings,
    get_mcp_settings,
)

def test_nlq_settings_defaults():
    settings = NLQSettings(llm_api_key="default_test_key")
    assert settings.llm_backend == "gemini"
    assert settings.llm_model == "gemini-2.0-flash"
    assert settings.max_retries == 3
    assert settings.default_format == "json"

def test_nlq_settings_validation():
    # Invalid backend
    with pytest.raises(ValidationError):
        NLQSettings(llm_backend="invalid", llm_api_key="test_key")
    
    # Invalid format
    with pytest.raises(ValidationError):
        NLQSettings(default_format="xml", llm_api_key="test_key")

def test_mcp_settings_defaults():
    settings = MCPSettings()
    assert settings.transport == "stdio"
    assert settings.server_name == "PyRulesEngine"

def test_mcp_settings_validation():
    with pytest.raises(ValidationError):
        MCPSettings(transport="invalid")

def test_get_nlq_settings_singleton(monkeypatch):
    monkeypatch.setenv("RULES_ENGINE__NLQ__LLM_API_KEY", "test_singleton_key")
    s1 = get_nlq_settings()
    s2 = get_nlq_settings()
    assert s1 is s2

def test_get_mcp_settings_singleton():
    s1 = get_mcp_settings()
    s2 = get_mcp_settings()
    assert s1 is s2
