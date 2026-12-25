import runpy
import subprocess
import urllib.request
from pathlib import Path

import pytest

from artificial_life.plugin import PluginService
from artificial_life.retrieval import MemoryRouter
from artificial_life import RawMemory, TextTree, TextTreeStore, TreeNode, FileTreeRetriever

recall = runpy.run_path(str(Path(__file__).parents[1] / "scripts/verify_memory_recall.py"))


def test_fixed_cold_memory_recall_without_model_or_network(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Memory recall checks must not invoke a model or network")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(urllib.request, "build_opener", forbidden)
    results = recall["fixed_suite"](tmp_path / "fixture")
    assert len(results) == 7
    assert all(row["status"] == "passed" for row in results), results


def test_recall_rejects_answers_already_in_default_context(tmp_path, monkeypatch):
    original = PluginService.context_get
    def leaking(self, kind="self", conversation_id="default", query=None):
        result = original(self, kind, conversation_id, query)
        if query is None:
            result["injected_answer"] = "cedar-704"
        return result
    monkeypatch.setattr(PluginService, "context_get", leaking)
    results = recall["fixed_suite"](tmp_path / "fixture")
    assert results[0]["status"] == "failed"
    assert results[0]["checks"]["target_absent_from_default_context"] is False


def test_recall_rejects_empty_search_even_if_context_retrieves(tmp_path, monkeypatch):
    monkeypatch.setattr(PluginService, "memory_search", lambda *a, **k: dict(summary_nodes=[], raw_records=[], source_refs=[], raw_fallback=False))
    results = recall["fixed_suite"](tmp_path / "fixture")
    assert all(row["status"] == "failed" for row in results[:6])


def test_old_conversation_memory_reaches_reply_host(tmp_path):
    results = recall["fixed_suite"](tmp_path / "fixture")
    assert results[3]["checks"]["delivered_to_reply_host"] is True
    assert results[4]["checks"]["delivered_to_reply_host"] is True


def test_hidden_live_summary_cannot_mask_raw_recall(tmp_path):
    from datetime import datetime, timezone
    raw = RawMemory(tmp_path)
    record = raw.agent.append(recorded_at=datetime(2025, 9, 14, tzinfo=timezone.utc),
                              kind="execution_result", role="agent", text="hidden_needle_X9 answer-903")
    tree = TextTree("temporal", "temporal", [TreeNode("old-day", "旧条目",
        final_summary="已定稿的不相关摘要", live_summary="hidden_needle_X9",
        metadata={"summary_source_refs": [record.record_id]})])
    TextTreeStore(tmp_path / "trees/temporal.md", "temporal", "temporal").save(tree)
    result = FileTreeRetriever(tmp_path, raw_memory=raw).retrieve("hidden_needle_X9", memory_type="temporal")
    assert not result.summary_nodes
    assert result.raw_fallback and [r.record_id for r in result.raw_records] == [record.record_id]


@pytest.mark.parametrize("query,expected", [
    ("撰写开篇独立场景，通过对话呈现悬念和人物性格。", ("mixed",)),
    ("查找创作时写下的人物对话", ("mixed",)),
    ("我们聊过小说里的对话吗？", ("conversation",)),
    ("上次对话记录里我说过什么？", ("conversation",)),
])
def test_creative_dialogue_is_not_mistaken_for_chat_history(query, expected):
    assert MemoryRouter().route(query) == expected
