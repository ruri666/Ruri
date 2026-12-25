import asyncio
import json
import threading
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from artificial_life import PersistentLifeAgent
from artificial_life.im_bridge import Bridge
from artificial_life.im_gateway import Gateway, qq_message
from artificial_life.plugin import HarnessProvider, PluginService
from artificial_life.webui import WebUIConfig, create_server


@pytest.fixture
def service(tmp_path):
    return PluginService(PersistentLifeAgent.initialize(tmp_path / "persona", provider=HarnessProvider()))


def receive(service, source="qq-event", conversation="qq-alice", text="你好"):
    return service.call("dialogue_receive", {"source_id": source, "text": text,
        "conversation_id": conversation, "persona_id": "persona"})


def test_ingress_replay_restart_and_binding_isolation(service):
    before = service.agent.runtime.schedule.to_dict() if hasattr(service.agent.runtime.schedule, "to_dict") else None
    first = receive(service)
    assert receive(service) == first
    restarted = PluginService(service.agent)
    assert receive(restarted) == first
    assert len(service.dialogue_history("qq-alice")["records"]) == 1
    assert len(service.dialogue_history("wechat-alice")["records"]) == 0
    with pytest.raises(ValueError, match="reused"):
        receive(service, text="different")
    with pytest.raises(ValueError, match="persona"):
        service.call("dialogue_status", {"turn_id": first["turn_id"], "conversation_id": "qq-alice", "persona_id": "other"})
    with pytest.raises(ValueError, match="another conversation"):
        service.call("dialogue_status", {"turn_id": first["turn_id"], "conversation_id": "wechat-alice", "persona_id": "persona"})
    with pytest.raises(ValueError, match="pending dialogue"):
        receive(service, "wechat-event", "wechat-alice")
    service.call("dialogue_commit", {"turn_id": first["turn_id"], "reply": "QQ reply"})
    other = receive(service, "wechat-event", "wechat-alice")
    assert other["turn_id"] != first["turn_id"]
    if before is not None:
        assert service.agent.runtime.schedule.to_dict() == before
    assert not any(e.event_type.startswith("activity.") or e.event_type.startswith("schedule.") for e in service.agent.runtime.timeline.events())


def test_reserved_receipt_never_replays_ambiguous_input(service, monkeypatch):
    original = service.dialogue_begin
    def crash(*args, **kwargs):
        original(*args, **kwargs)
        raise RuntimeError("simulated crash after canonical input")
    monkeypatch.setattr(service, "dialogue_begin", crash)
    with pytest.raises(RuntimeError):
        receive(service)
    with pytest.raises(ValueError, match="reconcile"):
        receive(service)
    assert len(service.dialogue_history("qq-alice")["records"]) == 1


def test_http_bridge_waits_for_real_commit_and_survives_restart(service, tmp_path):
    server = create_server(service, WebUIConfig(port=0, auto_heartbeat=False))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    path = tmp_path / "bridge.db"
    bridge = Bridge(path, url, "persona")
    sessions = {"qq:FriendMessage:alice", "wechat:FriendMessage:alice"}
    sent = []
    async def send(session, text):
        sent.append((session, text))
        return True
    try:
        for session in sessions:
            bridge.enqueue(session, "same-platform-id", "你好")
        asyncio.run(bridge.poll(send, sessions))
        assert not sent
        rows = bridge.db.execute("SELECT * FROM inbox").fetchall()
        assert len({r["conversation"] for r in rows}) == 2
        bridge.close()
        bridge = Bridge(path, url, "persona")
        for _ in sessions:
            rows = bridge.db.execute("SELECT * FROM inbox WHERE state='pending'").fetchall()
            for row in rows:
                service.call("dialogue_commit", {"turn_id": row["turn_id"], "reply": row["session"] + " reply"})
            asyncio.run(bridge.poll(send, sessions))
        asyncio.run(bridge.poll(send, sessions))
        assert sorted(sent) == sorted((s, s + " reply") for s in sessions)
        assert all(r[0] == "sent" for r in bridge.db.execute("SELECT state FROM inbox"))
    finally:
        bridge.close()
        server.shutdown(); server.server_close(); thread.join(3)


def test_unknown_send_is_not_automatically_duplicated(tmp_path):
    bridge = Bridge(tmp_path / "outbox.db", "http://127.0.0.1:8771", "persona")
    key = bridge.enqueue("qq:FriendMessage:alice", "1", "hi")
    bridge.update(key, state="ready", reply="reply")
    calls = []
    async def ambiguous(session, text):
        calls.append(text)
        raise OSError("connection lost after possible delivery")
    with pytest.raises(OSError):
        asyncio.run(bridge.poll(ambiguous, {"qq:FriendMessage:alice"}))
    asyncio.run(bridge.poll(ambiguous, {"qq:FriendMessage:alice"}))
    assert calls == ["reply"]
    assert bridge.db.execute("SELECT state FROM inbox").fetchone()[0] == "uncertain"
    bridge.close()


def test_revoked_session_receives_nothing(tmp_path):
    bridge = Bridge(tmp_path / "revoked.db", "http://127.0.0.1:8771", "persona")
    key = bridge.enqueue("qq:FriendMessage:alice", "1", "hi")
    bridge.update(key, state="ready", reply="reply")
    async def forbidden(*args):
        pytest.fail("Revoked binding must not deliver")
    asyncio.run(bridge.poll(forbidden, set()))
    bridge.close()


