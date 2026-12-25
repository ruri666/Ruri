import asyncio
import base64
import json
import threading
from contextlib import nullcontext
from types import SimpleNamespace
from urllib.request import Request, urlopen

from artificial_life import PersistentLifeAgent
from artificial_life.im_bridge import Bridge
from artificial_life.im_gateway import Gateway
from artificial_life.speech import speech_segments
from artificial_life.webui import create_server
from artificial_life import wechat_audio


def test_speech_segments_preserve_spoken_text_and_limit_chunks():
    text = "## 回复\n你好！[项目文档](https://example.org)在这里。\n```py\nprint(42)\n```\n" + "很长的内容" * 80
    segments = list(speech_segments(text))
    assert segments[0] == "回复 你好！ 项目文档在这里。"
    assert "print" not in "".join(segments)
    assert "".join(segments[1:]) == "很长的内容" * 80
    assert max(map(len, segments)) <= 140


def test_voice_web_routes_can_stream_without_writing_dialogue(tmp_path, monkeypatch):
    agent = PersistentLifeAgent.initialize(tmp_path / "persona")
    with create_server(agent, config=None) as server:
        calls = []
        def synthesize(text):
            calls.append(text)
            return text.encode()

        monkeypatch.setattr(server.speech, "synthesize", synthesize)
        worker = threading.Thread(target=server.serve_forever, daemon=True)
        worker.start()
        origin = f"http://127.0.0.1:{server.server_port}"
        try:
            text = "第一段为尽快听到完整的语音提供了一句可以读出的回答。第二段也能接着播放。"
            body = json.dumps({"text": text, "stream": True}).encode()
            with urlopen(Request(origin + "/api/voice/speech", data=body,
                                 headers={"Content-Type": "application/json"})) as response:
                assert [base64.b64decode(json.loads(line)["audio"]).decode() for line in response] == calls
            assert len(calls) == 2
            assert server.tools.dialogue_history()["records"] == []
        finally:
            server.shutdown()
            worker.join()


def test_qq_voice_is_transcribed_only_for_bound_peer_and_deduplicated(tmp_path, monkeypatch):
    gateway = Gateway(tmp_path, "persona", 8772)
    gateway.config["qq"] = {"bot": "10001", "peer": "10002"}
    gateway.bridge = Bridge(tmp_path / "inbox.sqlite3", "http://127.0.0.1:8771", "persona")
    def unexpected_call(*args):
        raise AssertionError("Client transcription must not fetch audio")

    monkeypatch.setattr(gateway, "qq_call", unexpected_call)
    event = {"post_type": "message", "message_type": "private", "self_id": 10001, "user_id": 10002,
             "message_id": 1, "message": [{"type": "record", "data": {"text": "语音内容"}}]}

    async def scenario():
        await gateway.enqueue_qq({**event, "user_id": 10003})
        await gateway.enqueue_qq({**event, "message_id": 2, "message": [{"type": "record", "data": {"file": "id"}}]})
        await gateway.enqueue_qq(event)
        await gateway.enqueue_qq(event)

    try:
        asyncio.run(scenario())
        assert gateway.bridge.db.execute("SELECT count(*) FROM inbox").fetchone()[0] == 1
        assert gateway.bridge.db.execute("SELECT text FROM inbox").fetchone()[0] == "语音内容"
    finally:
        gateway.bridge.close()


def test_wechat_uses_only_platform_transcript(tmp_path, monkeypatch):
    gateway = Gateway(tmp_path, "persona", 8772)
    gateway.bridge = Bridge(tmp_path / "inbox.sqlite3", "http://127.0.0.1:8771", "persona")
    account = dict(peer="peer", bot="bot", cursor="", context="context")
    event = dict(from_user_id="peer", message_type=1, message_id=1,
                 item_list=[{"type": 3, "voice_item": {"media": {"id": "unused"}, "text": "微信转写"}}])
    monkeypatch.setattr("artificial_life.im_gateway.wechat_request", lambda *args, **kwargs: {"msgs": [event]})
    try:
        asyncio.run(gateway.wechat_updates(account))
        assert gateway.bridge.db.execute("SELECT text FROM inbox").fetchone()[0] == "微信转写"
    finally:
        gateway.bridge.close()


def test_wechat_audio_attachment_uses_cdn_file_protocol(monkeypatch):
    import pytest

    pytest.importorskip("cryptography")
    monkeypatch.setattr(wechat_audio, "transcode", lambda audio, *args: b"mp3 payload")
    captured = {}

    def open_cdn(request, **_):
        assert request.full_url.startswith(wechat_audio.CDN + "/upload?")
        captured["ciphertext"] = request.data
        return nullcontext(SimpleNamespace(headers={"x-encrypted-param": "media-reference"}))

    def api(method, *, account, data):
        assert method == "getuploadurl"
        assert data["media_type"] == 3 and data["to_user_id"] == account["peer"]
        assert data["rawsize"] == len(b"mp3 payload")
        captured["key"] = bytes.fromhex(data["aeskey"])
        return {"upload_param": "upload-token"}

    item = wechat_audio.upload_audio(SimpleNamespace(open=open_cdn), api, {"peer": "peer"}, b"wav")
    assert item["type"] == 4 and item["file_item"]["file_name"].endswith(".mp3")
    assert item["file_item"]["media"]["encrypt_query_param"] == "media-reference"
    assert wechat_audio.crypt(captured["ciphertext"], captured["key"], encrypt=False) == b"mp3 payload"
