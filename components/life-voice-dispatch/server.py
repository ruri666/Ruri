"""Loopback task dispatch and local speech adapter for Artificial Life."""

import time
from datetime import datetime
import argparse
import hmac
import http.client
import json
import re
import secrets
import sqlite3
import threading
from contextlib import closing, contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import hashlib
from codex_worker import execute, projects, Rejected


SOURCE = re.compile(r"[a-f0-9]{64}")
MAX_WAV = 8 * 1024 * 1024


def resource_id(cwd, value):
    value = value.strip().casefold()
    if value.startswith("file:"):
        return "file:" + str((Path(cwd) / value[5:]).resolve()).casefold()
    return value


class Dispatch:
    def __init__(self, directory, config):
        self.database = directory / "dispatch.sqlite3"
        self.config = config
        self.ready = threading.Event()
        self.stop = threading.Event()
        with self.db() as db:
            db.execute(
                """CREATE TABLE IF NOT EXISTS tasks (
                source_id TEXT PRIMARY KEY, prompt TEXT NOT NULL, cwd TEXT NOT NULL,
                model TEXT NOT NULL, state TEXT NOT NULL, thread_id TEXT, turn_id TEXT,
                detail TEXT, updated_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)"""
            )
            if "meta" not in {r["name"] for r in db.execute("pragma table_info(tasks)")}:
                db.execute("ALTER TABLE tasks ADD COLUMN meta TEXT DEFAULT '{}'")
            db.execute(
                "CREATE TABLE IF NOT EXISTS events (id INTEGER PRIMARY KEY, source TEXT, stamp TEXT DEFAULT CURRENT_TIMESTAMP, data TEXT)"
            )
            db.execute(
                """UPDATE tasks SET state='uncertain', detail='service_restarted',
                updated_at=CURRENT_TIMESTAMP WHERE state IN ('opening','running')"""
            )

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.database)) as db, db:
            db.row_factory = sqlite3.Row
            yield db

    def public(self, row):
        keys = ("source_id", "state", "thread_id", "turn_id", "model", "detail", "updated_at")
        result = {key: row[key] for key in keys}
        meta = json.loads(row["meta"])
        result.update(
            project_id=meta.get("project_id"), project_name=meta.get("project_name", Path(row["cwd"]).name)
        )
        if row["thread_id"]:
            result["chat_url"] = "codex://threads/" + row["thread_id"]
        return result

    def get(self, source_id):
        with self.db() as db:
            row = db.execute("SELECT * FROM tasks WHERE source_id=?", (source_id,)).fetchone()
        return self.public(row) if row else None

    def info(self, row):
        return {
            "owner": "legacy",
            "title": row["prompt"][:100],
            "input": row["prompt"],
            "resources": [],
            **json.loads(row["meta"]),
        }

    def destination(self, data):
        project_id = data.get("project_id")
        name = data.get("project_name", "").strip()
        if not name and not project_id:
            raise ValueError("project required")
        catalog = projects(self.config, data["owner"])
        if project_id:
            matches = [p for p in catalog if p["id"] == project_id]
        else:
            matches = [p for p in catalog if p["name"].casefold() == name.casefold()]
        if len(matches) == 1:
            return matches[0]
        if matches or project_id:
            raise ValueError("ambiguous or missing project")
        token = hashlib.sha256((data["owner"] + "/" + name.casefold()).encode()).hexdigest()
        slug = re.sub(r"[^\w.-]+", "-", name)[:60].strip(".-") or "project"
        cwd = self.database.parent / "projects" / (slug + "-" + token[:8])
        cwd.mkdir(parents=True, exist_ok=True)
        created = projects(
            self.config,
            data["owner"],
            dict(
                name=name,
                metadata={"lifeOwner": data["owner"]},
                roots=[{"path": str(cwd.resolve())}],
                idempotencyKey=token,
            ),
        )
        return dict(id=created["id"], name=created["name"], cwd=created["roots"][0]["path"])

    def manage(self, data):
        owner, op = data["owner"], data["op"]
        key = data.get("key")
        if op == "catalog":
            return {"projects": projects(self.config, data["owner"])}
        end = None
        if op in ("new", "resume", "steer") and data.get("until"):
            end = datetime.fromisoformat(data["until"])
            if not end.tzinfo or end.timestamp() <= time.time():
                raise ValueError("invalid deadline")
        destination = None
        if op == "new" and SOURCE.fullmatch(key) and data["text"].strip() and not self.get(key):
            destination = self.destination(data)
        with self.db() as db:
            if op not in ("list", "get"):
                db.execute("BEGIN IMMEDIATE")
            if op == "list":
                rows = db.execute(
                    "SELECT * FROM tasks WHERE json_extract(meta,'$.owner')=? ORDER BY updated_at DESC",
                    (owner,),
                )
                return {
                    "cwd": self.config["cwd"],
                    "tasks": [
                        {
                            **self.public(r),
                            "cwd": r["cwd"],
                            "original": r["prompt"][:1500],
                            **{
                                k: v
                                for k, v in self.info(r).items()
                                if k not in ("schema", "input", "control")
                            },
                        }
                        for r in rows
                        if not data.get("keys") or r["source_id"] in data["keys"]
                    ],
                }
            if not SOURCE.fullmatch(key):
                raise ValueError("invalid key")
            row = db.execute("SELECT * FROM tasks WHERE source_id=?", (key,)).fetchone()
            cwd = row["cwd"] if row else destination["cwd"] if destination else self.config["cwd"]
            if "resources" in data:
                data["resources"] = sorted({resource_id(cwd, r) for r in data["resources"] if r.strip()})
            if op == "new" and not row:
                prompt = data["text"].strip()
                if not prompt:
                    raise ValueError("empty")
                meta = dict(
                    owner=owner,
                    project_id=destination["id"],
                    project_name=destination["name"],
                    title=data["title"],
                    resources=data.get("resources", []),
                    input=prompt,
                )
                db.execute(
                    "INSERT INTO tasks(source_id,prompt,cwd,model,state) VALUES(?,?,?,?,'queued')",
                    (key, prompt, cwd, ""),
                )
                state = "queued"
            else:
                if not row:
                    raise ValueError("unknown")
                meta, state = self.info(row), row["state"]
                if op == "bind" and meta["owner"] == "legacy":
                    meta["owner"] = owner
                if meta["owner"] != owner:
                    raise ValueError("wrong owner")
                if op == "get":
                    return {
                        **self.public(row),
                        **{k: v for k, v in meta.items() if k not in ("schema", "input")},
                    }
                if op == "new":
                    if row["prompt"] != data["text"].strip():
                        raise ValueError("conflicting request")
                    return self.public(row)
                active = state in ("opening", "running")
                if op in ("paused", "cancelled", "ended") and state in (
                    "opening",
                    "running",
                    "queued",
                    "paused",
                    "completed",
                    "blocked",
                    "failed",
                    "interrupted",
                    "expired",
                ):
                    if active:
                        meta["control"] = [op, ""]
                    else:
                        state = op
                elif op == "steer" and state == "queued" and data["text"].strip():
                    meta["input"] += "\n" + data["text"]
                    meta["resources"] = sorted(set(meta["resources"] + data.get("resources", [])))
                elif op == "steer" and active and data["text"].strip() and not meta.get("control"):
                    if set(data.get("resources", [])) - set(meta["resources"]):
                        raise ValueError("pause before changing resources")
                    meta["control"] = [op, data["text"]]
                elif op in ("resume", "steer") and state in (
                    "paused",
                    "completed",
                    "interrupted",
                    "failed",
                    "expired",
                    "blocked",
                ):
                    state = "queued"
                    meta["input"] = data.get("text") or "继续上次未完成的要求。"
                    if meta.get("deadline", float("inf")) <= time.time():
                        meta.pop("deadline")
                        meta["continuous"] = False
                    if "resources" in data:
                        meta["resources"] = sorted(set(meta["resources"] + data["resources"]))
                elif op != "bind":
                    raise ValueError("invalid transition")
            if end:
                meta.update(deadline=end.timestamp(), continuous=data.get("continuous", False))
            if data.get("continuous") and not meta.get("deadline"):
                raise ValueError("deadline required")
            if data.get("source"):
                meta["source"] = data["source"]
            if data.get("schema"):
                meta["schema"] = data["schema"]
            self.save(db, key, state, meta, {"op": op, "text": data.get("text", "")})
        self.ready.set()
        return self.get(key)

    def save(self, db, key, state, meta, event):
        seq = db.execute("INSERT INTO events(source,data) VALUES(?,?)", (key, json.dumps(event))).lastrowid
        meta["seq"] = seq
        db.execute(
            "UPDATE tasks SET state=?,meta=?,updated_at=CURRENT_TIMESTAMP WHERE source_id=?",
            (state, json.dumps(meta), key),
        )

    def update(self, source_id, state=None, **fields):
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            event = fields.copy()
            row = db.execute("SELECT * FROM tasks WHERE source_id=?", (source_id,)).fetchone()
            meta = self.info(row)
            db.execute(
                """UPDATE tasks SET thread_id=coalesce(?,thread_id),turn_id=coalesce(?,turn_id),
                       detail=coalesce(?,detail) WHERE source_id=?""",
                (*[fields.pop(k, None) for k in ("thread_id", "turn_id", "detail")], source_id),
            )
            if "files" in fields:
                fields["files"] = sorted(set(meta.get("files", []) + fields["files"]))
            meta.update(fields)
            if state == "running":
                meta["turns"] = meta.get("turns", 0) + 1
            if state == "completed" and meta.get("result", "").startswith("[BLOCKED]"):
                meta["blocker"] = meta["result"]
            if state and state != "running":
                pending = meta.pop("control", None)
                if pending and pending[0] == "steer":
                    meta["blocker"] = "追加未确认：" + pending[1]
                elif pending and state == "completed":
                    state = pending[0]
                if state == "completed" and time.time() >= meta.get("deadline", float("inf")):
                    state = "expired"
                if state == "completed" and meta.get("blocker"):
                    state = "blocked"
                if state == "completed" and meta.get("continuous") and not meta.get("blocker"):
                    state = "queued"
                    meta.update(
                        input="在原授权和截止时间内继续迭代，验证新增改进并报告。", after=time.time() + 5
                    )
            self.save(db, source_id, state or row["state"], meta, dict(state=state, **event))
        self.ready.set()

    def run_task(self, task):
        key = task["source_id"]

        def control():
            with self.db() as db:
                row = db.execute("SELECT state,meta FROM tasks WHERE source_id=?", (key,)).fetchone()
                meta = json.loads(row["meta"])
                if time.time() >= meta.get("deadline", float("inf")):
                    return "expired", ""
                if self.stop.is_set():
                    return "paused", ""
                if meta.get("control"):
                    db.execute("BEGIN IMMEDIATE")
                    row = db.execute("SELECT state,meta FROM tasks WHERE source_id=?", (key,)).fetchone()
                    meta = json.loads(row["meta"])
                    action = meta.pop("control")
                    self.save(db, key, row["state"], meta, {"control": action})
                    return action
                return None, ""

        try:
            execute(task, self.config, lambda state=None, **kw: self.update(key, state, **kw), control)
        except Exception as exc:
            self.update(key, "uncertain", detail=type(exc).__name__)

    def work(self):
        with self.db() as db:
            interrupted = db.execute(
                "SELECT * FROM tasks WHERE state='uncertain' AND thread_id IS NOT NULL AND turn_id IS NOT NULL"
            ).fetchall()
        for row in interrupted:
            threading.Thread(target=self.run_task, args=(row,), daemon=True).start()
        while not self.stop.is_set():
            with self.db() as db:
                db.execute("BEGIN IMMEDIATE")
                busy = set()
                for row in db.execute("SELECT * FROM tasks WHERE state IN ('opening','running','uncertain')"):
                    busy.update(self.info(row)["resources"])
                for row in db.execute(
                    "SELECT * FROM tasks WHERE state IN ('queued','paused') ORDER BY updated_at,rowid"
                ).fetchall():
                    key, meta = row["source_id"], self.info(row)
                    if time.time() >= meta.get("deadline", float("inf")):
                        self.save(db, key, "expired", meta, {"state": "expired"})
                        continue
                    if (
                        row["state"] == "paused"
                        or meta.get("after", 0) > time.time()
                        or busy.intersection(meta["resources"])
                    ):
                        continue
                    busy.update(meta["resources"])
                    for field in ("progress", "current", "blocker", "plan", "accepted"):
                        meta.pop(field, None)
                    if "result" in meta:
                        meta["previous"] = meta.pop("result")
                    db.execute("UPDATE tasks SET turn_id=NULL,detail=NULL WHERE source_id=?", (key,))
                    self.save(db, key, "opening", meta, {"state": "opening"})
                    threading.Thread(
                        target=self.run_task, args=({**dict(row), "meta": json.dumps(meta)},), daemon=True
                    ).start()
            self.ready.wait(0.5)
            self.ready.clear()


