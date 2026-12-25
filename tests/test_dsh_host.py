import json
import sys
import threading
from pathlib import Path

import pytest

from artificial_life.dsh_host import DSHHost, execution_overlay, parse_events
from artificial_life.host import Interrupted
from artificial_life.storage import atomic_write_json


FAKE = r'''
import json, sys, time
request = json.loads(sys.stdin.read().splitlines()[-1])["input"]
mode = sys.argv[1]
if mode == "timeout": time.sleep(10)
if mode == "exit": raise SystemExit(7)
result = dict(name="", goal="", steps=[], body="", reply="")
if request["kind"] == "plan":
    result.update(name="港口资料研究",goal="搜集轻小说港口参考",steps=["检索视频", "整理资料", "写片段"],
        plugin_actions=[dict(step=1, capability="videos.search", arguments_json='{"query":"港口"}', input_from_step=0),
                        dict(step=2, capability="research.notes", arguments_json='{"topic":"港口"}', input_from_step=1)])
elif request["kind"] == "reply": result.update(reply="收到")
else: result["body"]="固定离线测试片段，不是真实模型成果。"
print(json.dumps(dict(type="session",sessionId="fixture")))
if mode == "tool": print(json.dumps(dict(type="tool_call", tool="forbidden")))
print(json.dumps(dict(type="status",phase="step_end",usage=dict(inputTokens=12,outputTokens=8))))
print(json.dumps(dict(type="status",phase="turn_end",reason=dict(kind="completed"))))
if mode != "missing":
    print(json.dumps(dict(type="final",text="invalid" if mode=="json" else json.dumps(result,ensure_ascii=False)),ensure_ascii=False))
'''


def host(root, mode="ok", timeout=5):
    script = root / "fake-dsh.py"
    script.parent.mkdir(parents=True, exist_ok=True)
    script.write_text(FAKE, encoding="utf-8")
    atomic_write_json(root / "config/dsh.json", {"command": [sys.executable, "-X", "utf8", str(script), mode]})
    return DSHHost(root, timeout=timeout)


def test_dsh_host_contract_and_isolated_overlay(tmp_path):
    executor = host(tmp_path)
    result = executor.run({"kind": "work"}, threading.Event())
    assert result["body"]
    path = next((tmp_path/"runtime/executions").iterdir())
    assert (path/"result.json").exists()
    patch = json.loads((path/"execution.patch.yml").read_text(encoding="utf-8"))
    assert any(p["id"] == "session-title-llm" and p["disabled"] for p in patch)
    assert any(p["id"] == "session-persistence-jsonl" and str(path) in p["config"]["root"] for p in patch)
    assert parse_events(path/"events.jsonl", {"kind":"work"}) == result


@pytest.mark.parametrize("mode", ["exit", "json", "tool", "missing", "timeout"])
def test_dsh_invalid_execution_has_no_success_result(tmp_path, mode):
    executor = host(tmp_path, mode, timeout=1)
    with pytest.raises((ValueError, RuntimeError, TimeoutError)):
        executor.run({"kind": "work"}, threading.Event())
    assert not list(tmp_path.rglob("result.json"))
    assert list(tmp_path.rglob("error.json"))


def test_dsh_inflight_cancel_terminates_process(tmp_path):
    executor = host(tmp_path, "timeout")
    cancel = threading.Event()
    timer = threading.Timer(.4, cancel.set)
    timer.start()
    try:
        with pytest.raises(Interrupted):
            executor.run({"kind": "work"}, cancel)
    finally:
        timer.cancel()
    assert not list(tmp_path.rglob("result.json"))


def test_dsh_final_artifact_scenario_without_model(tmp_path, monkeypatch):
    import importlib.util
    script = Path(__file__).resolve().parents[1] / "scripts/verify_plugin_activities.py"
    spec = importlib.util.spec_from_file_location("dsh_audit", script)
    audit = importlib.util.module_from_spec(spec); spec.loader.exec_module(audit)
    class FixtureDSH(DSHHost):
        def __init__(self, root, timeout=180):
            # Only this test replaces the executable with an explicit fake process.
            configured = host(root)
            self.__dict__.update(configured.__dict__)
    monkeypatch.setattr(audit, "DSHHost", FixtureDSH)
    audit.produce(tmp_path, "dsh")
    from datetime import datetime, timezone
    atomic_write_json(tmp_path/"最终收集.json", {"error": None,"elapsed_seconds":10,"collection_count":1,"collected_at":datetime.now(timezone.utc).isoformat()})
    report = audit.verify(tmp_path, "dsh")
    assert report["status"] == "passed", report
    assert report["model_calls"] == 3
    assert report["host_usage"]["input_tokens"] == 36
    assert report["host_usage"]["cached_input_tokens"] is None
    assert report["user_acceptance"] == "pending"


def test_daemon_routes_dsh_engine_without_model_or_service_install(tmp_path, monkeypatch):
    from artificial_life import daemon
    from artificial_life.lifecycle import Lifecycle
    captured = {}
    def fake_host(root, config_path, timeout):
        captured.update(root=root, config_path=config_path, timeout=timeout)
        return host(root)
    class NoBackgroundLife(Lifecycle):
        def start(self): pass
        def stop(self): pass
    class LocalServer:
        def start_runner(self): pass
        def serve_forever(self): raise KeyboardInterrupt()
        def server_close(self): pass
    def server(service, config):
        captured.update(port=config.port, title=config.title)
        return LocalServer()
    monkeypatch.setattr(daemon, "DSHHost", fake_host)
    monkeypatch.setattr(daemon, "Lifecycle", NoBackgroundLife)
    monkeypatch.setattr(daemon, "create_server", server)
    daemon.main(["--engine", "dsh", "--root", str(tmp_path), "--timeout", "12"])
    assert captured["port"] == 8770
    assert captured["title"] == "DeepSeek Harness 版"
    assert captured["timeout"] == 12
    assert not list(tmp_path.rglob("events.jsonl"))
