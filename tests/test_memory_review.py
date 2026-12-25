import json
from threading import Event
from unittest.mock import Mock

import pytest

from artificial_life.memory_review import memory_path, review, rollout
from artificial_life.personas import resolve_workspace
from artificial_life.plugin import PluginService, load_agent


def test_memory_review_keeps_sources_and_conversation_scope(tmp_path):
    root = resolve_workspace(tmp_path, "sample", "测试人设")
    agent = load_agent(root, harness=True)
    service = PluginService(agent)
    for owner in ("default", "other"):
        turn = service.dialogue_begin("昵称小叶" if owner == "default" else "其他会话", conversation_id=owner)
        service.dialogue_commit(turn["turn_id"], "好的")
    agent.create_activity(activity_id="music", name="写歌")
    agent.start_activity("music")
    result = agent.record_agent("写完副歌", kind="execution_result", activity_id="music")
    agent.complete_activity("music")
    host = Mock()
    host.run.return_value = {
        "changes": [{"topic": "user", "key": "称呼", "text": "小叶", "refs": ["raw:user:ur_000000000001"]}],
        "activities": [{"ref": "raw:agent:" + result.record_id, "summary": "副歌完成"}],
    }
    review(agent, host, Event())
    assert "其他会话" not in str(host.run.call_args)
    reopened = load_agent(root, harness=True)
    review(reopened, host, Event())
    host.run.assert_called_once()
    assert reopened.activities.get("music").final_summary == "副歌完成"
    assert reopened.build_self_context().base["long_term"] == reopened.build_user_context(conversation_id="default").base["long_term"]
    assert "long_term" not in reopened.build_user_context(conversation_id="other").base
    assert service.memory_search("小叶")["long_term"]["关于用户"][0]["text"] == "小叶"
    assert "昵称小叶" in rollout(reopened, "dialogue") and "好的" in rollout(reopened, "dialogue")
    assert "写完副歌" in rollout(reopened, "life") and "昵称小叶" not in rollout(reopened, "life")
    records = (root / "memory/raw/dialogue.jsonl").read_text(encoding="utf-8").splitlines()
    assert [json.loads(line)["role"] for line in records] == ["user", "agent"] * 2


def test_unknown_sources_do_not_advance_cursor(tmp_path):
    root = resolve_workspace(tmp_path, "sample", "测试人设")
    agent = load_agent(root, harness=True)
    agent.send_agent_message("下一次一起写歌")
    host = Mock()
    host.run.return_value = {"changes": [{"topic": "together", "key": "约定", "text": "已兑现",
                                         "refs": ["raw:agent:unknown"]}], "activities": []}
    with pytest.raises(ValueError):
        review(agent, host, Event())
    assert not memory_path(root, "default").exists()


def test_old_persona_and_rollouts_reopen_without_duplication(tmp_path):
    definition = "韶光\n## 兴趣\n钢琴"
    root = resolve_workspace(tmp_path, "sample", definition)
    folder = root / "memory"
    folder.mkdir(exist_ok=True)
    core = folder / "core_memory.md"
    original = (f"# Core Memory\n## Identity\n{definition}\n## Persona\n{definition}\n"
                "## Important Experiences\n[2026-01-01] Sources: timeline:evt_1.\n- 日常活动\n"
                "## Long-term Goals\n保留手写目标\n")
    core.write_text(original, encoding="utf-8")
    agent = load_agent(root, harness=True)
    assert agent.core.read()["Long-term Goals"] == "保留手写目标"
    assert "钢琴" not in (folder / "core/self.md").read_text(encoding="utf-8")
    assert (folder / "metadata/core_before_migration.md").read_text(encoding="utf-8") == original
    old = agent.send_agent_message("旧消息")
    (folder / "raw/dialogue.jsonl").rename(folder / "agent_raw_dialogue.jsonl")
    agent = load_agent(root, harness=True)
    new = agent.send_agent_message("新消息")
    assert new.record_id != old.record_id
    assert [r.text for r in agent.raw.agent.records() if r.kind == "dialogue"] == ["旧消息", "新消息"]


def test_memory_layout_is_lossless_and_repeatable(tmp_path):
    from artificial_life.memory_layout import migrate_memory
    files = {
        "core_memory.md": "core/self.md",
        "user_core_memory.md": "core/user.md",
        "activity_memory.md": "trees/activity.md",
        "agent_raw_dialogue.jsonl": "raw/agent_raw_dialogue.jsonl",
        "dialogue.jsonl": "raw/dialogue.jsonl",
        "long-term-default.json": "long_term/default.json",
        "continuity-abc.json": "metadata/continuity-abc.json",
        "preference_imports/a.json": "raw/preference_imports/a.json",
        "cursors.json": "metadata/cursors.json",
    }
    for old in files:
        (tmp_path / old).parent.mkdir(exist_ok=True)
        (tmp_path / old).write_bytes(old.encode())
    migrate_memory(tmp_path)
    migrate_memory(tmp_path)
    for old, new in files.items():
        assert not (tmp_path / old).exists()
        assert (tmp_path / new).read_bytes() == old.encode()


def test_memory_layout_conflict_keeps_both_files(tmp_path):
    import pytest
    from artificial_life.memory_layout import migrate_memory
    (tmp_path / "core").mkdir()
    (tmp_path / "core/self.md").write_text("new")
    (tmp_path / "core_memory.md").write_text("old")
    with pytest.raises(FileExistsError):
        migrate_memory(tmp_path)
    assert (tmp_path / "core/self.md").read_text() == "new"
    assert (tmp_path / "core_memory.md").read_text() == "old"