def synthesize(config, text):
    parsed = urlsplit(config["url"])
    if (
        parsed.scheme != "http"
        or parsed.netloc != f"127.0.0.1:{parsed.port}"
        or parsed.query
        or parsed.fragment
    ):
        raise ValueError("TTS must be a loopback HTTP endpoint")
    credentials = json.loads(Path(config["credentials_file"]).read_text(encoding="utf-8-sig"))
    body = json.dumps(
        {"input": text, "model": config["model"], "voice": config["voice"], "response_format": "wav"},
        ensure_ascii=False,
    ).encode()
    with closing(http.client.HTTPConnection("127.0.0.1", parsed.port, timeout=50)) as connection:
        connection.request(
            "POST",
            parsed.path,
            body,
            {"Content-Type": "application/json", "Authorization": "Bearer " + credentials["token"]},
        )
        response = connection.getresponse()
        if response.status != 200:
            raise OSError("Local synthesis failed")
        data = response.read(MAX_WAV + 1)
    if not 44 < len(data) <= MAX_WAV or data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise OSError("Unusable WAV from synthesizer")
    return data


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def reply(self, status, value):
        data = value if isinstance(value, bytes) else json.dumps(value, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "audio/wav" if isinstance(value, bytes) else "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def authorized(self):
        return hmac.compare_digest(self.headers.get("Authorization", "").encode(), self.server.auth)

    def do_GET(self):
        if not self.authorized():
            return self.reply(401, {})
        if self.path == "/health":
            return self.reply(200, {"worker": self.server.worker.is_alive(), "tts": bool(self.server.tts)})
        source = self.path.removeprefix("/v1/dispatch/")
        if SOURCE.fullmatch(source) and self.path.startswith("/v1/dispatch/"):
            status = self.server.dispatch.get(source)
            if status is not None:
                return self.reply(200, status)
        self.reply(404, {})

    def do_POST(self):
        if not self.authorized():
            return self.reply(401, {})
        self.connection.settimeout(5)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 8000000:
                raise ValueError("request too large or empty")
            data = json.loads(self.rfile.read(size))
            if not isinstance(data, dict):
                raise ValueError("expected object")
            if self.path == "/v1/tasks":
                return self.reply(200, self.server.dispatch.manage(data))
            if self.path == "/v1/speech" and self.server.tts:
                value = data.get("text")
                if not isinstance(value, str) or not value.strip() or len(value) > 2000:
                    raise ValueError("invalid speech text")
                try:
                    audio = synthesize(self.server.tts, value)
                except (OSError, ValueError, KeyError, http.client.HTTPException):
                    return self.reply(502, {"error": "speech_unavailable"})
                return self.reply(200, audio)
        except (ValueError, OSError, KeyError, TypeError, Rejected):
            return self.reply(400, {"error": "invalid_request"})
        self.reply(404, {})


def serve(directory, config, port):
    auth = (directory / "token").read_text(encoding="ascii").strip()
    if len(auth) < 32:
        raise ValueError("invalid sidecar token")
    with closing(sqlite3.connect(directory / "worker-lock.sqlite3", timeout=0)) as lease:
        lease.execute("BEGIN EXCLUSIVE")
        with ThreadingHTTPServer(("127.0.0.1", port), Handler) as server:
            dispatch = Dispatch(directory, config)
            server.auth = ("Bearer " + auth).encode()
            server.dispatch = dispatch
            server.tts = config.get("tts")
            server.worker = threading.Thread(target=dispatch.work, daemon=True)
            server.worker.start()
            print(f"Voice dispatch listening on 127.0.0.1:{server.server_port}", flush=True)
            try:
                server.serve_forever()
            finally:
                dispatch.stop.set()
                dispatch.ready.set()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path.home() / ".artificial-life" / "voice-dispatch")
    commands = parser.add_subparsers(dest="action", required=True)
    init = commands.add_parser("init")
    init.add_argument("--cwd", type=Path, required=True)
    run = commands.add_parser("serve")
    run.add_argument("--port", type=int, default=8773)
    status = commands.add_parser("status")
    status.add_argument("source_id", nargs="?")
    args = parser.parse_args()
    config_path = args.directory / "settings.json"
    if args.action == "init":
        if not args.cwd.is_dir():
            parser.error("provide an existing workspace")
        args.directory.mkdir(parents=True, exist_ok=True)
        with config_path.open("x", encoding="utf-8") as output:
            json.dump({"cwd": str(args.cwd.resolve())}, output, ensure_ascii=False, indent=2)
        with (args.directory / "token").open("x", encoding="ascii") as output:
            output.write(secrets.token_urlsafe(32))
        print(f"Created local settings in {args.directory}")
    elif args.action == "serve":
        serve(args.directory, json.loads(config_path.read_text(encoding="utf-8-sig")), args.port)
    else:
        with closing(
            sqlite3.connect((args.directory / "dispatch.sqlite3").resolve().as_uri() + "?mode=ro", uri=True)
        ) as db:
            db.row_factory = sqlite3.Row
            columns = "source_id,state,thread_id,turn_id,model,detail,updated_at"
            if args.source_id:
                rows = db.execute(f"SELECT {columns} FROM tasks WHERE source_id=?", (args.source_id,))
            else:
                rows = db.execute(f"SELECT {columns} FROM tasks ORDER BY rowid DESC LIMIT 20")
            print(json.dumps([dict(row) for row in rows], ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
