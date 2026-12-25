"""Independent read-only evaluator. Python standard library only.

Public interface: evaluate(bundle, standards, observer=None) -> JSON-compatible dict.
Never imports runtime code, executes tools/models, or writes in the evidence tree.
"""
import argparse
import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def inventory(path):
    return {p.relative_to(path).as_posix(): sha(p) for p in sorted(path.rglob("*")) if p.is_file()}


def moment(value):
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def evaluate(bundle, standards, observer=None):
    bundle = Path(bundle).resolve()
    before = inventory(bundle)
    checks, metrics, failures = {}, {}, []

    def check(name, fn):
        try:
            checks[name] = bool(fn())
        except Exception as exc:
            checks[name] = False
            failures.append({"check": name, "error": f"{type(exc).__name__}: {exc}"})

    try:
        final, process = read(bundle / "final.json"), read(bundle / "process.json")
        original_root = Path(final["root"])
        # Absolute paths are interpreted within the supplied evidence bundle only.
        local_root = bundle / "workspace/personas/curious"
        if not local_root.is_dir():
            raise ValueError("Evidence root must be workspace/personas/curious inside the bundle")
        root = local_root.resolve()

        def locate(value):
            name = str(value).replace("\\", "/")
            prefix = str(original_root).replace("\\", "/").rstrip("/")+"/"
            if name.startswith(prefix):
                name = name[len(prefix):]
            elif Path(name).is_absolute() or (len(name) > 1 and name[1] == ":"):
                raise ValueError("Absolute reference outside original evidence root")
            path = Path(name)
            path = (root / path).resolve()
            if not path.is_relative_to(root):
                raise ValueError("Reference escapes evidence root")
            return path

        events = sorted((json.loads(line) for p in (root / "timeline").rglob("*.jsonl")
                         for line in p.read_text(encoding="utf-8").splitlines() if line.strip()), key=lambda e: e["seq"])
        def timeline_valid():
            for i, event in enumerate(events, 1):
                unsigned = {k:v for k,v in event.items() if k != "checksum"}
                encoded = json.dumps(unsigned, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
                if event["seq"] != i or event["checksum"] != "sha256:"+hashlib.sha256(encoded).hexdigest():
                    return False
            return bool(events)
        check("timeline_integrity", timeline_valid)
        initial = read(bundle / "initial.json")
        check("history_prefix_unchanged", lambda: bool(initial["prefixes"]) and all(
            hashlib.sha256(locate(name).read_bytes()[:entry["length"]]).hexdigest() == entry["sha256"]
            for name, entry in initial["prefixes"].items()))
        artifacts = [e["payload"] for e in events if e["event_type"] == "lifecycle.artifact_committed"]
        check("artifact_integrity", lambda: bool(artifacts) and all(locate(a["path"]).is_file() and
              locate(a["path"]).stat().st_size > 0 and sha(locate(a["path"])) == a["sha256"] for a in artifacts))
        raw = [json.loads(line) for p in (root / "memory").glob("*_raw_dialogue.jsonl")
               for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        raw_ids = {(r["stream"], r["record_id"]) for r in raw}
        ids = {a["activity_id"] for a in final["state"]["activities"]}
        check("activity_references", lambda: bool(ids) and all((not a["parent_activity"] or a["parent_activity"] in ids)
              and all(c in ids for c in a["children"]) for a in final["state"]["activities"]))

        def receipt_valid(aid):
            folder = locate("works/plugin-activities/"+aid)
            receipt = read(folder / "调用回执.json")
            result_path = folder / "插件原始结果.json"
            return receipt.get("activity_id") == aid and sha(result_path) == receipt["result_sha256"] and read(result_path) == receipt["result"]

        def ref_valid(ref):
            if not isinstance(ref, str):
                return False
            if ref.startswith("plugin:"):
                return receipt_valid(ref[7:])
            if ref.startswith("activity:"):
                return ref[9:] in ids
            if ref.startswith("timeline:"):
                return ref[9:] in {e["id"] for e in events}
            if ref.startswith("raw:"):
                parts = ref.split(":")
                return len(parts) == 3 and all((parts[1], rid) in raw_ids for rid in parts[2].split("-", 1))
            for kind in ("temporal", "conversation"):
                if ref.startswith(kind+":"):
                    content = (root / "memory" / (kind+"_memory.md")).read_text(encoding="utf-8")
                    return "## Node: "+ref[len(kind)+1:]+"\n" in content.replace("\r\n", "\n")
            path = locate(ref)
            if not path.suffix:
                path = path.with_suffix(".md")
            return path.is_file() and any(locate(a["path"]) == path and sha(path) == a["sha256"] for a in artifacts)

        check("declared_references_resolve", lambda: all(ref_valid(r) for a in artifacts for r in a.get("outcome", {}).get("evidence_refs", [])))
        check("completed_observation_has_evidence", lambda: all(any(isinstance(r, str) and r.startswith("plugin:") and ref_valid(r)
              for r in a["outcome"].get("evidence_refs", [])) for a in artifacts
              if a.get("outcome", {}).get("kind") == "observation" and a["outcome"].get("status") == "completed"))
        plugins = [e["payload"] for e in events if e["event_type"] == "lifecycle.plugin_completed"]
        check("successful_tool_receipts", lambda: all(receipt_valid(p["activity_id"]) for p in plugins))
        check("real_exploration", lambda: any(p["capability"] in standards["exploration_capabilities"] for p in plugins))
        check("real_entertainment", lambda: any(p["capability"] in standards["entertainment_capabilities"] for p in plugins))
        messages = [e["payload"] for e in events if e["event_type"] == "lifecycle.proactive_message"]
        check("real_proactive_message", lambda: bool(messages) and all(any(r["record_id"] == m["record_id"] and r["stream"] == "agent"
              and r.get("conversation_id") == m["conversation_id"] and r["text"].strip()
              and hashlib.sha256(r["text"].encode()).hexdigest() == m["message_sha256"] for r in raw) for m in messages))
        updates = [e["payload"] for e in events if e["event_type"] == "affect.updated"]
        check("state_updates_have_sources", lambda: bool(updates) and all(u["activity_id"] in {a["activity_id"] for a in artifacts} for u in updates))
        check("fatigue_changed", lambda: any(u["before"]["fatigue"] != u["after"]["fatigue"] for u in updates))
        check("mood_changed", lambda: any(u["before"]["mood_valence"] != u["after"]["mood_valence"] for u in updates))
        check("fatigue_scenario_covered", lambda: any(u["before"]["fatigue"] >= standards["fatigue_coverage_at"] for u in updates))
        check("negative_mood_scenario_covered", lambda: any(u["before"]["mood_valence"] <= standards["negative_mood_coverage_at"] for u in updates))
        check("positive_mood_scenario_covered", lambda: any(u["before"]["mood_valence"] >= standards["positive_mood_coverage_at"] for u in updates))
        branches = [e["payload"] for e in events if e["event_type"] == "lifecycle.plan_committed" and e["payload"].get("discovery_source")]
        check("source_backed_extension", lambda: bool(branches) and all(any(a["activity_id"] == b["discovery_source"]["activity_id"]
              and a["sha256"] == b["discovery_source"]["sha256"] for a in artifacts) for b in branches))
        terminal_types = {"lifecycle.step_completed", "lifecycle.step_failed", "lifecycle.step_interrupted"}
        gaps = []
        for index, event in enumerate(events):
            if event["event_type"] in terminal_types:
                following = next((e for e in events[index+1:] if e["event_type"] == "lifecycle.step_started"), None)
                if following:
                    gaps.append({"after":event["event_type"], "start":event["occurred_at"], "end":following["occurred_at"],
                                 "seconds":(moment(following["occurred_at"])-moment(event["occurred_at"])).total_seconds()})
        check("no_execution_failures", lambda: not any(e["event_type"] == "lifecycle.step_failed" for e in events))
        check("no_dispatch_gaps", lambda: bool(gaps) and all(0 <= g["seconds"] <= standards["maximum_dispatch_gap_seconds"] for g in gaps))
        window_start = moment(process["started_at"])
        window_end = window_start+timedelta(seconds=standards["minimum_duration_seconds"])
        starts = [moment(e["occurred_at"]) for e in events if e["event_type"] == "lifecycle.step_started"]
        ends = [moment(e["occurred_at"]) for e in events if e["event_type"] in terminal_types]
        check("activity_spans_full_window", lambda: bool(starts and ends) and
              0 <= (min(starts)-window_start).total_seconds() <= standards["maximum_dispatch_gap_seconds"] and
              (window_end-max(ends)).total_seconds() <= standards["maximum_dispatch_gap_seconds"])
        check("observed_window_encloses_trial", lambda: observer is not None and
              moment(observer["started_at"]) <= window_start and moment(observer["finished_at"]) >= window_end)
        check("independent_duration", lambda: observer is not None and observer["elapsed_monotonic_seconds"] >= standards["minimum_duration_seconds"])
        check("independent_input_snapshot", lambda: observer is not None and observer["evidence_manifest"] == before)
        check("independent_collection_valid", lambda: observer is not None and observer["collection_count"] == 1
              and observer["source_unchanged_during_copy"] and observer["copy_matches_source"] and observer["producer_returncode"] == 0)
        metrics.update(artifacts=len(artifacts), successful_tool_calls=len(plugins), proactive_messages=len(messages),
                       state_updates=len(updates), branch_plans=len(branches),
                       real_user_messages=sum(r["stream"] == "user" for r in raw),
                       execution_failures=sum(e["event_type"] == "lifecycle.step_failed" for e in events),
                       maximum_dispatch_gap_seconds=max((g["seconds"] for g in gaps), default=None),
                       dispatch_gaps=[g for g in gaps if g["seconds"] > standards["maximum_dispatch_gap_seconds"]],
                       runtime_reported_elapsed_seconds=final.get("elapsed_seconds"))
    except Exception as exc:
        checks["input_contract"] = False
        failures.append({"check":"input_contract", "error":f"{type(exc).__name__}: {exc}"})
    check("evidence_unchanged_by_evaluation", lambda: inventory(bundle) == before)
    return {"standard_id":standards["id"], "agent_acceptance":"passed" if checks and all(checks.values()) else "failed",
            "user_acceptance":"pending", "subjective_grading":False, "checks":checks, "metrics":metrics, "errors":failures,
            "limitations":["No prose truth/value/experience grading", "Coverage is not statistical or causal proof",
                           "Hash seals need independent custody for adversarial tamper resistance"]}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--case", type=Path, required=True)
    args = parser.parse_args()
    case = args.case.resolve()
    seal = read(case / "seal.json")
    if sha(Path(__file__)) != seal["verifier_sha256"] or sha(case / "standard.json") != seal["standard_sha256"]:
        raise SystemExit("Acceptance seal mismatch")
    report = evaluate(case / "evidence", read(case / "standard.json"), read(case / "observer.json") if (case / "observer.json").exists() else None)
    report["seal"] = seal
    (case / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2)+"\n", encoding="utf-8")
    print(json.dumps({"agent_acceptance":report["agent_acceptance"], "user_acceptance":"pending", "report":str(case / "report.json")}, ensure_ascii=False))


if __name__ == "__main__":
    main()
