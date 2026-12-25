from datetime import timedelta
import json
import sys
from pathlib import Path
import pytest

from artificial_life import PersistentLifeAgent, MockLLMProvider
from artificial_life import affect
from artificial_life.activity_plugins import ActivityPlugins
from artificial_life.lifecycle import Lifecycle
from artificial_life.plugin import PluginService
from artificial_life.research_adapter import play
from artificial_life.storage import atomic_write_json
from test_lifecycle import fixture, MockHost


def test_load_and_recovery_are_deterministic_and_time_based(tmp_path):
    service, _, _ = fixture(tmp_path)
    state = service.agent.runtime.state
    state.fatigue = .5
    work = affect.reduce_work(state, affect.profile({"mode": "work", "effort": 1}), affect.experience(), 600)
    rest = affect.reduce_work(state, affect.profile({"mode": "rest", "effort": 0}), affect.experience(), 600)
    instant_rest = affect.reduce_work(state, affect.profile({"mode": "rest", "effort": 0}), affect.experience(), 0)
    intense_game = affect.reduce_work(state, affect.profile({"mode": "leisure", "effort": 1}), affect.experience(), 600)
    assert work["fatigue"] > state.fatigue > rest["fatigue"]
    assert instant_rest["fatigue"] == state.fatigue
    assert intense_game["fatigue"] > state.fatigue
    assert work == affect.reduce_work(state, affect.profile({"mode": "work", "effort": 1}), affect.experience(), 600)


def test_affect_events_replay_and_are_idempotent(tmp_path):
    service, _, clock = fixture(tmp_path)
    agent = service.agent
    for index in range(4):
        affect.commit_work(agent, f"fixture-{index}", affect.profile(), {"enjoyment": -1}, 60, blocked=True)
    expected = affect.routing_context(agent.runtime.state)
    assert expected["emotion"] == "frustrated"
    raw = {p: p.read_bytes() for p in (tmp_path / "timeline").rglob("*.jsonl")}
    affect.commit_work(agent, "fixture-3", affect.profile(), {"enjoyment": 1}, 900)
    assert affect.routing_context(agent.runtime.state) == expected
    reloaded = PersistentLifeAgent(tmp_path, clock=clock, provider=MockLLMProvider())
    assert affect.routing_context(reloaded.runtime.state) == expected
    assert all(p.read_bytes().startswith(data) for p, data in raw.items())


class RouteHost(MockHost):
    def run(self, request, cancel):
        if request["kind"] == "route":
            self.calls.append(request)
            selected = next(a for a in request["route_candidates"] if a["activity_profile"]["mode"] == "leisure")
            return {"routing": {"action": "select", "activity_id": selected["activity_id"], "reason": "显式夹具选择休闲"}}
        return super().run(request, cancel)


def queued(life):
    work = life._apply_plan({"name": "待做工作", "goal": "工作夹具", "steps": ["计算一个问题"],
                             "activity_profile": {"mode": "work", "effort": .8}})
    leisure = life._apply_plan({"name": "待玩游戏", "goal": "休闲夹具", "steps": ["下一步娱乐"],
                                "activity_profile": {"mode": "leisure", "effort": .2}})
    return work, leisure


@pytest.mark.parametrize("fatigue,emotion,valence", [(.8,"neutral",0), (.1,"frustrated",-.5)])
def test_affect_routes_and_really_executes_model_selected_activity(tmp_path, fatigue, emotion, valence):
    service, life, _ = fixture(tmp_path, RouteHost())
    life.set_mode("continuous")
    work, leisure = queued(life)
    service.agent.runtime.state.fatigue = fatigue
    service.agent.runtime.state.emotion = emotion
    service.agent.runtime.state.mood_valence = valence
    life.tick()
    assert life.host.calls[-1]["kind"] == "route"
    assert not any(a.status == "active" for a in service.agent.activities.all())
    life.tick()
    assert life.host.calls[-1]["activity"]["id"] == leisure+"-1"
    assert service.agent.activities.get(leisure+"-1").status == "completed"
    assert service.agent.activities.get(work+"-1").status == "planned"
    decisions = [e for e in service.agent.runtime.timeline.events() if e.event_type == "schedule.route_committed"]
    assert decisions[-1].payload["selected_activity_id"] == leisure+"-1"


def test_resting_state_does_not_add_route_call_or_force_entertainment(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.set_mode("continuous")
    work, _ = queued(life)
    life.tick()
    assert life.host.calls[-1]["kind"] == "work"
    assert life.host.calls[-1]["activity"]["id"] == work+"-1"


def test_model_can_choose_to_continue_work_when_tired(tmp_path):
    class Continue(RouteHost):
        def run(self, request, cancel):
            if request["kind"] == "route":
                return {"routing": {"action": "continue", "activity_id": "", "reason": "保留自主判断，继续当前工作"}}
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, Continue())
    life.set_mode("continuous")
    work, _ = queued(life)
    service.agent.runtime.state.fatigue = .8
    life.tick(); life.tick()
    assert service.agent.activities.get(work+"-1").status == "completed"


