"""Persisted message/transport checks, independent of LLM prose or timing."""
import hashlib
import json
import threading
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import Request, urlopen

import pytest

from artificial_life import PersistentLifeAgent
from artificial_life.plugin import HarnessProvider, PluginService
from artificial_life.webui import create_server, WebUIConfig


def test_harness_pending_then_commit_never_becomes_assistant_history(tmp_path):
    service = PluginService(PersistentLifeAgent.initialize(tmp_path, provider=HarnessProvider()))
    server = create_server(service, WebUIConfig(port=0, auto_heartbeat=False))
    thread = threading.Thread(target=server.serve_forever, daemon=True); thread.start()
    base = f"http://127.0.0.1:{server.server_address[1]}"
    try:
        request = Request(base+"/api/message/stream", method="POST", headers={"Content-Type":"application/json"},
            data=json.dumps({"text":"异步界面测试", "conversation_id":"ui-test"}).encode())
        with urlopen(request, timeout=5) as response:
            stream = response.read().decode("utf-8")
        assert "等待 harness 回复" not in stream
        events = [json.loads(line[6:]) for line in stream.splitlines() if line.startswith("data: ")]
        result = events[-1]["data"]["response"]
        assert result["pending"] is True and result["agent"] is None
        assert [r["role"] for r in service.dialogue_history("ui-test")["records"]] == ["user"]
        with pytest.raises(HTTPError) as rejected:
            urlopen(request, timeout=5)
        assert rejected.value.code == 400
        assert rejected.value.headers.get_content_type() == "application/json"
        assert "pending dialogue turn" in json.load(rejected.value)["message"]
        pending = service.state()["pending_turns"][0]
        service.call("dialogue_commit", {"turn_id":pending["turn_id"], "reply":"真实提交的测试回复"})
        history = service.dialogue_history("ui-test")["records"]
        assert [r["role"] for r in history] == ["user", "agent"]
        assert history[-1]["text"] == "真实提交的测试回复"
        assert not service.state()["pending_turns"]
        with urlopen(base, timeout=5) as response:
            page = response.read().decode("utf-8")
        assert 'id="reply-status"' in page and 'aria-live="polite"' in page
        assert "等待 harness 回复" not in page
    finally:
        server.shutdown(); server.server_close(); thread.join(5)


def test_web_batch_resets_deadline_and_discards_inflight_reply(tmp_path):
    from datetime import datetime, timedelta, timezone
    from artificial_life.clock import TestClock
    from artificial_life.dialogue_worker import DialogueWorker
    from artificial_life.host import Interrupted

    clock = TestClock(datetime.now(timezone.utc))
    service = PluginService(PersistentLifeAgent.initialize(tmp_path, provider=HarnessProvider(), clock=clock))
    calls = []

    def send(message):
        return list(service.stream(message, "chat", origin="web", web_batch=True))

    class Host:
        native_execution = True

        def run(self, request, cancel):
            calls.append(request["message"])
            if len(calls) == 1:
                send("third")
                return {"reply": "obsolete"}
            return {"reply": "One! Two."}

    worker = service.dialogue_worker = DialogueWorker(service, Host())
    send("first")
    clock.advance(timedelta(seconds=2))
    send("second")
    clock.advance(timedelta(seconds=2))
    worker.tick()
    assert not calls
    clock.advance(timedelta(seconds=1))
    with pytest.raises(Interrupted):
        worker.tick()
    clock.advance(timedelta(seconds=3))
    worker.tick()
    assert calls == ["first\nsecond", "first\nsecond\nthird"]
    assert [r["text"] for r in service.dialogue_history("chat")["records"]] == [
        "first", "second", "third", "One! Two."]


def test_work_preview_resolves_verified_legacy_article(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    workspace = tmp_path / "personas" / "reader"
    service = PluginService(PersistentLifeAgent.initialize(workspace, provider=HarnessProvider()))
    original = tmp_path / ".artificial-life/runs/reader-20261112-152056/works/正文.md"
    original.parent.mkdir(parents=True)
    original.write_text("# 一篇文章\n\n## body\n\n文章正文。\n\n## outcome\n\n任务梗概。", encoding="utf-8")
    receipt = workspace / "works/autonomous/receipt.md"
    receipt.parent.mkdir(parents=True)
    digest = hashlib.sha256(original.read_bytes()).hexdigest()
    receipt.write_text(f"已生成并核验文件：{original}\n\nSHA-256={digest}", encoding="utf-8")

    server = create_server(service, WebUIConfig(port=0, auto_heartbeat=False))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{server.server_port}"
    path = quote(receipt.relative_to(workspace).as_posix())
    try:
        with urlopen(base + "/api/work-preview?path=" + path, timeout=3) as response:
            preview = json.load(response)
        assert preview["name"] == original.name and preview["title"] == "一篇文章"
        assert preview["content"] == "文章正文。"
        with urlopen(base + "/api/work-file?path=" + path, timeout=3) as response:
            assert response.read() == original.read_bytes()
    finally:
        server.shutdown()
        server.server_close()
        thread.join(5)
