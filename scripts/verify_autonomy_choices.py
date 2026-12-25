"""Offline mechanical acceptance. Fixture choices are not model-interest evidence."""
import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from artificial_life import PersistentLifeAgent, TestClock
from artificial_life.lifecycle import Lifecycle
from artificial_life.personas import resolve_workspace
from artificial_life.plugin import HarnessProvider, PluginService
from artificial_life.storage import atomic_write_json, read_json


class FixtureHost:
    name = "deterministic-fixture-no-model"

    def __init__(self):
        self.work = 0

    def run(self, request, cancel):
        if request["kind"] == "plan":
            return {"name": "自主选择夹具", "goal": "只检查持久化", "steps": ["动作甲", "动作乙"]}
        self.work += 1
        return {"body": f"固定夹具成果 {self.work}", "discoveries": [] if self.work != 1 else [
            {"name": "可选分支", "goal": "另一种自主选择夹具", "steps": ["任意独立活动"]}]}


def produce(destination):
    if destination.exists():
        raise FileExistsError("Preserve previous evidence; use a new destination")
    clock = TestClock(datetime(2026, 10, 28, tzinfo=timezone.utc))
    snapshots = {}
    for key, definition in [("alpha", "仅属于甲的用户指定身份"), ("beta", "仅属于乙的用户指定身份")]:
        root = resolve_workspace(destination, key, definition)
        agent = PersistentLifeAgent.initialize(root, clock=clock, provider=HarnessProvider())
        service = PluginService(agent)
        life = Lifecycle(service, FixtureHost(), mode="continuous")
        life.tick(); life.tick(); life.tick(); life.tick()
        # Capture only after all fixture actions. The verifier reads these files.
        snapshots[key] = {"root": str(root.resolve()), "context": service.context_get(),
                          "activities": [a.activity_id for a in agent.activities.all()]}
    atomic_write_json(destination / "final.json", snapshots)


def verify(destination):
    final = read_json(destination / "final.json", {})
    checks = {}
    identities = []
    for key in ("alpha", "beta"):
        root = (destination / "personas" / key).resolve()
        profile = read_json(root / "persona.json", {})
        state = read_json(root / "state/lifecycle.json", {})
        events = [json.loads(line) for p in (root / "timeline").rglob("*.jsonl")
                  for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        commits = [e["payload"] for e in events if e["event_type"] == "lifecycle.artifact_committed"]
        branches = [e["payload"] for e in events if e["event_type"] == "lifecycle.plan_committed" and "discovery_source" in e["payload"]]
        core = final[key]["context"]["base"]["core_memory"]
        checks[key + ":identity"] = core["Identity"] == core["Persona"] == profile["definition"]
        identities.append(core["Identity"])
        checks[key + ":continuous"] = state["mode"] == "continuous" and len(commits) == 3
        checks[key + ":hashes"] = bool(commits) and all(
            Path(c["path"]).is_relative_to(root) and Path(c["path"]).stat().st_size > 0 and
            hashlib.sha256(Path(c["path"]).read_bytes()).hexdigest() == c["sha256"] for c in commits)
        checks[key + ":optional_branch"] = len(branches) == 1 and len(final[key]["activities"]) == 5
        checks[key + ":source"] = len(branches) == 1 and any(
            c["activity_id"] == branches[0]["discovery_source"]["activity_id"] and
            c["path"] == branches[0]["discovery_source"]["path"] and
            c["sha256"] == branches[0]["discovery_source"]["sha256"] for c in commits)
        schedules = list((root / "plans").glob("*"))
        checks[key + ":schedule"] = any("discovery_source" in p.read_text(encoding="utf-8") for p in schedules if p.is_file())
    checks["isolated_identity"] = len(set(identities)) == 2
    report = {"status": "passed" if all(checks.values()) else "failed", "checks": checks,
              "real_model_calls": 0, "user_acceptance": "pending"}
    atomic_write_json(destination / "verification.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("destination", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    if not args.verify_only:
        produce(args.destination)
    report = verify(args.destination)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    raise SystemExit(0 if report["status"] == "passed" else 1)
