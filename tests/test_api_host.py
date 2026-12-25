"""Real local HTTP protocol tests; no paid API or existing agent required."""
import json
import subprocess
import threading
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from artificial_life import PersistentLifeAgent, TestClock
from artificial_life.api_host import APIConfig, APIHost
from artificial_life.host import Interrupted
from artificial_life.lifecycle import Lifecycle
from artificial_life.plugin import HarnessProvider, PluginService


def result(**values):
    return dict(name="", goal="", body="", reply="", steps=[]) | values


@pytest.fixture
def api(monkeypatch):
    class FixtureAPI:
        calls = []
        def respond(self, request):
            kind = request["kind"]
            if kind == "plan":
                return 200, result(name="写作", goal="完成真实文档", steps=["写片段", "检查片段"])
            if kind == "reply":
                return 200, result(reply="这是显式 HTTP 测试夹具的回复。")
            return 200, result(body="这是显式 HTTP 测试夹具的成果，不是在线模型实测。")
    fixture = FixtureAPI()

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            request = json.loads(body["messages"][-1]["content"].rsplit("\n", 1)[-1])["input"]
            fixture.calls.append((self.path, self.headers.get("Authorization"), body, request))
            code, value = fixture.respond(request)
            if code == 200:
                content = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False)
                value = {"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
            data = json.dumps(value).encode()
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        def log_message(self, *args):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    fixture.url = f"http://127.0.0.1:{server.server_port}/v1"
    monkeypatch.setenv("LIFE_TEST_KEY", "fixture-secret")
    yield fixture
    server.shutdown()
    server.server_close()
    thread.join(3)


def host(root, api, **config):
    return APIHost(root, APIConfig(base_url=api.url, model="fixture-model", key_env="LIFE_TEST_KEY", **config))


def test_extra_provider_fields_are_audited_but_cannot_be_commands(tmp_path, api):
    api.respond = lambda request: (200, result(body="实际成果", body_note="说明", command="rewrite history"))
    response = host(tmp_path, api).run({"kind": "work"}, threading.Event())
    assert response == result(body="实际成果")
    run = next((tmp_path / "runtime/executions").iterdir())
    assert json.loads((run / "normalization.json").read_text(encoding="utf-8")) == {"ignored_fields": ["body_note", "command"]}
    assert "rewrite history" in (run / "response.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize("invalid", [{"body": "缺少字段", "extra": ""}, result(steps="不是数组", extra=""), result(body=42, extra="")])
def test_ignoring_unknown_fields_never_repairs_invalid_required_fields(tmp_path, api, invalid):
    api.respond = lambda request: (200, invalid)
    with pytest.raises(ValueError, match="Invalid host"):
        host(tmp_path, api).run({"kind": "work"}, threading.Event())
    assert not list((tmp_path / "runtime/executions").glob("*/result.json"))


def test_api_only_lifecycle_dialogue_and_restart(tmp_path, api, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("API mode must never launch an existing agent")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    clock = TestClock(datetime(2026, 10, 23, 14, tzinfo=timezone.utc))
    service = PluginService(PersistentLifeAgent.initialize(tmp_path, clock=clock, provider=HarnessProvider()))
    life = Lifecycle(service, host(tmp_path, api), interval=30)
    life.tick(); life.tick()
    assert len(list((tmp_path / "works/autonomous").glob("*.md"))) == 1
    assert not service.agent.raw.user.records()  # autonomous, without user input
    service.call("dialogue_begin", {"text": "验收测试：目前进度？", "conversation_id": "api-test"})
    life.dialogue.tick()
    assert service.call("dialogue_history", {"conversation_id": "api-test"})["records"][-1]["text"].endswith("回复。")
    life.tick()  # future schedule cannot be advanced by a reply
    assert len(api.calls) == 3
    clock.set(clock.now() + timedelta(seconds=31))
    life.tick()
    assert all(a.status == "completed" for a in service.agent.activities.all())
    due = life.state["next_wake_at"]
    reloaded = PluginService(PersistentLifeAgent(tmp_path, clock=clock, provider=HarnessProvider()))
    resumed = Lifecycle(reloaded, host(tmp_path, api), interval=30)
    resumed.tick()
    assert len(api.calls) == 4 and resumed.state["next_wake_at"] == due
    trees = reloaded.call("structure_get")
    assert trees["memory_tree"]["activity"] and trees["memory_tree"]["temporal"]
    assert trees["activity_tree"] and trees["schedule_tree"]
    assert life.status()["execution"]["model"] == "fixture-model"
    path, authorization, payload, _ = api.calls[0]
    assert path == "/v1/chat/completions" and authorization == "Bearer fixture-secret"
    assert payload["model"] == "fixture-model" and payload["response_format"] == {"type": "json_object"}
    assert "thinking" not in payload  # vendor-specific extensions are not sent to other APIs
    assert not any("fixture-secret" in p.read_text(encoding="utf-8") for p in (tmp_path / "runtime").rglob("*.*"))


@pytest.mark.parametrize("response", ["not JSON", "{}", '{"steps":[]}', '[]'])
def test_invalid_response_is_never_committed(tmp_path, api, response):
    api.respond = lambda request: (200, response)
    service = PluginService(PersistentLifeAgent.initialize(tmp_path, provider=HarnessProvider()))
    life = Lifecycle(service, host(tmp_path, api))
    with pytest.raises(ValueError, match="Invalid host"):
        life.tick()
    assert not service.agent.activities.all()
    assert not list((tmp_path / "works").rglob("*.md"))
    assert list((tmp_path / "runtime/executions").rglob("error.json"))


def test_http_error_redacts_key_and_has_no_fake_success(tmp_path, api):
    api.respond = lambda request: (429, {"error": {"message": "Rejected fixture-secret"}})
    with pytest.raises(RuntimeError, match="HTTP 429.*redacted"):
        host(tmp_path, api).run({"kind": "plan"}, threading.Event())
    assert not list(tmp_path.rglob("result.json"))
    assert not any("fixture-secret" in p.read_text(encoding="utf-8") for p in tmp_path.rglob("*.*"))


def test_user_can_cancel_slow_http_and_reply_before_old_call_returns(tmp_path, api):
    entered, release = threading.Event(), threading.Event()
    def slow(request):
        if request["kind"] == "work":
            entered.set()
            assert release.wait(5)
            return 200, result(body="必须丢弃这个过时成果")
        return 200, result(reply="已优先回复用户")
    api.respond = slow
    adapter, cancel, errors = host(tmp_path, api), threading.Event(), []
    def work():
        try:
            adapter.run({"kind": "work"}, cancel)
        except Interrupted:
            errors.append("cancelled")
    thread = threading.Thread(target=work)
    thread.start()
    try:
        assert entered.wait(3)
        cancel.set()
        thread.join(2)
        assert errors == ["cancelled"]
        reply = adapter.run({"kind": "reply"}, threading.Event())
        assert reply["reply"] == "已优先回复用户" and not release.is_set()
    finally:
        release.set()
        thread.join(3)
    assert len(list(tmp_path.rglob("result.json"))) == 1


def test_configuration_supports_text_mode_and_requires_key(tmp_path, api, monkeypatch):
    adapter = host(tmp_path, api, json_mode=False)
    adapter.run({"kind": "reply"}, threading.Event())
    assert "response_format" not in api.calls[0][2]
    monkeypatch.delenv("LIFE_TEST_KEY")
    with pytest.raises(ValueError, match="LIFE_TEST_KEY"):
        host(tmp_path, api)
    with pytest.raises(ValueError, match="base_url"):
        APIConfig(base_url="https://secret:password@example.com")
    path = tmp_path / "bad.json"
    path.write_text('{"api_key":"do-not-save-keys"}')
    with pytest.raises(TypeError):
        APIConfig.load(path)


def test_api_daemon_startup_never_resolves_codex(tmp_path, api, monkeypatch):
    from artificial_life import daemon
    def forbidden(*args, **kwargs):
        raise AssertionError("API startup must not resolve Codex")
    monkeypatch.setattr(daemon, "CodexHost", forbidden)
    monkeypatch.setattr(daemon.Lifecycle, "start", lambda self: None)
    captured = {}
    class Server:
        def start_runner(self):
            pass
        def serve_forever(self):
            raise KeyboardInterrupt
        def server_close(self):
            pass
    def create(service, config):
        captured["service"], captured["config"] = service, config
        return Server()
    monkeypatch.setattr(daemon, "create_server", create)
    config = tmp_path / "config/api.json"
    config.parent.mkdir()
    config.write_text(json.dumps({"base_url": api.url, "key_env": "LIFE_TEST_KEY", "model": "fixture-model"}))
    daemon.main(["--engine", "api", "--root", str(tmp_path)])
    assert captured["config"].port == 8769
    assert captured["service"].lifecycle.host.name == "model-api"


def test_api_supervisor_forwards_engine_and_config(tmp_path, monkeypatch):
    from artificial_life import daemon
    captured = []
    class Process:
        def __init__(self, command, **kwargs):
            captured.extend(command)
        def wait(self):
            return 73  # duplicate owner: supervisor must exit, not loop
    monkeypatch.setattr(daemon.subprocess, "Popen", Process)
    config = tmp_path / "api.json"
    daemon.main(["--supervise", "--engine", "api", "--root", str(tmp_path), "--api-config", str(config)])
    assert captured[captured.index("--engine") + 1] == "api"
    assert captured[captured.index("--api-config") + 1] == str(config)
    assert "--codex" not in captured
