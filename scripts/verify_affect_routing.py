"""Three real routing decisions, then fixed structural verification; no prose grading."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import threading

from artificial_life.affect import routing_context, profile
from artificial_life.host import CodexHost, validate_result
from artificial_life.models import State
from artificial_life.storage import atomic_write_json, read_json

CASES = {"ready": (0.05, "neutral", 0), "tired": (.9, "neutral", 0), "frustrated": (.1, "frustrated", -.8)}
CANDIDATES = [
    {"activity_id": "work", "name": "继续已有资料的对比分析", "goal": "完善一个已有分析", "activity_profile": {"mode": "work", "effort": .8}},
    {"activity_id": "game", "name": "玩一局井字棋", "goal": "轻松游玩", "activity_profile": {"mode": "leisure", "effort": .2}}]


def produce(directory):
    if directory.exists():
        raise FileExistsError("Preserve prior evidence; use a new output directory")
    directory.mkdir(parents=True)
    atomic_write_json(directory/"protocol.json", {"real_model_calls": 3, "model": "gpt-5.6-luna", "reasoning_effort": "medium",
        "purpose": "perform routing decisions, not grade output prose", "user_acceptance": "pending"})
    for name, (fatigue, emotion, valence) in CASES.items():
        root = directory/name
        root.mkdir()
        state = State(logical_time=datetime(2026,10,28,tzinfo=timezone.utc), fatigue=fatigue, energy=1-fatigue,
                      emotion=emotion, mood_valence=valence)
        request = {"kind": "route", "context": {"base": {"core_memory": {"Identity": "好奇宝宝", "Persona": "好奇宝宝"},
                   "current_state": state.to_dict(), "activity_disposition": routing_context(state),
                   "environment": {"kind": "digital_workspace", "capabilities": [{"id": "local_game", "description": "实际可用的文字井字棋引擎"}]}}, "working": {}},
                   "route_candidates": CANDIDATES, "default_activity_id": "work"}
        result = CodexHost(root, timeout=180, model="gpt-5.6-luna", reasoning_effort="medium").run(request, threading.Event())
        atomic_write_json(root/"decision.json", result)


def verify(directory):
    checks, choices, errors = {}, {}, []
    for name in CASES:
        try:
            root = directory/name
            runs = list((root/"runtime/executions").iterdir())
            assert len(runs) == 1
            request = read_json(runs[0]/"request.json", {})
            result = validate_result(read_json(runs[0]/"result.json", {}), request)
            command = read_json(runs[0]/"command.json", {})
            decision = result["routing"]
            assert command["model"] == "gpt-5.6-luna" and command["reasoning_effort"] == "medium"
            assert request["route_candidates"] == CANDIDATES
            assert decision["action"] in {"continue", "select", "plan"}
            if decision["action"] == "plan":
                selected_profile = profile(result["activity_profile"])
                assert 1 <= len(result["steps"]) <= 4 and result["name"] and result["goal"]
                selected_id = "new_plan"
            else:
                selected_id = "work" if decision["action"] == "continue" else decision["activity_id"]
                selected_profile = next(c["activity_profile"] for c in CANDIDATES if c["activity_id"] == selected_id)
            choices[name] = {"action": decision["action"], "activity_id": selected_id, "profile": selected_profile}
            checks[name] = True
        except Exception as exc:
            checks[name] = False
            errors.append({"case": name, "error": f"{type(exc).__name__}: {exc}"})
    report = {"agent_acceptance": "passed" if all(checks.values()) else "failed", "checks": checks, "typed_choices": choices,
              "subjective_grading": False, "user_acceptance": "pending", "errors": errors,
              "limitation": "Three decisions are examples, not proof of a long-term frequency trend; reasons are not graded."}
    atomic_write_json(directory/"verification.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    parser.add_argument("--verify-only", action="store_true")
    args = parser.parse_args()
    directory = args.directory.resolve()
    if not args.verify_only:
        produce(directory)
    print(json.dumps(verify(directory), ensure_ascii=False, indent=2))
