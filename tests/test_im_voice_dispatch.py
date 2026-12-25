import asyncio
import base64

from artificial_life import PersistentLifeAgent
from artificial_life.dialogue_worker import DialogueWorker
from artificial_life.im_bridge import Bridge
from artificial_life.im_gateway import Gateway
from artificial_life.plugin import HarnessProvider, PluginService


def test_dispatch_reaches_dialogue_once_and_voice_follows_commit(tmp_path, monkeypatch):
    service = PluginService(PersistentLifeAgent.initialize(tmp_path / "persona", provider=HarnessProvider()))
    bridge = Bridge(tmp_path / "inbox.sqlite3", "http://127.0.0.1:8771", "persona")
    monkeypatch.setattr(bridge, "call", service.call)
    gateway = Gateway(tmp_path, "persona", 8772, qq_voice=True)
    gateway.config["qq"] = {"bot": "10001", "peer": "10002"}
    gateway.bridge = bridge
    message = {"post_type": "message", "message_type": "private", "self_id": 10001, "user_id": 10002,
               "message_id": 1, "message": [{"type": "text", "data": {"text": "任务分发，检查文档"}}]}
    sent = []

    def platform(action, data):
        if action == "get_login_info":
            return {"user_id": 10001}
        sent.append(data)

    def reply(_host, request, _cancel):
        assert request["message"] == "任务分发，检查文档"
        assert "task_dispatch" not in request
        return {"reply": "已安排给 Codex。"}

    monkeypatch.setattr(gateway, "qq_call", platform)
    worker = DialogueWorker(service, host=type("Host",(),{"run":reply})())
    existing = service.dialogue_begin("还在等待回复的文字")

    async def scenario():
        await gateway.enqueue_qq(message)
        await gateway.enqueue_qq(message)
        await gateway.enqueue_qq({**message, "message_id": 2, "user_id": 10003})
        assert service.state()["pending_turns"][0]["turn_id"] == existing["turn_id"]
        service.dialogue_commit(existing["turn_id"], "先前的回复")
        await bridge.poll(gateway.send, gateway.sessions(), voice_enabled=True)
        assert not sent
        worker.tick()
        await bridge.poll(gateway.send, gateway.sessions(), voice_enabled=True)
        assert [m["message"][0]["type"] for m in sent] == ["text"]

        async def synthesize(text):
            assert text == "已安排给 Codex。"
            return b"test-audio"

        await bridge.poll_voice(synthesize, gateway.send_voice, gateway.sessions)
        await bridge.poll_voice(synthesize, gateway.send_voice, gateway.sessions)
        assert sent[1] == {"user_id": 10002, "message": [{"type": "record", "data": {
            "file": "base64://" + base64.b64encode(b"test-audio").decode()}}]}
        assert len(sent) == 2

    try:
        asyncio.run(scenario())
        assert not any(e.event_type.startswith(("activity.", "schedule.")) for e in service.agent.runtime.timeline.events())
    finally:
        bridge.close()
