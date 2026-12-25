"""Durable queue for independent dialogue transports."""
import asyncio
import hashlib
import json
import sqlite3
from urllib.request import Request, urlopen
from urllib.parse import urlparse
from .speech import MAX_AUDIO


def identity(session, message_id):
    if not session or not message_id:
        raise ValueError("Stable platform session and message ID are required")
    raw = json.dumps([session, str(message_id)], ensure_ascii=False)
    return hashlib.sha256(raw.encode()).hexdigest()


def conversation_for(session):
    return "im-" + hashlib.sha256(session.encode()).hexdigest()[:48]


class Bridge:
    def __init__(self, path, service_url, persona_id):
        parsed = urlparse(service_url)
        if parsed.scheme not in {"http", "https"} or not parsed.hostname or parsed.username or parsed.password:
            raise ValueError("Expected service URL without embedded credentials")
        self.url = service_url.rstrip("/")
        self._persona = persona_id
        self.db = sqlite3.connect(path)
        self.db.row_factory = sqlite3.Row
        self.db.execute("""CREATE TABLE IF NOT EXISTS inbox (
            id TEXT PRIMARY KEY, session TEXT NOT NULL, conversation TEXT NOT NULL,
            persona TEXT NOT NULL, text TEXT NOT NULL, state TEXT NOT NULL,
            turn_id TEXT, reply TEXT, part INTEGER NOT NULL DEFAULT 0)""")
        columns = {row[1] for row in self.db.execute("PRAGMA table_info(inbox)")}
        for column in ("dispatch", "voice_state"):
            if column not in columns:
                self.db.execute(f"ALTER TABLE inbox ADD COLUMN {column} TEXT")
        # Old WeChat web copies have no originating dialogue turn.
        self.db.execute("""UPDATE inbox SET state='cancelled', voice_state=NULL
            WHERE session LIKE 'wechat:%' AND turn_id IS NULL
            AND (state='ready' OR voice_state='queued')""")
        # A crash during a platform send has unknown delivery outcome.
        self.db.execute("UPDATE inbox SET state='uncertain' WHERE state='sending'")
        self.db.execute("UPDATE inbox SET voice_state='uncertain' WHERE voice_state='sending'")
        self.db.commit()

    @property
    def persona(self):
        return self._persona() if callable(self._persona) else self._persona

    def enqueue(self, session, message_id, text, conversation=None):
        key = identity(session, message_id)
        conv = conversation or conversation_for(session)
        old = self.db.execute("SELECT * FROM inbox WHERE id=?", (key,)).fetchone()
        if old:
            legacy_session = session.startswith(("qq:", "wechat:")) and conv == "default" and old["conversation"] == conversation_for(session)
            if (old["text"], old["persona"]) != (text, self.persona) or (old["conversation"] != conv and not legacy_session):
                raise ValueError("Platform message ID was reused with different content or binding")
            return key
        self.db.execute("INSERT INTO inbox(id,session,conversation,persona,text,state,dispatch) VALUES(?,?,?,?,?,'queued',?)",
                        (key, session, conv, self.persona, text, None))
        self.db.commit()
        return key

    def call(self, name, arguments):
        payload = json.dumps({"name": name, "arguments": arguments}, ensure_ascii=False).encode()
        request = Request(self.url + "/api/tools/call", data=payload, headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=10) as response:
            return json.load(response)

    def received(self, session, message_id):
        return self.db.execute("SELECT 1 FROM inbox WHERE id=?", (identity(session, message_id),)).fetchone() is not None

    def voice_request(self, path, data, content_type):
        request = Request(self.url + "/api/voice/" + path, data=data, headers={"Content-Type": content_type})
        with urlopen(request, timeout=110) as response:
            body = response.read(MAX_AUDIO + 1)
        if len(body) > MAX_AUDIO:
            raise ValueError("Voice response is too large")
        return body

    async def synthesize(self, text):
        body = json.dumps({"text": text, "persona_id": self.persona}, ensure_ascii=False).encode()
        return await asyncio.to_thread(self.voice_request, "speech", body, "application/json")

    def update(self, key, **values):
        allowed = {"state", "turn_id", "reply", "part", "dispatch", "voice_state"}
        if not values or not set(values) <= allowed:
            raise ValueError("Invalid outbox update")
        self.db.execute("UPDATE inbox SET " + ",".join(k + "=?" for k in values) + " WHERE id=?",
                        (*values.values(), key))
        self.db.commit()

    async def poll(self, send, allowed_sessions, *, voice_enabled=False):
        rows = self.db.execute("SELECT * FROM inbox WHERE state IN ('queued','pending','ready') ORDER BY CASE state WHEN 'queued' THEN 1 ELSE 0 END, rowid").fetchall()
        for row in rows:
            # Revoked or rebound sessions never receive old queued replies.
            if row["session"] not in allowed_sessions or row["persona"] != self.persona:
                continue
            args = {"conversation_id": row["conversation"], "persona_id": row["persona"]}
            if row["state"] == "queued":
                if row["dispatch"]:
                    if row["dispatch"] == "pending":
                        self.update(row["id"], dispatch=json.dumps({"state": "unconfirmed"}))
                        receipt = {"state": "unconfirmed"}
                    else:
                        receipt = json.loads(row["dispatch"])
                    args["dispatch_receipt"] = {"source_id": row["id"], "state": receipt["state"]}
                    if receipt.get("thread_id"):
                        args["dispatch_receipt"]["thread_id"] = receipt["thread_id"]
                result = await asyncio.to_thread(self.call, "dialogue_receive",
                    {**args, "source_id": row["id"], "text": row["text"]})
                self.update(row["id"], turn_id=result["turn_id"], state="pending")
            elif row["state"] == "pending":
                result = await asyncio.to_thread(self.call, "dialogue_status", {**args, "turn_id": row["turn_id"]})
            else:
                result = {"status": "committed", "reply": row["reply"]}
            if result["status"] == "cancelled":
                self.update(row["id"], state="cancelled")
            elif result["status"] == "committed":
                reply = result["reply"]
                self.update(row["id"], state="ready", reply=reply)
                chunks = [reply[i:i+1500] for i in range(0, len(reply), 1500)]
                for part in range(row["part"], len(chunks)):
                    self.update(row["id"], state="sending")
                    try:
                        sent = await send(row["session"], chunks[part])
                        if sent is False:
                            raise RuntimeError("Platform unavailable")
                    except BaseException:
                        self.update(row["id"], state="uncertain")
                        raise
                    self.update(row["id"], state="ready", part=part+1)
                voice = "queued" if voice_enabled else None
                self.update(row["id"], state="sent", voice_state=voice)
            elif result["status"] == "pending":
                # Preserve the core's single pending dialogue turn contract;
                # other IM input waits durably here, without preempting it.
                return

    async def poll_voice(self, synthesize, send_voice, allowed_sessions):
        rows = self.db.execute("SELECT * FROM inbox WHERE voice_state='queued' ORDER BY rowid").fetchall()
        for row in rows:
            session, key = row["session"], row["id"]
            if session not in allowed_sessions() or row["persona"] != self.persona:
                continue
            try:
                audio = await synthesize(row["reply"])
            except (OSError, ValueError):
                self.update(key, voice_state="failed")
                continue
            self.update(key, voice_state="sending")
            try:
                sent = await send_voice(session, audio)
            except BaseException:
                self.update(key, voice_state="uncertain")
                raise
            self.update(key, voice_state="sent" if sent else "unavailable")

    def close(self):
        self.db.close()
