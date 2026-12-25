"""Local Web UI for the Persistent Life Agent with Persona Management.

The adapter exposes read-only state/timeline views, multi-persona lifecycle management,
and grouped deliverables.
"""

from __future__ import annotations

import argparse
import base64
import json
import re
from dataclasses import dataclass
from datetime import timedelta
from hashlib import sha256
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, cast
from urllib.parse import parse_qs, quote, urlparse

from .plugin import PluginService, TOOLS, load_agent
from .lease import RootLease
from .persistent_agent import PersistentLifeAgent
from .personas import PersonaManager, legacy_work, work_article
from .runner import HeartbeatRunner, RunnerConfig
from .speech import LocalSpeech, speech_segments
from .storage import atomic_write_json, atomic_write_text, read_json
from .memory_review import TOPICS, memory_path, rollout
from .exploration import settings


MAX_REQUEST_BYTES = 512 * 1024
MEMORY_FILES = {
    "core/user.md": "用户核心记忆",
    "core/self.md": "角色核心记忆",
    "trees/conversation.md": "对话记忆",
    "trees/activity.md": "活动记忆",
    "trees/temporal.md": "时间记忆",
    "metadata/core_before_migration.md": "迁移前的核心记忆",
}


@dataclass(frozen=True)
class WebUIConfig:
    """Network and conversation defaults for the local UI."""

    host: str = "127.0.0.1"
    port: int = 8765
    conversation_id: str = "default"
    title: str = "Persistent Life Agent"
    auto_heartbeat: bool = True
    runner_poll_interval_seconds: float = 1.0
    heartbeat_interval_minutes: int = 30

    def __post_init__(self) -> None:
        if not self.host:
            raise ValueError("Web UI host cannot be empty")
        if not 0 <= self.port <= 65535:
            raise ValueError("Web UI port must be between 0 and 65535")
        if not self.conversation_id.strip():
            raise ValueError("conversation_id cannot be empty")
        if self.runner_poll_interval_seconds <= 0:
            raise ValueError("runner_poll_interval_seconds must be positive")
        if self.heartbeat_interval_minutes <= 0:
            raise ValueError("heartbeat_interval_minutes must be positive")


