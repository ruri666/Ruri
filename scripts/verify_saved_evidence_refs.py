"""Recheck captured outcome references on an isolated copy; never rerun a model."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

from artificial_life.lifecycle import Lifecycle
from artificial_life.persistent_agent import PersistentLifeAgent
from artificial_life.plugin import HarnessProvider, PluginService
from artificial_life.storage import atomic_write_json, read_json


def hashes(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob("*") if p.is_file()}


class NoExecutionHost:
    name = "offline-reference-verifier"
    def run(self, *args):
        raise AssertionError("This verification must never call a model")


def verify(source, destination):
    if destination.exists():
        raise FileExistsError("Preserve old evidence; use a new directory")
    before = hashes(source)
    final = read_json(source/"final.json", {})
    original = Path(final["root"])
    copied = destination/"isolated-root"
    copied.mkdir(parents=True)
    for folder in ("memory", "plans", "timeline", "works", "config", "state"):
        if (original/folder).exists():
            shutil.copytree(original/folder, copied/folder)
    for name in ("manifest.json", "persona.json"):
        shutil.copy2(original/name, copied/name)
    agent = PersistentLifeAgent(copied, provider=HarnessProvider())
    life = Lifecycle(PluginService(agent), NoExecutionHost())
    cases = []
    for run in sorted((original/"runtime/executions").iterdir()):
        if not (run/"result.json").exists():
            continue
        request, result = read_json(run/"request.json", {}), read_json(run/"result.json", {})
        outcome = result.get("outcome", {})
        refs = outcome.get("evidence_refs", [])
        if not refs or all(r in request.get("available_evidence_refs", []) for r in refs):
            continue
        try:
            life._validate_outcome(outcome, request)
            cases.append({"run":run.name, "accepted":True, "kind":outcome["kind"], "references":refs})
        except Exception as exc:
            cases.append({"run":run.name, "accepted":False, "error":str(exc), "references":refs})
    events = [json.loads(line) for p in (original/"timeline").rglob("*.jsonl")
              for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
    failures = [e for e in events if e["event_type"] == "lifecycle.step_failed"]
    artifacts = [e for e in events if e["event_type"] == "lifecycle.artifact_committed"]
    report = {"agent_acceptance":"passed" if len(cases)==19 and all(c["accepted"] for c in cases) and hashes(source)==before else "failed",
        "scope":"Offline validation of captured references only; original three-hour run remains failed",
        "original_files_unchanged":hashes(source)==before, "real_model_calls":0, "user_acceptance":"pending",
        "cases":cases, "captured_case_count":len(cases), "accepted_count":sum(c["accepted"] for c in cases),
        "first_execution_failure_at":min(e["occurred_at"] for e in failures),
        "last_artifact_commit_at":max(e["occurred_at"] for e in artifacts),
        "original_verification":read_json(source/"verification.json", {})["agent_acceptance"]}
    atomic_write_json(destination/"verification.json", report)
    return report


if __name__ == "__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("source",type=Path)
    parser.add_argument("destination",type=Path)
    args=parser.parse_args()
    result=verify(args.source.resolve(),args.destination.resolve())
    print(json.dumps({k:v for k,v in result.items() if k!="cases"},ensure_ascii=False,indent=2))
