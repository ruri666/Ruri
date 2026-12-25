"""Local QQ and WeChat transport for the existing dialogue service."""
from __future__ import annotations

import argparse
import asyncio
import base64
import hmac
import io
import json
import re
import secrets
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener
from uuid import uuid4

from .im_bridge import Bridge
from .lease import RootLease
from .storage import atomic_write_json, read_json
from .wechat_audio import upload_audio

WECHAT = "https://ilinkai.weixin.qq.com"
QQ_API = "http://127.0.0.1:3011"


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def request_json(url, data=None, headers=None, timeout=12, limit=4 * 1024 * 1024):
    request = Request(url, data=None if data is None else json.dumps(data).encode(),
                      headers={"Content-Type": "application/json", **(headers or {})})
    with build_opener(ProxyHandler({}), NoRedirect()).open(request, timeout=timeout) as response:
        value = json.loads(response.read(limit))
    if not isinstance(value, dict):
        raise ValueError("Invalid platform response")
    return value


def wechat_request(endpoint, *, query=None, data=None, account=None, timeout=12):
    base = (account or {}).get("base", WECHAT)
    parsed = urlsplit(base)
    if parsed.scheme != "https" or parsed.username or parsed.password or not (
        parsed.hostname == "ilinkai.weixin.qq.com" or (parsed.hostname or "").endswith(".ilinkai.weixin.qq.com")
        or re.fullmatch(r"ilinkai-[a-z0-9-]+\.weixin\.qq\.com", parsed.hostname or "")
    ):
        raise ValueError("Unexpected WeChat server")
    headers = {"iLink-App-ClientVersion": "1", "AuthorizationType": "ilink_bot_token",
               "X-WECHAT-UIN": base64.b64encode(str(secrets.randbits(32)).encode()).decode()}
    if account:
        headers["Authorization"] = "Bearer " + account["token"]
    url = base.rstrip("/") + "/ilink/bot/" + endpoint
    value = request_json(url + ("?" + urlencode(query) if query else ""), data, headers, timeout)
    if value.get("ret", 0) not in (0, None) or value.get("errcode", 0) not in (0, None):
        raise RuntimeError("WeChat request failed")
    return value


def qq_segments(event, bot, peer):
    if not bot or not peer or event.get("post_type") != "message" or event.get("message_type") != "private":
        return None
    if str(event.get("self_id")) != bot or str(event.get("user_id")) != peer or bot == peer:
        return None
    segments = event.get("message")
    if not isinstance(segments, list) or not segments or any(not isinstance(x, dict) for x in segments):
        return None
    message_id = event.get("message_id")
    if message_id is not None:
        return f"qq:{bot}:{peer}", str(message_id), segments
    return None


def qq_message(event, bot, peer):
    match = qq_segments(event, bot, peer)
    if match and all(x.get("type") == "text" for x in match[2]):
        text = "".join(str(x.get("data", {}).get("text", "")) for x in match[2]).strip()
        if 0 < len(text) <= 10000:
            return *match[:2], text
    return None


