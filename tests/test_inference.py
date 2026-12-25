import json
from unittest.mock import Mock

import pytest

from artificial_life.inference import cli_command, complete, profile, runtime_scene


def test_cli_web_is_opt_in_and_credentials_not_in_argv(tmp_path):
    cfg = dict(model="example", reasoning_effort="medium")
    for search in (False, True):
        cmd = cli_command("codex", cfg, tmp_path, tmp_path/"schema", tmp_path/"out", scene=runtime_scene("reply", web_search=search))
        assert "--ignore-user-config" in cmd and "read-only" in cmd
        assert 'web_search="{}"'.format("live" if search else "disabled") in cmd
        assert cmd[cmd.index("--cd")+1] == str(tmp_path.resolve())
        assert "shell_tool" in cmd and "plugins" in cmd


@pytest.mark.parametrize("backend", ["openai", "deepseek", "gemini", "compatible"])
def test_provider_json_and_separate_key(monkeypatch, backend):
    cfg = profile(dict(provider_c=backend, api_model_c="test-model", web_search="on"), "C", {})
    assert "web_search" not in cfg
    prefix = "COMPANION_C" if backend == "compatible" else backend.upper()
    monkeypatch.setenv(prefix+"_API_KEY", "fixture-only")
    monkeypatch.setenv(prefix+"_BASE_URL", "https://example.invalid/v1")
    opener = Mock()
    monkeypatch.setattr("artificial_life.inference.build_opener", lambda *_: opener)
    from io import BytesIO
    opener.open.return_value = BytesIO(json.dumps({"choices":[{"message":{"content":'{"reply":"done"}'}}],
                                                  "usage":{"prompt_tokens":42}}).encode())
    result, usage = complete(cfg,"hello",{"type":"object","required":["reply"]})
    req = opener.open.call_args.args[0]
    assert req.full_url.endswith("/chat/completions")
    assert req.headers["Authorization"] == "Bearer fixture-only"
    assert b"fixture-only" not in req.data and "fixture-only" not in json.dumps(cfg)
    assert result["reply"]=="done" and usage["input_tokens"]==42


def test_plaintext_remote_credential_rejected(monkeypatch):
    monkeypatch.setenv("COMPANION_A_BASE_URL","http://example.invalid")
    with pytest.raises(ValueError, match="HTTPS"):
        complete(dict(provider="compatible",connection="COMPANION_A"),"hello",{})

@pytest.mark.parametrize("model", ["gpt-5.6-luna", "gpt-6.3-astra"])
def test_scene_controls_tools_independently_of_model(tmp_path, monkeypatch, model):
    monkeypatch.setenv("CODEX_HOME", str(tmp_path))
    cache = tmp_path / "models_cache.json"
    original = json.dumps({"models": [{"slug": model, "tool_mode": "code_mode_only"}]})
    cache.write_text(original)
    config = dict(model=model, reasoning_effort="medium", web_search=True)
    for kind, dispatch, expected in [
        ("reply", False, "chat_web"), ("reply", True, "dispatch"),
        ("memory", False, "memory"), ("compact", False, "memory"),
        ("route", False, "decision"), ("plan", False, "decision"),
    ]:
        scene = runtime_scene(kind, web_search=True, dispatch=dispatch)
        assert scene == expected
        cmd = cli_command("codex", config, tmp_path, tmp_path/"schema", tmp_path/"out", scene=scene)
        assert cmd[cmd.index("--model")+1] == model
        assert ('web_search="live"' in cmd) == (expected == "chat_web")
        assert json.loads((tmp_path/"catalog.json").read_text())["models"][0]["tool_mode"] == "direct"
        assert cache.read_text() == original
    scene = runtime_scene("work", web_search=True)
    assert scene == "execution"
    with pytest.raises(ValueError):
        cli_command("codex", config, tmp_path, tmp_path/"schema", tmp_path/"out", scene=scene)
