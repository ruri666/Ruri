"""Recheck an already finished legacy run. Never launch producers or models.

Historical pause/restart observations are cited from the original run report;
missing historical snapshots are never invented or presented as remeasured.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
import runpy
from datetime import datetime

from artificial_life.storage import atomic_write_json
from artificial_life.text_tree import TextTreeStore


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def final_bundle(root, original):
    tree = TextTreeStore(root / "memory/trees/activity.md", "activity", "Activity Memory").load()
    activities = [dict(activity_id=n.node_id, status=n.status,
                       children=[c.node_id for c in tree.children(n.node_id)]) for n in tree.nodes.values()]
    raw = [json.loads(line) for path in (root / "memory").glob("raw/*.jsonl")
           for line in path.read_text(encoding="utf-8").splitlines() if line]
    history = [r for r in raw if r.get("conversation_id") == "fixed-endurance"]
    history.sort(key=lambda r: (r["recorded_at"], 0 if r["role"] == "user" else 1, r["record_id"]))
    snapshot = read(root / "trees/overview.json")
    pending = [read(p) for p in (root / "contexts/turns").glob("*.json") if read(p).get("status") == "pending"]
    return dict(state=dict(activities=activities, schedule=read(root / "plans/schedule.json")["schedule"],
                           pending_turns=pending), snapshot=snapshot, history=history,
                health=dict(lifecycle=read(root / "state/lifecycle.json"),
                            runner_last_error=snapshot["heartbeat"].get("last_error")),
                elapsed_seconds=original["elapsed_seconds"], actions=original["completed_actions"], receipts={})


def verify(run_dir):
    core = runpy.run_path(str(Path(__file__).with_name("verify_endurance.py")))
    results = {}
    historical_only = {"autonomous_before_user", "pause_no_work", "restart_due_preserved", "history_append_only"}
    runtime = list((Path(__file__).parents[1] / "src/artificial_life").rglob("*.py"))
    for engine in ("codex", "api"):
        try:
            path = run_dir / f"{engine}-report.json"
            original = read(path)
            current = core["evaluate_artifacts"](run_dir / engine, final_bundle(run_dir / engine, original))
            artifact_checks = {k: v for k, v in current["checks"].items() if k not in historical_only}
            start = datetime.fromisoformat(original["started_at"].replace("Z", "+00:00")).timestamp()
            artifact_checks["runtime_sources_unchanged_since_start"] = all(p.stat().st_mtime <= start for p in runtime)
            historical = {k: original.get("checks", {}).get(k) is True for k in historical_only}
            original_ok = original.get("status") == "passed" and bool(original.get("checks")) and all(original["checks"].values())
            failures = [k for k, v in artifact_checks.items() if not v]
            failures += ["historical:" + k for k, v in historical.items() if not v]
            if not original_ok:
                failures.append("original_run_not_passed")
            results[engine] = dict(status="failed" if failures else "passed", acceptance_side="agent",
                user_acceptance="pending", elapsed_seconds=original["elapsed_seconds"],
                artifact_checks=artifact_checks, historical_checks=historical,
                historical_evidence="Recorded by the original completed-run script; not independently remeasured from final files.",
                original_report_sha256=hashlib.sha256(path.read_bytes()).hexdigest(),
                artifact_count=current["artifact_count"], summary_count=current["summary_count"],
                failures=failures)
        except Exception as exc:
            results[engine] = dict(status="failed", acceptance_side="agent", user_acceptance="pending",
                                   failures=[f"{type(exc).__name__}: {exc}"])
    report = dict(production_rerun=False, subjective_grading=False, model_calls=0,
                  protocol="Reuses the existing 90-minute legacy run. Its old polling execution is not claimed to follow the new policy.",
                  agent_acceptance=results, user_acceptance="pending")
    atomic_write_json(run_dir / "final-artifact-acceptance.json", report)
    checklist = (Path(__file__).parents[1] / "docs/user_acceptance.md").read_text(encoding="utf-8")
    lines = [checklist, "\n## 本次全部产物\n"]
    for engine in ("codex", "api"):
        lines.append(f"\n### {engine}\n")
        for folder in ("works", "memory", "plans", "trees"):
            for p in sorted((run_dir / engine / folder).rglob("*")):
                if p.is_file():
                    relative = p.relative_to(run_dir).as_posix()
                    lines.append(f"- [{relative}]({relative})")
    review = run_dir / "user-review.md"
    if not review.exists():  # never overwrite user scores
        review.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--run", required=True, type=Path)
    args = parser.parse_args()
    report = verify(args.run.resolve())
    print(json.dumps({engine: {k: r.get(k) for k in ("status", "elapsed_seconds", "artifact_count", "summary_count", "failures")}
                      for engine, r in report["agent_acceptance"].items()}, ensure_ascii=False))
    return 0 if all(r["status"] == "passed" for r in report["agent_acceptance"].values()) else 1


if __name__ == "__main__":
    raise SystemExit(main())
