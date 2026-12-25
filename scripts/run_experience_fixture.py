"""Produce final durable fixture artifacts; never grade their prose or value."""
import argparse
import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from artificial_life import PersistentLifeAgent, MockLLMProvider, TestClock
from artificial_life.lifecycle import Lifecycle
from artificial_life.plugin import PluginService
from artificial_life.storage import atomic_write_json


def tool(name, args):
    return {"tool_calls": [{"capability": name, "arguments_json": json.dumps(args, ensure_ascii=False)}]}


class FixtureHost:
    name = "deterministic-experience-fixture"
    def __init__(self):
        self.work = self.reply = 0

    def run(self, request, cancel):
        if request["kind"] == "plan":
            return {"name": "明确标注的夹具活动", "goal": "核对工具执行与复用", "steps": ["数值工作", "真实规则游戏"]}
        if request["kind"] == "reply":
            self.reply += 1
            if self.reply == 1:
                return tool("memory.search", {"query": "琥珀纸船"})
            return {"reply": "夹具回复：琥珀纸船。这里只证明来源进入执行上下文，不证明自然交流质量。"}
        self.work += 1
        if self.work == 1:
            return tool("numeric_calculation", {"expression": "1/0"})
        if self.work == 2:
            return tool("numeric_calculation", {"expression": "(18*3+12*2)/6"})
        if self.work == 3:
            return tool("capability.learn", {"definition": {"id": "learned.calculate", "description": "复用已实测的表达式计算方法",
                "arguments": {"expression": "string"}, "steps": [{"capability": "numeric_calculation",
                "arguments": {"expression": {"parameter": "expression"}}, "input_from_step": 0}]}, "test_arguments": {"expression": "6*7"}})
        if self.work == 4:
            return tool("learned.calculate", {"expression": "(18*3+12*2)/6"})
        if self.work == 5:
            value = request["tool_history"][-1]["result"]["output"]["value"]
            return {"body": f"# 确定性夹具计算记录\n\n表达式 (18*3+12*2)/6，实际计算结果：{value}。\n\n此文不是线上模型创作或质量验收。",
                    "experience": {"fatigue": .45, "energy": .55, "mood_valence": .2, "emotion": "专注"}}
        if self.work == 6:
            return tool("local_game", {"board": ".........", "move": 0})
        if self.work == 7:
            board = request["tool_history"][-1]["result"]["board"]
            return tool("local_game", {"board": board, "move": 8})
        return {"body": "夹具已实际执行两轮合法井字棋规则；趣味性待用户评审。",
                "experience": {"fatigue": .3, "energy": .7, "mood_valence": .4, "emotion": "轻松"}}


def produce(root):
    if root.exists():
        raise FileExistsError("Use a fresh root; never replace earlier evidence")
    adapter = Path(__file__).resolve().parents[1] / "src/artificial_life/research_adapter.py"
    entries = [{"id": "numeric_calculation", "description": "真实数值表达式计算", "read_only": True,
                "arguments": {"expression": "string"}, "command": [sys.executable, str(adapter), "calculate"]},
               {"id": "local_game", "description": "真实井字棋规则引擎", "read_only": True,
                "arguments": {"board": "string", "move": "integer"}, "command": [sys.executable, str(adapter), "play"]}]
    atomic_write_json(root / "config/activity-plugins.json", {"version": 1, "plugins": entries})
    clock = TestClock(datetime(2026, 10, 28, 0, tzinfo=timezone.utc))
    service = PluginService(PersistentLifeAgent.initialize(root, clock=clock, provider=MockLLMProvider()))
    life = Lifecycle(service, FixtureHost(), interval=1, mode="rhythm")
    service.agent.raw.user.append(text="夹具记忆：暗号是琥珀纸船。", conversation_id="review", recorded_at=clock.now(), kind="dialogue", role="user")
    life.tick(); life.tick()
    clock.set(clock.now()+timedelta(seconds=2))
    life.tick()
    service.call("dialogue_begin", {"text": "还记得那个暗号吗？", "conversation_id": "review"})
    life.dialogue.tick()
    atomic_write_json(root / "fixture.json", {"real_model": False, "user_acceptance": "pending", "producer": "run_experience_fixture.py"})


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    produce(parser.parse_args().root.resolve())
