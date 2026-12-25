"""Persist one actual rules-engine game using scripted fixture moves, then verify."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
import threading

from artificial_life.activity_plugins import ActivityPlugins
from artificial_life.storage import atomic_write_json, read_json


def produce(directory):
    if directory.exists():
        raise FileExistsError("Use a new directory")
    adapter = Path(__file__).parents[1]/"src/artificial_life/research_adapter.py"
    atomic_write_json(directory/"config/activity-plugins.json", {"version":1, "plugins":[{
        "id":"local_game","description":"实际规则引擎，脚本夹具落子，不是自然兴趣验收", "read_only":True,
        "command":[sys.executable,str(adapter.resolve()),"play"], "arguments":{"board":"string","move":"integer"},
        "accepts_input":True, "timeout":10}]})
    plugins = ActivityPlugins(directory)
    previous, board = None, "........."
    for index, move in enumerate((0,1,6,7),1):
        action = {"step":1,"capability":"local_game", "arguments_json":json.dumps({"board":board,"move":move}), "input_from_step":0}
        plugins.validate_actions([action],1)
        receipt, _ = plugins.execute(f"turn-{index}", action, previous, threading.Event())
        previous = receipt["result"]
        board = previous["board"]


def verify(directory):
    board, checks = ".........", {}
    for index, move in enumerate((0,1,6,7),1):
        root = directory/f"works/plugin-activities/turn-{index}"
        receipt, result = read_json(root/"调用回执.json", {}), read_json(root/"插件原始结果.json", {})
        checks[f"turn-{index}"] = (receipt["result"] == result and receipt["result_sha256"] == hashlib.sha256((root/"插件原始结果.json").read_bytes()).hexdigest()
                                     and result["board_before"] == board and result["agent_move"] == move)
        board = result["board"]
    checks["game_finished"] = result["status"] == "lost" and board == "XXOOOOXX."
    report = {"agent_acceptance":"passed" if all(checks.values()) else "failed", "checks":checks,
              "real_tool_calls":4,"real_model_calls":0,"user_acceptance":"pending", "fixture_moves":[0,1,6,7],
              "scope":"Actual local text-game execution, not natural-interest or external-game evidence"}
    atomic_write_json(directory/"verification.json", report)
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory",type=Path)
    parser.add_argument("--verify-only",action="store_true")
    args = parser.parse_args()
    if not args.verify_only:
        produce(args.directory.resolve())
    print(json.dumps(verify(args.directory.resolve()),ensure_ascii=False,indent=2))
