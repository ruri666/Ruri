"""Fixed read-only acceptance of final service-mode fixture artifacts; no LLM grading."""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def evaluate(root):
    root = root.resolve()
    checks = {}
    mode = read(root / "config/exploration.json")
    owner = mode["conversation_id"]
    checks["service_mode_persisted"] = mode["mode"] == "user_service"
    raw = [json.loads(line) for path in (root / "memory").glob("raw/*.jsonl")
           for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    scoped = {f"raw:{r['stream']}:{r['record_id']}" for r in raw if r.get("conversation_id") == owner}
    events = [json.loads(line) for path in (root / "timeline").rglob("*.jsonl")
              for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    artifacts = [e for e in events if e["event_type"] == "lifecycle.artifact_committed"]
    checks["committed_work_exists"] = bool(artifacts)
    files = []
    for event in artifacts:
        payload = event["payload"]
        name = payload["activity_id"]
        intent = payload.get("user_service", {})
        refs = intent.get("verified_source_refs", [])
        checks[f"{name}:owner_and_sources"] = intent.get("conversation_id") == owner and bool(refs) and set(refs).issubset(scoped)
        checks[f"{name}:benefit_not_auto_accepted"] = intent.get("benefit_verified") is False
        path = Path(payload["path"])
        checks[f"{name}:artifact_hash"] = path.is_relative_to(root / "works/autonomous") and path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == payload["sha256"]
        checks[f"{name}:deliverable_exists"] = bool(payload.get("deliverables"))
        for file in payload.get("deliverables", []):
            path = (root / file["path"]).resolve()
            checks[f"{name}:{file['name']}:hash"] = path.is_relative_to(root / "works/autonomous") and path.is_file() and bool(path.stat().st_size) and hashlib.sha256(path.read_bytes()).hexdigest() == file["sha256"]
            checks[f"{name}:{file['name']}:not_auto_executed"] = file.get("execution_verified") is False
            files.append(file)
    requests = [read(p) for p in sorted((root / "runtime/fixture-host").glob("*.json"))]
    plans = [r for r in requests if r.get("kind") == "plan"]
    replies = [r for r in requests if r.get("kind") == "reply"]
    checks["plan_without_current_command"] = bool(plans) and all("message" not in p and "user_request" not in p for p in plans)
    checks["historical_evidence_in_planning"] = bool(plans) and all(p["context"]["base"].get("user_service", {}).get("source_refs") for p in plans)
    checks["results_in_dialogue_context"] = bool(replies) and bool(replies[-1]["context"]["base"].get("shared_user_work"))
    checks["user_acceptance_pending"] = read(root / "fixture.json").get("user_acceptance") == "pending"
    return {"passed": all(checks.values()), "checks": checks, "files": files, "user_acceptance": "pending",
            "real_model": False, "quality_claims": [], "manifest": {
                str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Preserve earlier reports")
    result = evaluate(args.root)
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"passed": result["passed"], "checks": len(result["checks"]), "user_acceptance": "pending"}))
    raise SystemExit(0 if result["passed"] else 1)