class AgentWebUIServer(ThreadingHTTPServer):
    """Threaded local server with one serialized canonical Agent writer."""

    allow_reuse_address = True
    daemon_threads = True

    def __init__(self, address: tuple[str, int], agent: PersistentLifeAgent | PluginService, config: WebUIConfig,
                 persona_manager: PersonaManager | None = None, lifecycle: Any = None, host: Any = None) -> None:
        super().__init__(address, AgentWebUIHandler)
        self.tools = agent if isinstance(agent, PluginService) else PluginService(agent)
        self.agent = self.tools.agent
        self.config = config
        self.agent_lock = self.agent.lock
        self.runner: HeartbeatRunner | None = None
        self.persona_manager = persona_manager
        self.lifecycle = lifecycle
        self.host = host
        self.configure_models = None
        self.model_options = None
        self.preferences_url = ""
        self.speech = LocalSpeech()

    def start_runner(self) -> None:
        if not self.config.auto_heartbeat or self.runner is not None:
            return
        self.runner = self.tools.runner
        self.runner.config = RunnerConfig(self.config.runner_poll_interval_seconds)
        self.runner.start()

    def shutdown(self) -> None:
        if self.runner is not None:
            self.runner.stop()
            self.runner = None
        super().shutdown()

    def switch_persona(self, persona_id: str) -> str:
        if not self.persona_manager:
            raise ValueError("PersonaManager not configured")
        with self.agent_lock:
            if self.runner:
                self.runner.stop()
                self.runner = None
            if self.lifecycle:
                self.lifecycle.stop()
            workspace = self.persona_manager.get_workspace(persona_id)
            new_agent = load_agent(workspace, harness=True)
            self.agent = new_agent
            self.tools.agent = new_agent
            self.agent_lock = new_agent.lock
            self.tools.runner = HeartbeatRunner(new_agent)
            if self.host:
                self.host.root = workspace.resolve()
                self.host.folder = self.host.root / "runtime/host-jobs"
                self.host.folder.mkdir(parents=True, exist_ok=True)
                self.host.pending.clear()
            if self.lifecycle:
                from .lifecycle import Lifecycle
                mode = self.lifecycle.state.get("mode", "continuous")
                self.lifecycle = Lifecycle(self.tools, self.host, interval=self.lifecycle.interval, mode=mode)
                self.tools.lifecycle = self.lifecycle
                if self.configure_models:
                    self.tools.lifecycle_control("pause")
                    self.tools.dialogue_control("resume")
                self.lifecycle.start()
            self.start_runner()
            self.persona_manager.set_active_persona_id(persona_id)
            return persona_id

    def update_core_persona(self, persona_id: str, definition: str, name: str | None = None) -> dict[str, Any]:
        if not self.persona_manager:
            raise ValueError("PersonaManager not configured")
        profile = self.persona_manager.update_persona(persona_id, definition, name)
        if persona_id == self.persona_manager.get_active_persona_id():
            with self.agent_lock:
                from dataclasses import replace
                self.agent.runtime.config = replace(self.agent.runtime.config, persona=definition)
        return profile

    def reset_persona(self, persona_id: str, new_definition: str | None = None, new_name: str | None = None) -> dict[str, Any]:
        if not self.persona_manager:
            raise ValueError("PersonaManager not configured")
        is_active = persona_id == self.persona_manager.get_active_persona_id()
        if is_active:
            if self.runner:
                self.runner.stop()
                self.runner = None
            if self.lifecycle:
                self.lifecycle.stop()
        profile = self.persona_manager.reset_persona(persona_id, new_definition, new_name)
        if is_active:
            workspace = self.persona_manager.get_workspace(persona_id)
            new_agent = load_agent(workspace, harness=True)
            self.agent = new_agent
            self.tools.agent = new_agent
            self.agent_lock = new_agent.lock
            self.tools.runner = HeartbeatRunner(new_agent)
            if self.host:
                self.host.root = workspace.resolve()
                self.host.folder = self.host.root / "runtime/host-jobs"
                self.host.folder.mkdir(parents=True, exist_ok=True)
                self.host.pending.clear()
            if self.lifecycle:
                from .lifecycle import Lifecycle
                mode = self.lifecycle.state.get("mode", "continuous")
                self.lifecycle = Lifecycle(self.tools, self.host, interval=self.lifecycle.interval, mode=mode)
                self.tools.lifecycle = self.lifecycle
                if self.configure_models:
                    self.tools.lifecycle_control("pause")
                    self.tools.dialogue_control("resume")
                self.lifecycle.start()
            self.start_runner()
        return profile

    def delete_persona(self, persona_id: str) -> str:
        if not self.persona_manager:
            raise ValueError("PersonaManager not configured")
        is_active = persona_id == self.persona_manager.get_active_persona_id()
        if is_active:
            remaining = [p for p in self.persona_manager.list_personas() if p["id"] != persona_id]
            if not remaining:
                raise ValueError("至少需要保留一个人格，无法删除唯一个人格")
            self.switch_persona(remaining[0]["id"])
        self.persona_manager.delete_persona(persona_id)
        return self.persona_manager.get_active_persona_id()