def test_qq_private_message_checks_both_accounts_and_reply_stays_bound(tmp_path, monkeypatch):
    gateway = Gateway(tmp_path, "persona", 8772)
    gateway.config["qq"] = {"bot": "10001", "peer": "10002"}
    event = {"post_type": "message", "message_type": "private", "self_id": 10001, "user_id": 10002,
             "message_id": 3, "message": [{"type": "text", "data": {"text": "你好"}}]}
    assert qq_message(event, "10001", "10002") == ("qq:10001:10002", "3", "你好")
    assert qq_message({**event, "user_id": 10003}, "10001", "10002") is None
    assert qq_message({**event, "message_type": "group"}, "10001", "10002") is None
    calls = []
    def platform(action, data):
        calls.append((action, data))
        return {"user_id": 10003}
    monkeypatch.setattr(gateway, "qq_call", platform)
    assert asyncio.run(gateway.send("qq:10001:10002", "test")) is False
    assert calls == [("get_login_info", {})]


def test_shared_history_replies_only_to_origin(service, tmp_path, monkeypatch):
    server = create_server(service, WebUIConfig(port=0, auto_heartbeat=False))
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    url = f"http://127.0.0.1:{server.server_address[1]}"
    session = "qq:10001:10002"
    path = tmp_path / "bridge.db"
    bridge = Bridge(path, url, "persona")
    sent = []

    async def send(target, message):
        sent.append((target, message))
        return True

    try:
        old = service.dialogue_begin("Earlier web message", origin="web")
        service.dialogue_commit(old["turn_id"], "Earlier reply")

        request = Request(url + "/api/message/stream", data=json.dumps({"text": "From browser"}).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=5) as response:
            result = response.read().decode()
        turn = next(json.loads(line[6:])["data"]["response"]["turn_id"]
                    for line in result.splitlines() if line.startswith("data: ") and '"turn_id"' in line)
        service.dialogue_commit(turn, "Browser reply")
        bridge.close()
        bridge = Bridge(path, url, "persona")
        asyncio.run(bridge.poll(send, {session}))

        event = {"post_type": "message", "message_type": "private", "self_id": 10001, "user_id": 10002,
                 "message_id": 3, "message": [{"type": "text", "data": {"text": "From QQ"}}]}
        gateway = Gateway(tmp_path, "persona", 8772)
        gateway.bridge = bridge
        gateway.config["qq"] = {"bot": "10001", "peer": "10002"}
        asyncio.run(gateway.enqueue_qq(event))
        asyncio.run(bridge.poll(send, {session}))
        turn = bridge.db.execute("SELECT turn_id FROM inbox WHERE state='pending'").fetchone()[0]
        service.dialogue_commit(turn, "QQ reply")
        asyncio.run(bridge.poll(send, {session}))
        asyncio.run(gateway.enqueue_qq(event))
        asyncio.run(bridge.poll(send, {session}))

        account = {"bot": "wx", "peer": "peer", "cursor": "", "context": "ctx"}
        gateway.config["wechat"] = account
        assert gateway.sessions() == {session, "wechat:wx:peer"}
        monkeypatch.setattr("artificial_life.im_gateway.wechat_request", lambda *a, **kw: {"msgs": [
            {"from_user_id": "peer", "message_type": 1, "message_id": 3,
             "item_list": [{"type": 1, "text_item": {"text": "From WeChat"}}]}]})
        asyncio.run(gateway.wechat_updates(account))
        asyncio.run(bridge.poll(send, gateway.sessions()))
        turn = bridge.db.execute("SELECT turn_id FROM inbox WHERE state='pending'").fetchone()[0]
        service.dialogue_commit(turn, "WeChat reply")
        asyncio.run(bridge.poll(send, gateway.sessions()))

        with urlopen(url + "/api/dialogue?conversation_id=default", timeout=5) as response:
            records = json.load(response)["records"]
        assert [record["text"] for record in records] == ["Earlier web message", "Earlier reply",
            "From browser", "Browser reply", "From QQ", "QQ reply", "From WeChat", "WeChat reply"]
        before = records[-2]["record_id"]
        with urlopen(url + "/api/dialogue?limit=2&before=" + before, timeout=5) as response:
            previous = json.load(response)
        assert previous["has_more"] and previous["records"] == records[4:6]
        assert sent == [(session, "QQ reply"), ("wechat:wx:peer", "WeChat reply")]
    finally:
        bridge.close()
        server.shutdown()
        server.server_close()
        thread.join(3)


def test_gateway_tracks_panel_persona_without_reassigning_inbox(tmp_path):
    active = "first"
    bridge = Bridge(tmp_path / "inbox.sqlite3", "http://127.0.0.1:8771", lambda: active)
    session = "wechat:bot:peer"
    key = bridge.enqueue(session, "1", "first message", "default")
    bridge.update(key, state="ready", reply="old web copy")
    active = "second"
    bridge.enqueue(session, "2", "second message", "default")
    bridge.close()
    bridge = Bridge(tmp_path / "inbox.sqlite3", "http://127.0.0.1:8771", lambda: active)
    assert [tuple(row) for row in bridge.db.execute("SELECT persona,state FROM inbox ORDER BY rowid")] == [
        ("first", "cancelled"), ("second", "queued")]
    bridge.close()
