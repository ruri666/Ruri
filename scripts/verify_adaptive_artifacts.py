"""Read-only deterministic verification of final persisted execution artifacts."""
import argparse
import hashlib
import json
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def verify(root):
    root = root.resolve()
    origin = Path(read(root / "snapshot.json")["original_root"]) if (root / "snapshot.json").exists() else root
    checks = []
    def check(name, condition, **details):
        checks.append({"name": name, "passed": bool(condition), **details})
    sessions = sorted((root / "runtime/adaptive").glob("*"))
    check("adaptive_sessions_present", bool(sessions), count=len(sessions))
    for folder in sessions:
        requests = sorted(folder.glob("*-request.json"))
        responses = sorted(folder.glob("*-response.json"))
        tools = sorted(folder.glob("*-tool.json"))
        check(f"session:{folder.name}:bounded", 1 <= len(requests) <= 7 and len(tools) <= 6)
        check(f"session:{folder.name}:final_status", (folder / "completion.json").is_file() or (folder / "error.json").is_file())
        if (folder / "completion.json").is_file():
            check(f"session:{folder.name}:responses", len(responses) == len(requests) == len(tools)+1)
            check(f"session:{folder.name}:final_without_tools", bool(responses) and not read(responses[-1]).get("tool_calls", []))
        for path in tools:
            doc = read(path)
            check(f"tool:{folder.name}/{path.name}:status", doc.get("status") in {"ok", "error"})
            if doc.get("evidence_ref"):
                receipt = (root / doc["receipt"]).resolve()
                check(f"tool:{folder.name}/{path.name}:receipt", receipt.is_relative_to(root / "works/plugin-activities") and receipt.is_file())
                if receipt.is_file():
                    stored = read(receipt)
                    check(f"tool:{folder.name}/{path.name}:result", stored.get("result") == doc.get("result") and stored.get("result_sha256") == doc.get("result_sha256"))
    receipts = sorted((root / "works/plugin-activities").glob("*/调用回执.json"))
    for path in receipts:
        doc = read(path)
        raw = path.parent / "插件原始结果.json"
        check(f"receipt:{path.parent.name}:hash", raw.is_file() and hashlib.sha256(raw.read_bytes()).hexdigest() == doc.get("result_sha256"))
        check(f"receipt:{path.parent.name}:result", raw.is_file() and read(raw) == doc.get("result") and bool(doc.get("result")))
    # The same immutable definitions are checked on every production reload.
    from artificial_life.activity_plugins import ActivityPlugins
    try:
        plugins = ActivityPlugins(root)
        check("learned_capability_evidence", True, loaded=[k for k in plugins.entries if k.startswith("learned.")])
    except Exception as exc:
        check("learned_capability_evidence", False, error=str(exc))
    events = []
    for path in sorted((root / "timeline").rglob("*.jsonl")):
        events += [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    committed = [e for e in events if e.get("event_type") == "lifecycle.artifact_committed"]
    for event in committed:
        payload = event["payload"]
        path = Path(payload["path"])
        if path.is_relative_to(origin):
            path = root / path.relative_to(origin)
        check(f"artifact:{payload['activity_id']}:hash", path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == payload["sha256"])
    return {"version": 1, "passed": all(c["passed"] for c in checks), "checks": checks,
            "counts": {"adaptive_sessions": len(sessions), "receipts": len(receipts), "artifacts": len(committed)},
            "user_acceptance": "pending", "quality_claims": [],
            "manifest": {str(p.relative_to(root)): hashlib.sha256(p.read_bytes()).hexdigest()
                         for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    if args.output.exists():
        raise FileExistsError("Preserve earlier verifier reports; use a new output path")
    report = verify(args.root)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({k:report[k] for k in ("passed", "counts", "user_acceptance")}))
    raise SystemExit(0 if report["passed"] else 1)


if __name__ == "__main__":
    main()
