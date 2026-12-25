"""Independent dialogue execution channel; never schedules or interrupts activities."""
from __future__ import annotations

import threading
from datetime import datetime

from .host import Interrupted
from .models import iso
from .storage import atomic_write_json, read_json


class DialogueWorker:
    def __init__(self, service, host, retry=60):
        self.service, self.agent, self.host = service, service.agent, host
        self.path = self.agent.root / "state/dialogue-worker.json"
        self.state = read_json(self.path, {"phase": "waiting"})
        self.cancel, self.stop_event, self.notice = threading.Event(), threading.Event(), threading.Event()
        self.execution_lock = threading.Lock()
        self.thread = None
        self.retry = retry

    def status(self):
        return {**self.state, "worker_running": bool(self.thread and self.thread.is_alive())}

    def save(self, **values):
        self.state.update(values)
        atomic_write_json(self.path, self.state)

    def notify(self):
        self.notice.set()

    def start(self):
        if self.thread and self.thread.is_alive():
            return
        with self.agent.lock:
            self._close_unconfirmed_turn()
        self.stop_event.clear(); self.cancel.clear(); self.notice.set()
        self.save(phase="waiting", active_turn=None)
        self.thread = threading.Thread(target=self.run, name="artificial-life-dialogue", daemon=True)
        self.thread.start()

    def stop(self):
        self.stop_event.set(); self.cancel.set(); self.notice.set()
        if self.thread:
            self.thread.join(15)

    def _close_unconfirmed_turn(self):
        turn_id = self.state.get("active_turn")
        if getattr(self.host, "native_execution", False) and turn_id:
            # Native tools may have acted before a reply was committed.
            self.service.dialogue_cancel(turn_id)
            return True
        return False

    def tick(self):
        # Prevent duplicate replies if an explicit fixture pulse and the worker
        # happen concurrently. This mutex is independent of autonomous execution.
        if not self.execution_lock.acquire(blocking=False):
            return
        try:
            with self.agent.lock:
                pending = [turn for turn in self.service.state()["pending_turns"]
                           if turn.get("execution_owner", "service") == "service"]
                if not pending or self.stop_event.is_set() or not self.state.get("enabled", True):
                    return
                turn = pending[0]
                _, persisted = self.service._read_turn(turn["turn_id"])
                if "reply_after" in persisted and self.agent.clock.now() < datetime.fromisoformat(persisted["reply_after"]):
                    return
                self.cancel.clear()
                ids = persisted.get("web_messages", [turn["user_record_id"]])
                records = {r.record_id: r for r in self.agent.raw.user.query(start_record=ids[0], end_record=ids[-1])}
                message = "\n".join(records[rid].text for rid in ids)
                request = {"kind": "reply", "message": message, "conversation_id": turn["conversation_id"], "source_id": ids[-1],
                           "context": self.service.context_get("user", turn["conversation_id"], query=message)}
                from .codex_tasks import task_instructions
                if not persisted.get("dispatch_receipt") and (commands := task_instructions(records[rid].text for rid in ids)):
                    request["task_instructions"] = commands
                if getattr(self.host, "models", None) is not None and "C" not in self.host.models:
                    request["preference_source"] = f"raw:user:{ids[-1]}"
                if receipt := persisted.get("dispatch_receipt"):
                    request["task_dispatch"] = {
                        "receipt": receipt,
                        "instruction": "用人设语气简短回复，适合朗读。外置入口已处理分发，不要再次执行。"
                        "queued/opening 表示已接单等待或正在开会话，running 表示 Codex 已开工，"
                        "completed 仅表示 Codex 回合结束，成果见工作会话。"
                        "failed/interrupted 表示处理失败或中断，uncertain/unconfirmed 表示结果未确认，"
                        "needs_task 时请用户补充具体事项。只依据此回执说明状态。",
                    }
                self.save(phase="replying", active_turn=turn["turn_id"], last_error=None)
            from .continuity import snapshot
            if not getattr(self.host, "native_execution", False):
                snapshot(self.agent.root, request, turn["turn_id"])
            result = self.host.run(request, self.cancel)
            with self.agent.lock:
                if self.cancel.is_set():
                    raise Interrupted("Dialogue cancelled before commit")
                _, persisted = self.service._read_turn(turn["turn_id"])
                if persisted["status"] != "pending":
                    self.save(phase="waiting", active_turn=None)
                    return  # externally cancelled/committed; never overwrite it
                reply = result.get("reply", "").strip()
                if not reply:
                    raise ValueError("Empty host reply")
                self.service.dialogue_commit(turn["turn_id"], reply)
                if "preference_source" in request and (preferences := result.get("memory_preferences")):
                    from .user_preferences import review_preferences
                    # Proposals are hypotheses; the existing writer preserves provenance and deduplicates them.
                    try:
                        if not isinstance(preferences, list) or len(preferences) > 3:
                            raise ValueError("Expected at most three preference hypotheses")
                        entries = [{"text": value, "sources": [f"raw:user:{rid}" for rid in ids], "status": "inferred"}
                                   for value in preferences]
                        preview = review_preferences(self.agent, entries)
                        if preview["additions"]:
                            review_preferences(self.agent, entries, preview["review"])
                    except (OSError, ValueError) as exc:
                        self.agent._append_dialogue_fact("dialogue.memory_update_failed", self.agent.clock.now(),
                            {"conversation_id": turn["conversation_id"], "turn_id": turn["turn_id"], "error": type(exc).__name__})
                # Any old-host steps are suggestions only, never executable plans.
                self.save(phase="waiting", active_turn=None, last_error=None, last_commit_at=iso(self.agent.clock.now()))
            try:
                self.service.structure_get()
            except Exception:
                pass
            with self.agent.lock:
                rem = [t for t in self.service.state()["pending_turns"] if t.get("execution_owner", "service") == "service"]
            if rem:
                self.notify()
        finally:
            self.execution_lock.release()

    def run(self):
        while not self.stop_event.is_set():
            self.notice.wait(1.0); self.notice.clear()
            if self.stop_event.is_set():
                break
            try:
                self.tick()
            except Interrupted:
                with self.agent.lock:
                    self._close_unconfirmed_turn()
                    self.save(phase="waiting" if self.state.get("enabled", True) else "paused", active_turn=None)
            except Exception as exc:
                with self.agent.lock:
                    closed = self._close_unconfirmed_turn()
                    self.save(phase="waiting" if closed else "retrying",
                              active_turn=None, last_error=f"{type(exc).__name__}: {exc}")
                if closed:
                    self.notice.set()
                    continue
                if not self.stop_event.wait(self.retry):
                    self.notice.set()
        with self.agent.lock:
            self.save(phase="stopped")