class Gateway:
    def __init__(self, directory, persona, port, *, qq_voice=True):
        self.directory = directory
        self.persona = persona
        self.port = port
        self.voice_replies = qq_voice
        self.file = directory / "settings.json"
        self.config = read_json(self.file, {})
        self.config.setdefault("qq_key", secrets.token_urlsafe(32))
        self.config.setdefault("qq_token", secrets.token_urlsafe(32))
        self.config.setdefault("napcat_token", secrets.token_urlsafe(24))
        self.lock = threading.RLock()
        self.qr = None
        self.qr_state = "未绑定"
        self.errors = {}
        self.loop = None
        self.ready = threading.Event()
        self.stop = threading.Event()
        self.save()

    def save(self):
        atomic_write_json(self.file, self.config)

    def prepare_napcat(self):
        target = self.directory / "napcat" / "config"
        web = target / "webui.json"
        if not web.exists():
            atomic_write_json(web, {"host": "0.0.0.0", "port": 6099, "token": self.config["napcat_token"], "loginRate": 3})
        onebot = target / "onebot11.json"
        if not onebot.exists():
            atomic_write_json(onebot, {"network": {
                "httpServers": [{"name": "artificial-life-api", "enable": True, "port": 3000, "host": "0.0.0.0",
                    "enableCors": False, "messagePostFormat": "array", "token": self.config["qq_token"]}],
                "httpClients": [{"name": "artificial-life-events", "enable": True, "messagePostFormat": "array",
                    "url": f"http://host.docker.internal:{self.port}/onebot/" + self.config["qq_key"]}]}})
        (self.directory / "napcat" / "qq").mkdir(parents=True, exist_ok=True)

    def qq_call(self, action, data):
        headers = {"Authorization": "Bearer " + self.config["qq_token"]}
        result = request_json(f"{QQ_API}/{action}", data, headers)
        if result.get("status") != "ok" or result.get("retcode") != 0:
            raise RuntimeError("OneBot request failed")
        return result.get("data")

    def bind_qq(self, peer):
        if not isinstance(peer, str) or not re.fullmatch(r"[1-9][0-9]{4,11}", peer):
            raise ValueError("请输入私聊对象的 QQ 号")
        bot = str(self.qq_call("get_login_info", {})["user_id"])
        if bot == peer:
            raise ValueError("请填写用来与机器人聊天的 QQ 号")
        with self.lock:
            binding = {"bot": bot, "peer": peer}
            self.config["qq"] = binding
            self.save()

    def start_wechat(self):
        import qrcode
        import qrcode.image.svg

        with self.lock:
            if self.config.get("wechat"):
                raise ValueError("微信已经绑定")
        result = wechat_request("get_bot_qrcode", query={"bot_type": "3"})
        image = qrcode.make(result["qrcode_img_content"], image_factory=qrcode.image.svg.SvgPathImage)
        data = io.BytesIO()
        image.save(data)
        with self.lock:
            self.qr = (result["qrcode"], time.monotonic() + 300)
            self.qr_state = "等待扫码"
        return "data:image/svg+xml;base64," + base64.b64encode(data.getvalue()).decode()

    async def wechat_loop(self):
        while not self.stop.is_set():
            try:
                with self.lock:
                    qr = self.qr
                    account = self.config.get("wechat")
                if account:
                    await self.wechat_updates(account)
                elif qr:
                    await self.poll_qr(qr)
                self.errors.pop("wechat", None)
            except Exception as exc:
                self.errors["wechat"] = type(exc).__name__
            await asyncio.sleep(2)

    async def poll_qr(self, qr):
        result = {} if time.monotonic() > qr[1] else await asyncio.to_thread(
            wechat_request, "get_qrcode_status", query={"qrcode": qr[0]}, timeout=40)
        with self.lock:
            if self.qr is not qr:
                return
            status = result.get("status", "expired")
            if status == "confirmed":
                token, bot, peer = (result.get(x) for x in ("bot_token", "ilink_bot_id", "ilink_user_id"))
                if not all(isinstance(x, str) and x for x in (token, bot, peer)):
                    self.qr = None
                    self.qr_state = "平台未返回账号信息"
                    return
                self.config["wechat"] = {"token": token, "bot": bot, "peer": peer,
                    "base": result.get("baseurl") or WECHAT, "cursor": "", "context": ""}
                self.save()
                self.qr = None
            elif status in {"expired", "denied", "canceled", "cancel"}:
                self.qr = None
                self.qr_state = "扫码已结束，可重新生成"
            elif status == "scaned":
                self.qr_state = "已扫码，等待手机确认"

    async def wechat_updates(self, account):
        result = await asyncio.to_thread(wechat_request, "getupdates", account=account, timeout=45,
            data={"base_info": {"channel_version": "0.4.0"}, "get_updates_buf": account["cursor"]})
        context = account["context"]
        for event in result.get("msgs", []):
            if event.get("from_user_id") != account["peer"] or event.get("message_type") != 1:
                continue
            items = event.get("item_list") or []
            message_id = event.get("message_id") or event.get("msg_id") or event.get("client_id")
            if event.get("context_token"):
                context = event["context_token"]
            session = f"wechat:{account['bot']}:{account['peer']}"
            if not message_id or not context or self.bridge.received(session, str(message_id)):
                continue
            parts = []
            for item in items:
                if item.get("type") == 1:
                    parts.append(item.get("text_item", {}).get("text") or "")
                elif item.get("type") == 3:
                    voice = item.get("voice_item") or {}
                    parts.append(voice.get("text") or "")
            text = " ".join(filter(None, parts)).strip()
            if 0 < len(text) <= 10000:
                self.bridge.enqueue(session, str(message_id), text, conversation="default")
        cursor = result.get("get_updates_buf") or account["cursor"]
        if cursor != account["cursor"] or context != account["context"]:
            with self.lock:
                account.update(cursor=cursor, context=context)
                self.save()

    def sessions(self):
        with self.lock:
            sessions = {f"{platform}:{self.config[platform]['bot']}:{self.config[platform]['peer']}"
                        for platform in ("qq", "wechat") if self.config.get(platform)}
            return sessions

    async def send_qq(self, session, segment):
        if session not in self.sessions():
            return False
        _, bot, peer, *_ = session.split(":")
        actual = await asyncio.to_thread(self.qq_call, "get_login_info", {})
        if str(actual["user_id"]) != bot or session not in self.sessions():
            return False
        await asyncio.to_thread(self.qq_call, "send_private_msg", {"user_id": int(peer), "message": [segment]})
        return True

    async def send_voice(self, session, audio):
        if session.startswith("wechat:"):
            if session not in self.sessions():
                return False
            account = self.config["wechat"]
            opener = build_opener(ProxyHandler({}), NoRedirect())
            item = await asyncio.to_thread(upload_audio, opener, wechat_request, account, audio)
            return await self.send_wechat(session, item)
        return await self.send_qq(session, {"type": "record", "data": {
            "file": "base64://" + base64.b64encode(audio).decode("ascii")}})

    async def send(self, session, text):
        if session not in self.sessions():
            return False
        if session.startswith("qq:"):
            return await self.send_qq(session, {"type": "text", "data": {"text": text}})
        return await self.send_wechat(session, {"type": 1, "text_item": {"text": text}})

    async def send_wechat(self, session, item):
        if session not in self.sessions():
            return False
        account = self.config["wechat"]
        await asyncio.to_thread(wechat_request, "sendmessage", account=account, data={
            "base_info": {"channel_version": "0.4.0"}, "msg": {"from_user_id": "", "to_user_id": account["peer"],
                "client_id": uuid4().hex, "message_type": 2, "message_state": 2, "context_token": account["context"],
                "item_list": [item]}})
        return True

    async def enqueue_qq(self, event):
        account = self.config.get("qq", {})
        message = qq_message(event, account.get("bot"), account.get("peer"))
        if message:
            self.bridge.enqueue(*message, conversation="default")
            return
        match = qq_segments(event, account.get("bot"), account.get("peer"))
        if not match or len(match[2]) != 1 or match[2][0].get("type") != "record":
            return
        session, message_id, segments = match
        segment = segments[0].get("data") or {}
        text = segment.get("text")
        if isinstance(text, str) and 0 < len(text.strip()) <= 10000:
            self.bridge.enqueue(session, message_id, text.strip(), conversation="default")

    async def sidecar_loop(self, name, poll):
        while not self.stop.is_set():
            try:
                await poll()
                self.errors.pop(name, None)
            except Exception as exc:
                self.errors[name] = type(exc).__name__
            await asyncio.sleep(0.25)

    async def run(self):
        self.loop = asyncio.get_running_loop()
        self.bridge = Bridge(self.directory / "inbox.sqlite3", "http://127.0.0.1:8771", self.persona)
        workers = [asyncio.create_task(self.wechat_loop())]
        if self.voice_replies:
            workers.append(asyncio.create_task(self.sidecar_loop("voice", lambda: self.bridge.poll_voice(
                self.bridge.synthesize, self.send_voice, self.sessions))))
        self.ready.set()
        try:
            while not self.stop.is_set():
                try:
                    await self.bridge.poll(self.send, self.sessions(),
                                           voice_enabled=self.voice_replies)
                    self.errors.pop("dialogue", None)
                except Exception as exc:
                    self.errors["dialogue"] = type(exc).__name__
                await asyncio.sleep(1)
        finally:
            for worker in workers:
                worker.cancel()
            await asyncio.gather(*workers, return_exceptions=True)
            self.bridge.close()


