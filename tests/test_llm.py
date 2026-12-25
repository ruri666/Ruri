from __future__ import annotations

import json

import pytest

from artificial_life.llm import DEFAULT_DEEPSEEK_MODEL, DeepSeekProvider, MockLLMProvider, OllamaProvider, default_provider


class _Response:
    def __init__(self, payload: dict) -> None:
        self.payload = json.dumps(payload).encode("utf-8")

    def __enter__(self) -> "_Response":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def read(self) -> bytes:
        return self.payload


class _StreamResponse:
    def __init__(self, lines: list[str]) -> None:
        self.lines = [(line + "\n").encode("utf-8") for line in lines]

    def __enter__(self) -> "_StreamResponse":
        return self

    def __exit__(self, *args: object) -> None:
        return None

    def __iter__(self):
        return iter(self.lines)


def test_deepseek_generate_uses_chat_completion_request(monkeypatch):
    captured: dict[str, object] = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return _Response({"choices": [{"message": {"content": "你好，作家。"}}]})

    monkeypatch.setattr("artificial_life.llm.urlopen", fake_urlopen)
    provider = DeepSeekProvider("test-secret", model="deepseek-v4-flash", timeout=12)

    result = provider.generate("你好", purpose="dialogue_response", context={"state": "free"})

    request = captured["request"]
    payload = json.loads(request.data.decode("utf-8"))
    assert result.text == "你好，作家。"
    assert result.provider == "deepseek"
    assert request.full_url == "https://api.deepseek.com/chat/completions"
    assert request.get_header("Authorization") == "Bearer test-secret"
    assert payload["model"] == "deepseek-v4-flash"
    assert payload["messages"][-1] == {"role": "user", "content": "你好"}
    assert payload["stream"] is False


def test_truncated_completion_is_rejected_even_if_text_is_valid_json(monkeypatch):
    monkeypatch.setattr("artificial_life.llm.urlopen", lambda *args, **kwargs:
        _Response({"choices": [{"message": {"content": '{}'}, "finish_reason": "length"}]}))
    with pytest.raises(RuntimeError, match="truncated"):
        DeepSeekProvider("fixture-secret").generate("test")


def test_api_transport_can_bypass_ephemeral_harness_proxy(monkeypatch):
    from artificial_life.llm import chat_completion
    captured = []
    class Direct:
        def open(self, request, timeout):
            captured.append(request.full_url)
            return _Response({"choices": [{"message": {"content": "direct"}}]})
    monkeypatch.setattr("artificial_life.llm.build_opener", lambda handler: Direct())
    monkeypatch.setattr("artificial_life.llm.urlopen", lambda *a, **k: pytest.fail("must not inherit proxy"))
    assert chat_completion(base_url="https://example.com/v1", api_key="fixture-secret", timeout=2,
                           payload={}, use_env_proxy=False) == "direct"
    assert captured == ["https://example.com/v1/chat/completions"]


def test_deepseek_is_selected_when_a_key_is_configured(monkeypatch):
    monkeypatch.setenv("DEEPSEEK_API_KEY", "test-secret")
    monkeypatch.delenv("AGENT_LLM_PROVIDER", raising=False)
    assert isinstance(default_provider(), DeepSeekProvider)

    monkeypatch.delenv("DEEPSEEK_API_KEY", raising=False)
    assert isinstance(default_provider(), MockLLMProvider)


def test_deepseek_generate_stream_parses_sse(monkeypatch):
    def fake_urlopen(request, timeout):
        return _StreamResponse(
            [
                'data: {"choices":[{"delta":{"content":"你好"}}]}',
                'data: {"choices":[{"delta":{"content":"，作家"}}]}',
                "data: [DONE]",
            ]
        )

    monkeypatch.setattr("artificial_life.llm.urlopen", fake_urlopen)
    provider = DeepSeekProvider("test-secret")
    assert "".join(provider.generate_stream("你好")) == "你好，作家"


def test_deepseek_planning_and_summary_share_the_pinned_model(monkeypatch):
    captured: list[dict[str, object]] = []

    def fake_urlopen(request, timeout):
        payload = json.loads(request.data.decode("utf-8"))
        captured.append(payload)
        content = '{"action":"reserved_free"}' if payload["messages"][0]["content"].startswith("你是持续生活规划器") else "已记录当天事实。"
        return _Response({"choices": [{"message": {"content": content}}]})

    monkeypatch.setattr("artificial_life.llm.urlopen", fake_urlopen)
    provider = DeepSeekProvider("test-secret", model="some-other-model")

    proposal = provider.plan({"mode": "reserved_free"}, [{"activity_id": "a", "status": "planned"}])
    summary = provider.summarize("用户完成了场景。", purpose="activity_summary", source_refs=[{"record_id": "ar_1"}])

    assert proposal.structured["action"] == "reserved_free"
    assert summary.text == "已记录当天事实。"
    assert [payload["model"] for payload in captured] == [DEFAULT_DEEPSEEK_MODEL, DEFAULT_DEEPSEEK_MODEL]


def test_ollama_generate_uses_local_chat_api(monkeypatch):
    captured: dict[str, object] = {}

    def fake_urlopen(request, timeout):
        captured["request"] = request
        captured["timeout"] = timeout
        return _Response({"message": {"content": "本地模型回复"}})

    monkeypatch.setattr("artificial_life.llm.urlopen", fake_urlopen)
    provider = OllamaProvider(model="qwen2.5:7b", base_url="http://127.0.0.1:11434", timeout=9)
    result = provider.generate("你好", purpose="dialogue_response", context={"mode": "reserved_free"})

    request = captured["request"]
    payload = json.loads(request.data.decode("utf-8"))
    assert result.text == "本地模型回复"
    assert result.provider == "ollama"
    assert request.full_url == "http://127.0.0.1:11434/api/chat"
    assert payload["model"] == "qwen2.5:7b"
    assert payload["messages"][-1] == {"role": "user", "content": "你好"}
    assert payload["stream"] is False


def test_ollama_is_selected_explicitly(monkeypatch):
    monkeypatch.setenv("AGENT_LLM_PROVIDER", "ollama")
    monkeypatch.setenv("OLLAMA_MODEL", "local-model")
    assert isinstance(default_provider(), OllamaProvider)
