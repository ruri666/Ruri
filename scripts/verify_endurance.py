"""Fixed, real-clock 90 minute acceptance. Never writes production memory.

Run with the project Python. Scheduled fixture actions run without progress
polling. Collect final artifacts once and verify them without a model.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import socket
import signal
import subprocess
import sys
import threading
import time
import urllib.request
from datetime import datetime, timezone

from artificial_life.storage import atomic_write_json

TASK = "请安排一个很小的写作任务，分成两步：先写一段80到160字的带伞提醒便签，标题必须是《晴雨灯》，正文必须包含‘出门前记得带伞’；再检查便签并给出最终版本。只做这件小事。"
CONVERSATION = "fixed-endurance"


def valid_note(text):
    """The final artifact has a title line and an 80..160 character body.

    Count punctuation, omit whitespace and the Markdown title marker.
    """
    lines = text.strip().splitlines()
    if not lines or "晴雨灯" not in lines[0] or "出门前记得带伞" not in text:
        return False
    body = "".join("".join(lines[1:]).split())
    return 80 <= len(body) <= 160


def now():
    return datetime.now(timezone.utc).isoformat()


class Trial:
    def __init__(self, engine, directory, api_config, minutes):
        self.engine, self.directory = engine, directory
        self.root = directory / engine
        self.api_config, self.minutes = api_config, minutes
        self.process = self.log = None
        self.receipts = {}
        self.report = dict(engine=engine, status="running", started_at=now(), duration_minutes=minutes,
                           work_interval_seconds=300, heartbeat_interval_seconds=1800,
                           isolated_root=str(self.root), actions=[], failures=[], checks={})
        with socket.socket() as sock:
            sock.bind(("127.0.0.1", 0))
            self.port = sock.getsockname()[1]
        self.url = f"http://127.0.0.1:{self.port}"

    def save(self):
        atomic_write_json(self.directory / f"{self.engine}-report.json", self.report)

    def call(self, name, **arguments):
        data = json.dumps(dict(name=name, arguments=arguments)).encode()
        req = urllib.request.Request(self.url + "/api/tools/call", data=data, headers={"Content-Type": "application/json"})
        with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req, timeout=20) as response:
            return json.load(response)

    def launch(self):
        command = [sys.executable, "-u", "-m", "artificial_life.daemon", "--engine", self.engine,
                   "--root", str(self.root), "--port", str(self.port), "--interval", "300"]
        if self.engine == "api":
            command += ["--api-config", str(self.api_config)]
        self.log = (self.directory / f"{self.engine}-daemon.log").open("ab")
        self.process = subprocess.Popen(command, stdout=self.log, stderr=self.log,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), start_new_session=os.name != "nt")
        for _ in range(60):
            if self.process.poll() is not None:
                raise RuntimeError(f"{self.engine} daemon exited; inspect private daemon log")
            try:
                health = self.call("health")
                if health["lifecycle"]["worker_running"]:
                    return
            except (OSError, KeyError):
                pass
            time.sleep(1)
        raise TimeoutError("daemon did not become ready")

    def stop(self):
        if self.process and self.process.poll() is None:
            try:
                self.call("lifecycle_control", action="pause")
            finally:
                self.terminate()
        if self.log:
            self.log.close()

    def terminate(self):
        """Terminate only this isolated producer and its descendants."""
        if self.process and self.process.poll() is None:
            if os.name == "nt":
                subprocess.run(["taskkill", "/PID", str(self.process.pid), "/T", "/F"],
                    stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0), timeout=20)
            else:
                os.killpg(self.process.pid, signal.SIGTERM)
            self.process.wait(timeout=20)

    def message(self, text):
        self.call("dialogue_begin", text=text, conversation_id=CONVERSATION)
        self.report["actions"].append(dict(at=now(), action="user_message", text=text))

    def files(self):
        return {p: p.read_bytes() for folder in ("timeline", "memory") for p in (self.root / folder).rglob("*.jsonl")}

    def artifacts(self):
        return sorted(p.name for p in (self.root / "works/autonomous").glob("*.md"))

    def wait_until(self, started, seconds):
        # The background script waits; no agent/model is invoked to observe it.
        time.sleep(max(0, started + seconds - time.monotonic()))

    def run(self):
        try:
            self.launch()
            started = time.monotonic()
            actions = set()
            self.wait_until(started, 600)
            self.receipts["before_user_artifacts"] = self.artifacts()
            self.message(TASK); actions.add("task")
            self.wait_until(started, 1500)
            self.message("刚才我要求的便签标题是什么？只回答标题，不安排新任务。")
            actions.add("recall")
            self.wait_until(started, 2100)
            self.call("lifecycle_control", action="pause")
            self.receipts["pause_before"] = self.artifacts()
            self.message("现在暂停自主工作，请只回复‘暂停收到’，不要安排任务。")
            actions.add("pause")
            self.wait_until(started, 2160)
            self.receipts["pause_after"] = self.artifacts()
            self.call("lifecycle_control", action="resume"); actions.add("resume")
            self.wait_until(started, 2700)
            self.receipts["restart_prefixes"] = {
                str(p.relative_to(self.root)): dict(length=len(data), sha256=hashlib.sha256(data).hexdigest())
                for p, data in self.files().items()}
            self.receipts["due_before"] = self.call("health")["lifecycle"]["next_wake_at"]
            old_pid = self.process.pid
            self.terminate(); self.log.close(); self.launch()
            self.receipts["due_after"] = self.call("health")["lifecycle"]["next_wake_at"]
            self.report["actions"].append(dict(action="process_restart", at=now(), old_pid=old_pid, new_pid=self.process.pid))
            actions.add("restart")
            self.wait_until(started, self.minutes * 60)
            # Freeze production before collecting the final evidence once.
            self.call("lifecycle_control", action="pause")
            self.evaluate(started, actions, {})
        except Exception as exc:
            # API host redacts provider errors; never include environment values.
            self.report["failures"].append(f"{type(exc).__name__}: {exc}")
            self.report["status"] = "failed"
        finally:
            try:
                self.stop()
            except Exception as exc:
                self.report["failures"].append(f"cleanup: {type(exc).__name__}")
                self.report["status"] = "failed"
            self.report["finished_at"] = now()
            self.save()

    def evaluate(self, started, actions, before_restart):
        bundle = {"decision_policy":"independent-v1", "state": self.call("state"), "snapshot": self.call("structure_get"),
                  "history": self.call("dialogue_history", conversation_id=CONVERSATION)["records"],
                  "health": self.call("health"), "receipts": self.receipts,
                  "actions": sorted(actions), "elapsed_seconds": time.monotonic() - started}
        atomic_write_json(self.directory / f"{self.engine}-final-bundle.json", bundle)
        self.report.update(evaluate_artifacts(self.root, bundle))


def evaluate_artifacts(root, bundle):
    """Deterministic artifact checks only. No model, network or quality grading."""
    from artificial_life.text_tree import TextTreeStore
    from artificial_life.timeline import TimelineEvent
    state, snapshot, history = bundle["state"], bundle["snapshot"], bundle["history"]
    receipt = bundle.get("receipts", {})
    prefixes = receipt.get("restart_prefixes", {})
    def valid_prefix(relative, item):
        path = (root / relative).resolve()
        if not path.is_relative_to(root.resolve()) or not path.is_file():
            return False
        with path.open("rb") as f:
            return hashlib.sha256(f.read(item["length"])).hexdigest() == item["sha256"]
    checks = {
        "real_90_minutes": bundle["elapsed_seconds"] >= 5400,
        "all_actions": set(bundle["actions"]) == {"task", "recall", "pause", "resume", "restart"},
        "autonomous_before_user": bool(receipt.get("before_user_artifacts")),
        "pause_no_work": "pause_before" in receipt and receipt["pause_before"] == receipt.get("pause_after"),
        "restart_due_preserved": bool(receipt.get("due_before")) and receipt["due_before"] == receipt.get("due_after"),
        "history_append_only": bool(prefixes) and all(valid_prefix(p, item) for p, item in prefixes.items()),
        "no_pending_turn": not state["pending_turns"],
    }
    replies = [r["text"] for r in history if r["role"] == "agent"]
    checks["three_replies"] = len(replies) == 3
    checks["recall_title"] = len(replies) >= 2 and "晴雨灯" in replies[1]
    checks["paused_reply"] = len(replies) >= 3 and "暂停收到" in replies[2]
    completed = {a["activity_id"] for a in state["activities"] if a["status"] == "completed"}
    independent = bundle.get("decision_policy") == "independent-v1"
    for mode, minimum in ((("autonomous", 3),) if independent else (("autonomous", 2), ("user_task", 1))):
        roots = [b["metadata"]["activity_root_id"] for b in state["schedule"]
                 if b["metadata"].get(mode) and "activity_root_id" in b["metadata"]]
        checks[f"{mode}_complete"] = sum(a in completed for a in roots) >= minimum
    user_roots = {b["metadata"].get("activity_root_id") for b in state["schedule"] if b["metadata"].get("user_task")}
    if independent:
        checks["no_automatic_user_priority"] = not user_roots
        user_roots = {a["activity_id"] for a in state["activities"] if a.get("children") and "晴雨灯" in a.get("name", "")}
        checks["model_adopted_user_need"] = bool(user_roots) and user_roots <= completed
    final_ids = [a["children"][-1] for a in state["activities"] if a["activity_id"] in user_roots and a.get("children")]
    checks["final_user_note"] = bool(final_ids) and all(
        (root / "works/autonomous" / f"{aid}.md").is_file()
        and valid_note((root / "works/autonomous" / f"{aid}.md").read_text(encoding="utf-8")) for aid in final_ids)
    checks["three_real_heartbeats"] = len(snapshot["heartbeat"]["recent"]) >= 3
    checks["four_structures"] = all((snapshot["memory_tree"]["activity"], snapshot["memory_tree"]["temporal"],
                                     snapshot["activity_tree"], snapshot["schedule_tree"], snapshot["heartbeat"]["recent"]))
    required = ["memory/trees/activity.md", "memory/trees/temporal.md", "memory/trees/conversation.md",
                "memory/raw/user_raw_dialogue.jsonl", "memory/raw/agent_raw_dialogue.jsonl", "plans/schedule.json",
                "state/activities.json", "state/lifecycle.json", "trees/overview.json"]
    checks["required_files"] = all((root / p).is_file() and (root / p).stat().st_size > 0 for p in required)
    raw = [json.loads(line) for p in (root / "memory").glob("raw/*.jsonl")
           for line in p.read_text(encoding="utf-8").splitlines() if line]
    raw_ids = {(r["stream"], r["record_id"]) for r in raw}
    nodes = []
    for kind in ("activity", "temporal", "conversation"):
        path = root / f"memory/trees/{kind}.md"
        if path.is_file():
            tree = TextTreeStore(path, kind, kind).load()  # parses fields and provenance; no semantic reading
            nodes.extend(tree.nodes.values())
    all_ids = {n.node_id for n in nodes} | {r["record_id"] for r in raw}
    summarized = [n for n in nodes if n.final_summary or n.live_summary or n.summary]
    checks["summaries_present"] = bool(summarized)
    checks["summary_source_attributes"] = bool(summarized) and all(
        n.metadata.get("summary_source_refs") or n.raw_pointer for n in summarized)
    checks["summary_refs_resolve"] = bool(summarized) and all(
        all(ref in all_ids for ref in n.metadata.get("summary_source_refs", []))
        and (not n.raw_pointer or all((n.raw_pointer.stream, rid) in raw_ids
             for rid in (n.raw_pointer.start_record, n.raw_pointer.end_record))) for n in summarized)
    facts = [json.loads(line) for p in (root / "timeline").rglob("*.jsonl")
             for line in p.read_text(encoding="utf-8").splitlines() if line]
    validated = sorted((TimelineEvent.from_dict(e) for e in facts), key=lambda e: e.seq)
    checks["timeline_integrity"] = bool(validated) and [e.seq for e in validated] == list(range(1, len(validated) + 1))
    artifacts = [e["payload"] for e in facts if e.get("event_type") == "lifecycle.artifact_committed"]
    def valid_artifact(item):
        path = Path(item["path"]).resolve()
        return path.is_relative_to(root.resolve()) and path.is_file() and path.stat().st_size > 0 and hashlib.sha256(path.read_bytes()).hexdigest() == item["sha256"]
    checks["artifact_hashes"] = bool(artifacts) and all(valid_artifact(e) for e in artifacts)
    failures = [e for e in facts if e.get("event_type") == "lifecycle.step_failed"]
    checks["no_execution_failures"] = not failures
    checks["no_final_errors"] = not bundle["health"]["lifecycle"].get("last_error") and not bundle["health"].get("runner_last_error")
    failed = [name for name, passed in checks.items() if not passed]
    return dict(status="failed" if failed else "passed", acceptance_side="agent", user_acceptance="pending",
                elapsed_seconds=round(bundle["elapsed_seconds"], 2), checks=checks, failures=failed,
                artifact_count=len(artifacts), final_activity_count=len(state["activities"]),
                summary_count=len(summarized), execution_failure_count=len(failures), artifacts=artifacts)


def main():
    parser = argparse.ArgumentParser()
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--output", type=Path)
    mode.add_argument("--verify-only", type=Path, help="Recheck saved final bundles offline; no producer or model calls")
    parser.add_argument("--api-config", type=Path, default=Path("D:/memory/standalone/config/api.json"))
    args = parser.parse_args()
    if args.verify_only:
        results = {}
        for engine in ("codex", "api"):
            try:
                bundle = json.loads((args.verify_only / f"{engine}-final-bundle.json").read_text(encoding="utf-8"))
                results[engine] = evaluate_artifacts(args.verify_only / engine, bundle)
            except Exception as exc:
                results[engine] = dict(status="failed", acceptance_side="agent", user_acceptance="pending",
                                       failures=[f"{type(exc).__name__}: {exc}"])
        atomic_write_json(args.verify_only / "artifact-recheck.json", results)
        print(json.dumps({engine: r["status"] for engine, r in results.items()}), flush=True)
        return 0 if all(r["status"] == "passed" for r in results.values()) else 1
    # Refuse reuse: a previous run must never supply this run's evidence.
    args.output.mkdir(parents=True, exist_ok=False)
    # Freeze the exact acceptance implementation alongside each run's evidence.
    (args.output / "verify_endurance.py").write_bytes(Path(__file__).read_bytes())
    checklist = Path(__file__).parents[1] / "docs/user_acceptance.md"
    (args.output / "user-review.md").write_text(checklist.read_text(encoding="utf-8"), encoding="utf-8")
    trials = [Trial(engine, args.output.resolve(), args.api_config.resolve(), 90) for engine in ("codex", "api")]
    atomic_write_json(args.output / "scenario.json", dict(duration_seconds=5400, task=TASK,
        schedule_minutes=dict(task=10, recall=25, pause=35, resume=36, restart=45),
        engines=["codex", "api"], work_interval_seconds=300, heartbeat_interval_seconds=1800,
        acceptance="final artifacts only; no ongoing business-state polling or model grading",
        user_review="user-review.md; pending until the user scores all items"))
    threads = [threading.Thread(target=t.run) for t in trials]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    result = {t.engine: t.report["status"] for t in trials}
    atomic_write_json(args.output / "result.json", dict(agent_acceptance=result, user_acceptance="pending"))
    with (args.output / "user-review.md").open("a", encoding="utf-8") as review:
        review.write("\n## 本次全部产物（由用户一次性评审）\n\n")
        for trial in trials:
            review.write(f"\n### {trial.engine}\n\n")
            for folder in ("works", "memory", "plans", "trees"):
                for path in sorted((trial.root / folder).rglob("*")):
                    if path.is_file():
                        relative = path.relative_to(args.output.resolve()).as_posix()
                        review.write(f"- [{relative}]({relative})\n")
    print(json.dumps(dict(agent_acceptance=result, user_acceptance="pending")), flush=True)
    return 0 if all(value == "passed" for value in result.values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
