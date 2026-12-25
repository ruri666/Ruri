"""Execute one dispatched task in one native, persistent Codex chat."""

import json
import queue
import subprocess
import threading
from contextlib import suppress
from pathlib import Path
from time import monotonic


class Rejected(RuntimeError):
    """The server explicitly rejected a request."""


class AppServer:
    def __init__(self, command, cwd, observe):
        self.observe = observe
        self.command = command
        self.cwd = cwd
        self.messages = queue.Queue(maxsize=256)
        self.next_id = 0

    def __enter__(self):
        self.process = subprocess.Popen(
            self.command,
            cwd=self.cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            encoding="utf-8",
            errors="replace",
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self.stopping = threading.Event()
        self.reader = threading.Thread(target=self.read, daemon=True)
        self.reader.start()
        return self

    def __exit__(self, *_):
        self.stopping.set()
        with suppress(BrokenPipeError):
            self.process.stdin.close()
        try:
            self.process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()
        self.reader.join(timeout=5)
        self.process.stdout.close()

    def read(self):
        try:
            for line in self.process.stdout:
                message = json.loads(line)
                if self.stopping.is_set():
                    return
                if "id" in message or message.get("method") in {
                    "turn/completed",
                    "turn/plan/updated",
                    "item/started",
                    "item/completed",
                    "error",
                    "thread/status/changed",
                }:
                    self.messages.put(message, timeout=5)
        finally:
            if not self.stopping.is_set():
                try:
                    self.messages.put(None, timeout=5)
                except queue.Full:
                    pass

    def send(self, message):
        self.process.stdin.write(json.dumps(message, ensure_ascii=False) + "\n")
        self.process.stdin.flush()

    def receive(self, deadline):
        while True:
            try:
                message = self.messages.get(timeout=max(0, deadline - monotonic()))
            except queue.Empty:
                raise TimeoutError("Codex response timeout") from None
            if message is None:
                raise ConnectionError("Codex app-server disconnected")
            if "method" in message:
                self.observe(message)
            if "id" in message and "method" in message:
                # No remote approvals or user-input responses are impersonated.
                self.send(
                    {
                        "id": message["id"],
                        "error": {
                            "code": -32601,
                            "message": "Continue in Codex to respond to interactive requests",
                        },
                    }
                )
                continue
            return message

    def rpc(self, method, params):
        self.next_id += 1
        self.send({"id": self.next_id, "method": method, "params": params})
        deadline = monotonic() + 45
        completed = []
        while True:
            message = self.receive(deadline)
            if message.get("method") == "turn/completed":
                completed.append(message["params"])
            if message.get("id") == self.next_id:
                if "error" in message:
                    raise Rejected(method)
                return message["result"], completed


def initialize(app):
    app.rpc(
        "initialize",
        {
            "clientInfo": {"name": "life_dispatch", "version": "1.0"},
            "capabilities": {"experimentalApi": True},
        },
    )
    app.send({"method": "initialized"})


def projects(config, owner, create=None):
    command = [config.get("codex", "codex"), "app-server", *config.get("app_server_args", [])]
    with AppServer(command, Path(config["cwd"]), lambda message: None) as app:
        initialize(app)
        if create:
            return app.rpc("project/create", create)[0]["project"]
        rows, cursor = [], None
        while True:
            page = app.rpc("project/list", {"cursor": cursor})[0]
            for project in page["data"]:
                scope = project.get("metadata", {}).get("lifeOwner")
                if scope != owner and (scope or owner.startswith("life/")):
                    continue
                if project["roots"]:
                    rows.append(dict(id=project["id"], name=project["name"], cwd=project["roots"][0]["path"]))
            cursor = page["nextCursor"]
            if not cursor:
                return rows


def execute(task, config, update, control):
    cwd = Path(task["cwd"])
    meta = json.loads(task["meta"])
    command = [config.get("codex", "codex"), "app-server", *config.get("app_server_args", [])]
    thread_id = task["thread_id"]

    def observe(message):
        method, params = message["method"], message.get("params", {})
        if params.get("threadId") != thread_id:
            return
        item = params.get("item", {})
        if "id" in message or method == "error":
            if not params.get("willRetry"):
                update(blocker=params.get("error", {}).get("message", method))
        elif method == "turn/plan/updated":
            update(plan=params["plan"])
        elif method.startswith("item/"):
            kind = item["type"]
            if kind == "agentMessage" and method == "item/completed":
                update(**{"result" if item.get("phase") != "commentary" else "progress": item["text"]})
            elif (
                kind == "commandExecution"
                and method == "item/completed"
                and item.get("exitCode") not in (0, None)
            ):
                update(current="命令退出 " + str(item["exitCode"]))
            elif kind == "fileChange":
                update(files=[c["path"] for c in item["changes"]])
            elif kind not in {"agentMessage", "reasoning", "userMessage"}:
                update(current=kind + " " + item.get("tool", "") + " " + item.get("status", method))

    stopping = None
    stage = "connecting"
    try:
        with AppServer(command, cwd, observe) as app:
            initialize(app)
            if task["state"] == "uncertain":
                result, _ = app.rpc("thread/read", {"threadId": thread_id, "includeTurns": True})
                turn = next((t for t in result["thread"]["turns"] if t["id"] == task["turn_id"]), None)
                if not turn or turn["status"] not in ("completed", "failed", "interrupted"):
                    return
                for item in turn["items"]:
                    observe({"method": "item/completed", "params": {"threadId": thread_id, "item": item}})
                return update(turn["status"], detail="thread/read: " + turn["status"])
            options = {"cwd": str(cwd), "sandbox": "workspace-write", "approvalPolicy": "never"}
            if thread_id:
                app.rpc("thread/resume", dict(options, threadId=thread_id))
            else:
                result, _ = app.rpc(
                    "thread/start", dict(options, ephemeral=False, projectId=meta.get("project_id"))
                )
                thread_id = result["thread"]["id"]
                update(thread_id=thread_id)
                with suppress(Rejected):
                    app.rpc(
                        "thread/name/set",
                        {
                            "threadId": thread_id,
                            "name": meta["owner"].split("/")[0] + " · " + meta["title"][:48],
                        },
                    )

            def inputs(text):
                return [{"type": "text", "text": text, "text_elements": []}]

            action, text = control()
            if action and action != "steer":
                return update(action)
            guidance = (
                "按依赖顺序自主执行并验证，复杂任务用计划工具更新阶段，遇到阻塞说明原因，最后列出真实成果路径、未完成项和偏差。"
                "只使用获准的资源，未获设备使用权不得操作图形界面或手机。设备和软件："
                + str([r for r in meta["resources"] if not r.startswith("file:")])
            )
            if not meta.get("schema"):
                guidance += "若无法执行，最终回答以 [BLOCKED] 开头。当前目录是本会话 cwd。文件锁仅用于排队。"
            params = {"threadId": thread_id, "input": inputs(guidance + "\n" + meta["input"] + "\n" + text)}
            if meta.get("schema"):
                params["outputSchema"] = meta["schema"]
            stage = "starting"
            result, completed = app.rpc("turn/start", params)
            turn = result["turn"]["id"]
            stage = "running"
            update("running", turn_id=turn)
            stopping = None
            while True:
                if completed:
                    event = completed.pop(0)
                    if event["threadId"] != thread_id or event["turn"]["id"] != turn:
                        continue
                    status = event["turn"]["status"]
                    return update(
                        stopping or status, detail=(event["turn"].get("error") or {}).get("message", status)
                    )
                if not stopping:
                    action, text = control()
                    if action == "steer":
                        try:
                            _, completed = app.rpc(
                                "turn/steer",
                                {"threadId": thread_id, "expectedTurnId": turn, "input": inputs(text)},
                            )
                            update(accepted=text)
                        except Rejected:
                            update(blocker="追加未获确认：" + text)
                            raise
                        continue
                    if action:
                        stopping = action
                        _, completed = app.rpc("turn/interrupt", {"threadId": thread_id, "turnId": turn})
                        continue
                try:
                    message = app.receive(monotonic() + 0.25)
                except TimeoutError:
                    continue
                if message.get("method") == "turn/completed":
                    completed.append(message["params"])
    except (OSError, ValueError, Rejected) as exc:
        if task["state"] == "uncertain":
            return
        update(
            (
                "failed"
                if stage == "connecting" or isinstance(exc, Rejected) and stage == "starting"
                else "uncertain"
            ),
            detail=str(exc),
        )