class AgentWebUIHandler(BaseHTTPRequestHandler):
    """HTTP routes for the browser client."""

    server_version = "ArtificialLifeWebUI/2.0"

    @property
    def app_server(self) -> AgentWebUIServer:
        return cast(AgentWebUIServer, self.server)

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler API
        parsed = urlparse(self.path)
        if parsed.path == "/":
            page = WEB_UI_HTML.replace("__TITLE__", self.app_server.config.title)
            page = page.replace("__LIFE_CONTROLS__", "" if self.app_server.configure_models else "hidden")
            self._send_html(page.replace("__PREFERENCES_URL__", self.app_server.preferences_url))
            return
        if parsed.path == "/api/models" and self.app_server.model_options:
            self._send_json(self.app_server.model_options())
            return
        if parsed.path == "/api/personas":
            if not self.app_server.persona_manager:
                self._send_json({"active": "default", "personas": []})
                return
            self._send_json({
                "active": self.app_server.persona_manager.get_active_persona_id(),
                "personas": self.app_server.persona_manager.list_personas()
            })
            return
        if parsed.path == "/api/works":
            if not self.app_server.persona_manager:
                self._send_json({"total_count": 0, "days": []})
                return
            active_id = self.app_server.persona_manager.get_active_persona_id()
            self._send_json(self.app_server.persona_manager.get_works_by_date(active_id))
            return
        if parsed.path == "/api/work-preview":
            query = parse_qs(parsed.query)
            rel_path = query.get("path", [""])[0].strip()
            if not rel_path:
                self._send_json({"error": "path required"}, status=HTTPStatus.BAD_REQUEST)
                return
            workspace = self.app_server.agent.root
            target = (workspace / rel_path).resolve()
            if not target.is_relative_to(workspace / "works") or not target.is_file():
                self._send_json({"error": "file not found"}, status=HTTPStatus.NOT_FOUND)
                return
            source = legacy_work(target, workspace)
            content = source.read_text(encoding="utf-8-sig", errors="replace")
            title = ""
            for line in content.splitlines():
                line = line.strip()
                if line and not line.startswith("<!--"):
                    title = re.sub(r"^[#*>\-\s]+", "", line).strip()
                    break
            self._send_json({
                "name": source.name,
                "title": title or source.stem,
                "path": rel_path,
                "content": work_article(content) if source != target else content,
                "size": source.stat().st_size
            })
            return
        if parsed.path == "/api/tools":
            self._send_json({"tools": [{"name": name, **definition} for name, definition in TOOLS.items()]})
            return
        if parsed.path == "/api/work-file":
            query = parse_qs(parsed.query)
            rel_path = query.get("path", [""])[0].strip()
            workspace = self.app_server.agent.root
            target = (workspace / rel_path).resolve() if rel_path else None
            if target and target.is_relative_to(workspace / "works") and target.is_file():
                target = legacy_work(target, workspace)
                content = target.read_bytes()
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", f"attachment; filename*=UTF-8''{quote(target.name)}")
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            try:
                file = self.app_server.tools.call("work_file", {
                    "path": rel_path,
                    "conversation_id": query.get("conversation_id", [self.app_server.config.conversation_id])[0]})
                content = file["content"].encode("utf-8")
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "application/octet-stream")
                self.send_header("Content-Disposition", 'attachment; filename="' + file["name"] + '"')
                self.send_header("Content-Length", str(len(content)))
                self.end_headers()
                self.wfile.write(content)
                return
            except Exception:
                self._send_json({"error": "work_file_unavailable"}, status=HTTPStatus.NOT_FOUND)
                return
        if parsed.path == "/api/health":
            self._send_json(self._health())
            return
        if parsed.path == "/api/state":
            self._send_json(self._state())
            return
        if parsed.path == "/api/structures":
            self._send_json(self.app_server.tools.call("structure_get"))
            return
        if parsed.path == "/api/work":
            query = parse_qs(parsed.query)
            self._send_json(self.app_server.tools.call("work_list", {
                "conversation_id": query.get("conversation_id", [self.app_server.config.conversation_id])[0]}))
            return
        if parsed.path == "/api/dialogue":
            query = parse_qs(parsed.query)
            conversation_id = query.get("conversation_id", [self.app_server.config.conversation_id])[0]
            limit = _bounded_int(query.get("limit", ["100"])[0], 1, 200)
            self._send_json(self._dialogue(conversation_id, limit, query.get("before", [None])[0]))
            return
        if parsed.path == "/api/timeline":
            query = parse_qs(parsed.query)
            limit = _bounded_int(query.get("limit", ["50"])[0], 1, 200)
            self._send_json(self._timeline(limit))
            return
        self._send_json({"error": "not_found", "path": parsed.path}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler API
        parsed = urlparse(self.path)
        if parsed.path == "/api/voice/speech":
            self._voice()
            return
        try:
            body = self._read_json()
            if parsed.path == "/api/personas/dialogue-context":
                if (self.client_address[0] != "127.0.0.1" or self.headers.get_content_type() != "application/json"
                        or self.headers.get("Host") not in {f"127.0.0.1:{self.server.server_port}", f"localhost:{self.server.server_port}"}):
                    raise ValueError("请从本机对话页面查看上下文")
                from .continuity import inspect_context
                with self.app_server.agent_lock:
                    agent = self.app_server.agent
                    if body.get("persona_id") != agent.root.name:
                        raise ValueError("当前角色已变更，请重新打开")
                    result = inspect_context(agent.root, body.get("tokens"))
                self._send_json(result)
                return
            if parsed.path == "/api/personas/open-memory":
                if self.client_address[0] != "127.0.0.1" or self.headers.get_content_type() != "application/json":
                    raise ValueError("请从本机对话页面打开记忆目录")
                with self.app_server.agent_lock:
                    result = self._memory_file(body)
                self._send_json(result)
                return
            if parsed.path == "/api/models" and self.app_server.configure_models:
                if self.headers.get_content_type() != "application/json" or self.headers.get("Host") != f"127.0.0.1:{self.server.server_port}":
                    raise ValueError("请从本机对话页面提交")
                self.app_server.configure_models(body)
                self._send_json({"ok": True})
                return
            memory_call = parsed.path == "/api/tools/call" and body.get("name") in ("user_preferences", "user_preferences_get", "context_get")
            if self.app_server.configure_models and not self.app_server.lifecycle and not memory_call:
                self._send_json({"error": "请先保存模型设置"}, status=HTTPStatus.CONFLICT)
                return
            if parsed.path == "/api/personas/select":
                active = self.app_server.switch_persona(body.get("persona_id"))
                self._send_json({"ok": True, "active": active})
                return
            if parsed.path == "/api/personas/create":
                with self.app_server.agent_lock:
                    created = self.app_server.persona_manager.create_persona(
                        body.get("persona_id", ""), body.get("name", ""),
                        body.get("definition", ""), body.get("memory_from", "")
                    )
                self.app_server.switch_persona(created["id"])
                self._send_json({"ok": True, "persona": created, "active": created["id"]})
                return
            if parsed.path == "/api/personas/update":
                updated = self.app_server.update_core_persona(
                    body.get("persona_id", ""),
                    body.get("definition", ""),
                    body.get("name")
                )
                self._send_json({"ok": True, "persona": updated})
                return
            if parsed.path == "/api/personas/reset":
                reset = self.app_server.reset_persona(
                    body.get("persona_id", ""),
                    body.get("definition"),
                    body.get("name")
                )
                self._send_json({"ok": True, "persona": reset})
                return
            if parsed.path == "/api/personas/delete":
                if not body.get("persona_id") or body.get("confirm_delete") != body["persona_id"]:
                    raise ValueError("请确认永久删除该角色及全部记忆")
                active = self.app_server.delete_persona(body.get("persona_id", ""))
                self._send_json({"ok": True, "active": active})
                return
            if parsed.path == "/api/tools/call":
                self._send_json(self.app_server.tools.call(body.get("name"), body.get("arguments")))
                return
            if parsed.path == "/api/message":
                self._send_json(self._message(body), status=HTTPStatus.CREATED)
                return
            if parsed.path == "/api/message/stream":
                self._stream_message(body)
                return
            if parsed.path == "/api/heartbeat":
                self._send_json(self._heartbeat(body))
                return
            self._send_json({"error": "not_found", "path": parsed.path}, status=HTTPStatus.NOT_FOUND)
        except ValueError as exc:
            self._send_json({"error": "bad_request", "message": str(exc)}, status=HTTPStatus.BAD_REQUEST)
        except Exception as exc:  # pragma: no cover
            self._send_json({"error": "internal_error", "message": str(exc)}, status=HTTPStatus.INTERNAL_SERVER_ERROR)

    def log_message(self, format: str, *args: Any) -> None:
        return

    def _memory_file(self, body):
        agent = self.app_server.agent
        if body.get("persona_id") != agent.root.name:
            raise ValueError("当前角色已变更，请刷新页面后重试")
        folder = agent.memory_root
        files = {**TOPICS, "dialogue": "对话原文", "life": "自主生活"}
        files.update({name: label for name, label in MEMORY_FILES.items()
                      if (folder / name).is_file() and not (folder / name).is_symlink()})
        if "file" not in body:
            return {"files": files}
        name = body["file"]
        if not isinstance(name, str) or name not in files:
            raise ValueError("记忆文件不存在")
        editable = name in TOPICS or name in ("core/self.md", "core/user.md")
        if not editable and "content" in body:
            raise ValueError("此文件只读")
        if name in ("dialogue", "life"):
            return {"content": rollout(agent, name), "editable": False}
        if name in TOPICS:
            path = memory_path(agent.root, settings(agent.root)["conversation_id"])
            state = read_json(path, {})
            group = state.setdefault("entries", {}).setdefault(name, {})
            content = "\n\n".join(f"## {key}\n{item['text']}" for key, item in group.items())
            sources = {key: item["refs"] for key, item in group.items()}
        else:
            path = folder / name
            content = path.read_text(encoding="utf-8")
            sources = {}
        revision = sha256(str(path).encode() + (path.read_bytes() if path.exists() else b"")).hexdigest()
        if "content" in body:
            if body.get("revision") != revision:
                raise ValueError("文件已更新，请复制你的修改并重新打开文件")
            updated = body["content"]
            if name in TOPICS:
                sections = {}
                now = agent.clock.now().astimezone().isoformat()
                for block in re.split(r"(?m)(?=^## )", updated.strip()):
                    if not block:
                        continue
                    title, _, text = block.partition("\n")
                    key = title.removeprefix("## ").strip()
                    if not title.startswith("## ") or not key or not text.strip() or key in sections:
                        raise ValueError("每条记忆使用独立的 ## 标题，下一行填写正文")
                    item = group.get(key)
                    sections[key] = item if item and item["text"] == text.strip() else {
                        "text": text.strip(), "refs": ["manual:" + now], "updated": now}
                state["entries"][name] = sections
                atomic_write_json(path, state)
            else:
                atomic_write_text(path, updated)
            return self._memory_file({"persona_id": agent.root.name, "file": name})
        return {"content": content, "editable": editable, "revision": revision, "sources": sources}

    def _health(self):
        return self.app_server.tools.call("health")

    def _voice(self):
        origin = self.headers.get("Origin")
        if origin and origin not in {f"http://{self.headers.get('Host')}", f"https://{self.headers.get('Host')}"}:
            self._send_json({"error": "请从本机对话页面使用语音"}, status=HTTPStatus.FORBIDDEN)
            return
        streaming = False
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("需要 JSON 格式的朗读请求")
            body = self._read_json()
            manager = self.app_server.persona_manager
            active = manager.get_active_persona_id() if manager else "default"
            if manager and body.get("persona_id") not in (None, active):
                raise ValueError("当前人设已切换")
            segments = list(speech_segments(_required_text(body, "text", max_length=10000)))
            if not segments:
                raise ValueError("这条消息没有可朗读的文字")
            if body.get("stream") is not True:
                spoken = " ".join(segments)
                if len(spoken) > 600:
                    spoken = spoken[:600].rstrip() + "。其余内容请看文字消息。"
                audio = self.app_server.speech.synthesize(spoken)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "audio/wav")
                self.send_header("Content-Length", str(len(audio)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(audio)
                return
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", "application/x-ndjson")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Connection", "close")
            self.end_headers()
            self.close_connection = streaming = True
            for segment in segments:
                if manager and manager.get_active_persona_id() != active:
                    raise ValueError("当前人设已切换")
                audio = self.app_server.speech.synthesize(segment)
                self._voice_line({"audio": base64.b64encode(audio).decode("ascii")})
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return
        except (OSError, ValueError, RuntimeError) as exc:
            message = str(exc) if isinstance(exc, ValueError) else "Genie-TTS 暂不可用，请检查本机服务"
            if streaming:
                try:
                    self._voice_line({"error": message})
                except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
                    return
            else:
                status = HTTPStatus.BAD_REQUEST if isinstance(exc, ValueError) else HTTPStatus.SERVICE_UNAVAILABLE
                self._send_json({"error": message}, status=status)

    def _voice_line(self, value):
        self.wfile.write(json.dumps(value, ensure_ascii=False).encode("utf-8") + b"\n")
        self.wfile.flush()

    def _state(self):
        return self.app_server.tools.call("state")

    def _dialogue(self, conversation_id, limit, before=None):
        return self.app_server.tools.call("dialogue_history", {"conversation_id": conversation_id, "limit": limit, **({"before": before} if before else {})})

    def _timeline(self, limit):
        return self.app_server.tools.call("timeline", {"limit": limit})

    def _message(self, body):
        return self.app_server.tools.call("dialogue_reply", {
            "text": _required_text(body, "text", max_length=10000),
            "origin": "web",
            "conversation_id": body.get("conversation_id") or self.app_server.config.conversation_id})

    def _stream_message(self, body):
        from contextlib import closing
        from itertools import chain
        text = _required_text(body, "text", max_length=10000)
        conversation_id = body.get("conversation_id") or self.app_server.config.conversation_id
        try:
            with closing(self.app_server.tools.stream(text, conversation_id, origin="web",
                                                      web_batch=body.get("batch") is True)) as stream:
                first = next(stream)
                self.send_response(HTTPStatus.OK)
                self.send_header("Content-Type", "text/event-stream; charset=utf-8")
                self.send_header("Cache-Control", "no-cache, no-store")
                self.send_header("Connection", "close")
                self.end_headers()
                self.close_connection = True
                for event in chain((first,), stream):
                    self.wfile.write(event.to_sse())
                    self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            return

    def _heartbeat(self, body):
        return self.app_server.tools.call("heartbeat", body)

    def _read_json(self) -> dict[str, Any]:
        length_text = self.headers.get("Content-Length")
        if length_text is None:
            raise ValueError("Content-Length is required")
        try:
            length = int(length_text)
        except ValueError as exc:
            raise ValueError("invalid Content-Length") from exc
        if length < 0 or length > MAX_REQUEST_BYTES:
            raise ValueError(f"request body exceeds {MAX_REQUEST_BYTES} bytes")
        raw = self.rfile.read(length)
        try:
            value = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("request body must be UTF-8 JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("request body must be a JSON object")
        return value

    def _send_html(self, html: str) -> None:
        payload = html.encode("utf-8")
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, value: dict[str, Any], *, status: HTTPStatus = HTTPStatus.OK) -> None:
        payload = json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)