class Handler(BaseHTTPRequestHandler):
    max_body_size = 524288

    def log_message(self, *args):
        pass

    @property
    def gateway(self):
        return self.server.gateway

    def send_body(self, value, status=200):
        html = isinstance(value, bytes)
        data = value if html else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "text/html; charset=utf-8" if html else "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Frame-Options", "DENY")
        self.end_headers()
        self.wfile.write(data)

    def local(self, mutation=False):
        origin = f"http://127.0.0.1:{self.gateway.port}"
        return (self.headers.get("Host") == origin.removeprefix("http://") and
                (not mutation or self.headers.get("Origin") == origin))

    def do_GET(self):
        if not self.local():
            return self.send_body({}, 403)
        if self.path == "/":
            return self.send_body((Path(__file__).parent / "assets/im.html").read_bytes())
        if self.path == "/api/status":
            return self.send_body({"persona": self.gateway.bridge.persona, "qq": bool(self.gateway.config.get("qq")),
                "wechat": "已绑定" if self.gateway.config.get("wechat") else self.gateway.qr_state,
                "voice_replies": self.gateway.voice_replies, "errors": dict(self.gateway.errors)})
        return self.send_body({}, 404)

    def read_json_body(self, *, allow_chunked=False):
        if self.headers.get_content_type() != "application/json":
            raise ValueError("Expected JSON")
        lengths = self.headers.get_all("Content-Length", [])
        encodings = self.headers.get_all("Transfer-Encoding", [])
        if not encodings:
            if len(lengths) != 1 or not re.fullmatch(r"[0-9]{1,6}", lengths[0]):
                raise ValueError("Invalid body length")
            size = int(lengths[0])
            if not 0 < size <= self.max_body_size:
                raise ValueError("Invalid body length")
            return json.loads(self.rfile.read(size))
        if not allow_chunked or lengths or len(encodings) != 1 or encodings[0].lower() != "chunked":
            raise ValueError("Invalid transfer encoding")

        # NapCat writes the event with Node's HTTP client and omits Content-Length.
        body = bytearray()
        while True:
            line = self.rfile.readline(18)
            if not re.fullmatch(rb"[0-9a-fA-F]{1,16}\r\n", line):
                raise ValueError("Invalid chunk header")
            size = int(line, 16)
            if size == 0:
                if self.rfile.read(2) != b"\r\n":
                    raise ValueError("Invalid chunk terminator")
                return json.loads(body)
            if len(body) + size > self.max_body_size:
                raise ValueError("Body too large")
            chunk = self.rfile.read(size)
            if len(chunk) != size or self.rfile.read(2) != b"\r\n":
                raise ValueError("Incomplete chunk")
            body.extend(chunk)

    def do_POST(self):
        is_onebot = self.path.startswith("/onebot/")
        if is_onebot:
            if not hmac.compare_digest(self.path, "/onebot/" + self.gateway.config["qq_key"]):
                return self.send_body({}, 403)
        elif not self.local(mutation=True):
            return self.send_body({}, 403)
        try:
            self.connection.settimeout(5)
            data = self.read_json_body(allow_chunked=is_onebot)
            if not isinstance(data, dict):
                return self.send_body({}, 400)
            if is_onebot:
                asyncio.run_coroutine_threadsafe(self.gateway.enqueue_qq(data), self.gateway.loop).result(35)
                return self.send_body({})
            if self.path == "/api/qq/bind":
                self.gateway.bind_qq(data.get("peer"))
                return self.send_body({"ok": True})
            if self.path == "/api/qq/token":
                return self.send_body({"token": self.gateway.config["napcat_token"]})
            if self.path == "/api/wechat/qr":
                return self.send_body({"image": self.gateway.start_wechat()})
            return self.send_body({}, 404)
        except (ValueError, TypeError, KeyError):
            return self.send_body({"error": "配置或平台响应无效，请检查账号与服务状态。"}, 400)
        except Exception:
            return self.send_body({"error": "平台暂时不可用，请检查登录状态后重试。"}, 502)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--persona", required=True)
    parser.add_argument("--port", type=int, default=8772)
    parser.add_argument("--qq-voice", dest="voice", action="store_true", default=True, help=argparse.SUPPRESS)
    parser.add_argument("--no-voice-replies", dest="voice", action="store_false")
    args = parser.parse_args()
    serve_gateway(args.directory, args.persona, args.port, args.voice, threading.Event())


def start_qq(gateway, repo):
    def docker(*args):
        subprocess.run(["docker", *args], cwd=repo, check=True, timeout=120,
                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))

    docker("desktop", "start", "--timeout", "90")
    if not gateway.stop.is_set():
        docker("compose", "--env-file", str(gateway.directory / "compose.env"),
               "-f", "compose.im.yml", "up", "-d", "--pull", "never", "qq")


def serve_gateway(directory, persona, port, voice, stop, repo=None):
    with RootLease(directory):
        gateway = Gateway(directory, persona, port, qq_voice=voice)
        gateway.prepare_napcat()
        with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
            server.gateway = gateway
            thread = threading.Thread(target=lambda: asyncio.run(gateway.run()), daemon=True)
            thread.start()
            if not gateway.ready.wait(5):
                raise RuntimeError("Transport worker did not start")
            if repo and gateway.config.get("qq"):
                threading.Thread(target=start_qq, args=(gateway, repo), daemon=True).start()
            print(f"http://127.0.0.1:{port}/", flush=True)
            server.timeout = 0.5
            try:
                while not stop.is_set():
                    server.handle_request()
            finally:
                gateway.stop.set()
                thread.join(5)


if __name__ == "__main__":
    main()
