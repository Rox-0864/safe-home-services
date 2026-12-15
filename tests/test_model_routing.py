import os

from hogar_confianza._model import _create_llm, resolve_model


def test_deepseek_routes_to_litellm_with_thinking_disabled(monkeypatch):
    monkeypatch.setenv("ADK_MODEL", "deepseek/deepseek-flash")
    monkeypatch.delenv("ADK_DEEPSEEK_THINKING", raising=False)
    llm = resolve_model()
    assert llm.model == "deepseek/deepseek-flash"
    assert llm._additional_args.get("extra_body") == {"thinking": {"type": "disabled"}}


def test_deepseek_thinking_can_be_enabled(monkeypatch):
    monkeypatch.setenv("ADK_DEEPSEEK_THINKING", "on")
    llm = _create_llm("deepseek/deepseek-v4-pro")
    assert "extra_body" not in llm._additional_args


def test_gemini_stays_native(monkeypatch):
    monkeypatch.setenv("ADK_MODEL", "gemini-3.1-flash-lite")
    llm = resolve_model()
    assert "LiteLlm" not in type(llm).__name__