def create_server(agent: PersistentLifeAgent | PluginService, config: WebUIConfig | None = None,
                  persona_manager: PersonaManager | None = None, lifecycle: Any = None, host: Any = None) -> AgentWebUIServer:
    config = config or WebUIConfig()
    return AgentWebUIServer((config.host, config.port), agent, config, persona_manager=persona_manager, lifecycle=lifecycle, host=host)


def serve(agent: PersistentLifeAgent, config: WebUIConfig | None = None, persona_manager: PersonaManager | None = None) -> None:
    server = create_server(agent, config, persona_manager=persona_manager)
    print(f"Persistent Life Agent Web UI: http://{server.server_address[0]}:{server.server_address[1]}")
    server.start_runner()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        if server.runner is not None:
            server.runner.stop()
        server.server_close()


def load_or_initialize(root: Path, *, heartbeat_interval: timedelta | None = None) -> PersistentLifeAgent:
    return load_agent(root, heartbeat_interval=heartbeat_interval)


def main(argv: list[str] | None = None) -> None:
    from .personas import persona_arguments, resolve_workspace
    parser = argparse.ArgumentParser(description="Run the local Persistent Life Agent Web UI")
    persona_arguments(parser)
    parser.add_argument("--root", type=Path, default=Path("var/web_agent"))
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8765)
    parser.add_argument("--conversation-id", default="default")
    parser.add_argument("--heartbeat-minutes", type=int, default=30)
    parser.add_argument("--harness", action="store_true", help="Record input for the harness; never call a nested LLM")
    args = parser.parse_args(argv)

    mgr = PersonaManager(args.root)
    workspace = resolve_workspace(args.root, args.persona_id, args.persona)
    mgr.set_active_persona_id(workspace.name)

    with RootLease(args.root):
        agent = load_agent(workspace, harness=args.harness, heartbeat_interval=timedelta(minutes=args.heartbeat_minutes))
        serve(agent, WebUIConfig(args.host, args.port, args.conversation_id, heartbeat_interval_minutes=args.heartbeat_minutes), persona_manager=mgr)


def _required_text(body: dict[str, Any], key: str, *, max_length: int) -> str:
    value = body.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{key} must be a non-empty string")
    if len(value) > max_length:
        raise ValueError(f"{key} exceeds {max_length} characters")
    return value.strip()


def _bounded_int(value: str, minimum: int, maximum: int) -> int:
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError("invalid integer query parameter") from exc
    return max(minimum, min(maximum, parsed))


WEB_UI_HTML = (Path(__file__).parent / 'assets' / 'webui.html').read_text(encoding='utf-8')


if __name__ == "__main__":
    main()