def test_route_can_plan_and_execute_real_game_through_existing_plugin_layer(tmp_path):
    class GameHost(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "route":
                return {"routing": {"action": "plan", "activity_id": "", "reason": "夹具自主选择真实下棋"},
                        "name": "玩一步井字棋", "goal": "实际娱乐", "steps": ["落子"],
                        "activity_profile": {"mode": "leisure", "effort": .2},
                        "plugin_actions": [{"step": 1,"capability":"local_game", "arguments_json":json.dumps({"board":".........","move":0}),"input_from_step":0}]}
            return super().run(request, cancel)
    service, life, _ = fixture(tmp_path, GameHost())
    adapter = Path(__file__).parents[1]/"src/artificial_life/research_adapter.py"
    atomic_write_json(tmp_path/"config/activity-plugins.json", {"version":1,"plugins":[{
        "id":"local_game","description":"实际井字棋引擎", "read_only":True,"command":[sys.executable,str(adapter),"play"],
        "arguments":{"board":"string","move":"integer"},"timeout":5}]})
    life.plugins = ActivityPlugins(tmp_path)
    life.set_mode("continuous")
    life._apply_plan({"name":"工作", "goal":"待做", "steps":["保留任务"]})
    service.agent.runtime.state.fatigue = .8
    life.tick(); life.tick()
    receipts = list((tmp_path/"works/plugin-activities").glob("*/调用回执.json"))
    assert len(receipts) == 1
    result = json.loads(receipts[0].read_text(encoding="utf-8"))["result"]
    assert result["board_before"] == "........." and result["board"] == "X...O...."
    assert result["agent_move"] == 0 and result["opponent_move"] == 4


def test_actual_complete_game_and_illegal_moves():
    board = "........."
    for move in (0,1,6,7):
        result = play(board, move)
        board = result["board"]
    assert result["status"] == "lost"
    with pytest.raises(ValueError):
        play(board, 8)
    with pytest.raises(ValueError):
        play("X...O....", 0)


@pytest.mark.parametrize("value", [{}, {"mode":"work","effort":float("nan")}, {"mode":"forced-game","effort":.1}])
def test_invalid_profiles_are_rejected(value):
    with pytest.raises(ValueError):
        affect.profile(value)


def test_disposition_monotonic_load_and_both_social_emotions(tmp_path):
    service, _, _ = fixture(tmp_path)
    state = service.agent.runtime.state
    neutral = affect.routing_context(state)
    state.fatigue += .3
    tired = affect.routing_context(state)
    assert tired["recovery_attraction"] > neutral["recovery_attraction"]
    assert tired["preferred_effort_ceiling"] < neutral["preferred_effort_ceiling"]
    for valence in (-.8, .8):
        state.mood_valence = valence
        assert affect.routing_context(state)["social_attraction"] > neutral["social_attraction"]


def test_explicit_mood_is_model_owned_including_after_blocked_work(tmp_path):
    service, _, _ = fixture(tmp_path)
    state = service.agent.runtime.state
    experience = affect.experience({"enjoyment":-.5,"mood_valence":.6})
    result = affect.reduce_work(state, affect.profile(), experience, 60, blocked=True)
    assert result["mood_valence"] == .6 and result["emotion"] == "content"


def test_proactive_message_reaches_chat_without_user_or_dialogue_control(tmp_path):
    class SocialHost(MockHost):
        def run(self, request, cancel):
            if request["kind"] == "work":
                return {"body": "实际发送一条问候。", "proactive_message": "今天想和你聊聊刚发现的小问题。",
                        "experience": {"enjoyment": .8}}
            return super().run(request, cancel)
    service, life, clock = fixture(tmp_path, SocialHost())
    life.set_mode("continuous")
    life._apply_plan({"name": "聊聊天", "goal": "主动交流", "steps": ["发消息"],
                      "activity_profile": {"mode": "leisure", "effort": .1}})
    life.tick()
    history = service.dialogue_history()["records"]
    assert len(history) == 1 and history[0]["text"] == "今天想和你聊聊刚发现的小问题。"
    assert not service.agent.raw.user.records() and not service.state()["pending_turns"]
    assert not life._proactive_available()
    assert service.agent.runtime.state.mood_valence > 0
    clock.set(clock.now()+timedelta(seconds=600))
    assert life._proactive_available()
    events = service.agent.runtime.timeline.events()
    assert sum(e.event_type == "lifecycle.proactive_message" for e in events) == 1
    assert not any(e.event_type.startswith("dialogue.checkpoint") for e in events)


def test_sustained_strain_reopens_route_within_same_activity_root(tmp_path):
    service, life, _ = fixture(tmp_path)
    life.set_mode("continuous")
    root = life._apply_plan({"name": "持续工作", "goal": "测试边界", "steps": ["一", "二", "三", "四"]})
    state = service.agent.runtime.state
    state.fatigue = .8
    life.state.update(route_signature=affect.signature(state), route_authorized_root=root, route_affect_count=0)
    for index in range(3):
        affect.commit_work(service.agent, f"strain-{index}", {"mode":"work", "effort":0}, {"enjoyment":0}, 0)
    leaf = service.agent.activities.get(root+"-1")
    assert life._route_request([(service.agent.clock.now(), leaf)], leaf)["kind"] == "route"


def test_long_steps_keep_original_schedule_coverage_and_planning_has_own_window(tmp_path):
    service, life, clock = fixture(tmp_path)
    life.set_mode("continuous")
    started = clock.now()
    life.tick()
    controls = [b for b in service.agent.runtime.schedule.all() if b.metadata.get("lifecycle_control")]
    assert len(controls) == 1 and controls[0].activity_type == "plan"
    leaf = next(a for a in service.agent.activities.all() if a.parent_activity)
    clock.set(started + timedelta(minutes=10))
    life._ensure_window(leaf.activity_id, clock.now())
    block = next(b for b in service.agent.runtime.schedule.all() if b.metadata.get("activity_id") == leaf.activity_id)
    assert block.start_at == started and block.end_at > clock.now()
