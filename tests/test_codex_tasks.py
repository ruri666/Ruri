from artificial_life.codex_tasks import Tasks, task_instructions, is_task_request


def test_only_current_user_and_known_projects_can_authorize(tmp_path, monkeypatch):
    tasks = Tasks(tmp_path, tmp_path, 8773)
    calls = []

    def call(owner, op, **fields):
        calls.append((owner, op, fields))
        return {"state": "queued", "project_name": "test"}

    monkeypatch.setattr(tasks, "call", call)
    request = dict(conversation_id="home", kind="reply", message="task:研究记忆。再写首歌。取消", task_instructions=["研究记忆。再写首歌。"], source_id="r1", tasks=[])

    def action(quote, op="new"):
        return dict(
            op=op,
            key="a" * 64,
            project_id="",
            project_name=quote,
            title=quote,
            text=quote,
            quote=quote,
            resources=[],
            continuous=False,
            until="",
        )

    result = dict(
        reply="收到",
        actions=[action("研究记忆"), action("再写首歌"), action("取消"), action("再写首歌", "cancelled")],
    )
    tasks.apply(request, result)
    assert len(calls) == 2
    assert calls[0][2]["key"] != calls[1][2]["key"]
    assert calls[0][0] not in (tasks.owner(), tasks.owner("another"))
    assert "actions" not in result


def test_prefix_per_message_only():
    assert task_instructions(["帮我做", "例如 task:写歌", "示例\ntask:写歌", "task:  "]) == []
    commands = task_instructions(["闲聊", " Task： 写歌\n四行", "task:继续"])
    assert commands == ["写歌\n四行", "继续"]
    request = dict(kind="reply", task_instructions=commands)
    assert is_task_request(request)
    assert not is_task_request(dict(request, task_dispatch={}))
    assert not is_task_request(dict(kind="reply", message="继续"))


def test_transcript_keeps_content_and_archive():
    from artificial_life.continuity import dialogue_input
    row = dict(at="2026-12-17T08:00:00+08:00", user="暗号", reply="青柠", id="private-id")
    view = dict(exchanges=[row], earlier=dict(summary="以前", source_refs=["private-id"]))
    request = dict(context=dict(working=dict(continuous_dialogue=view)), source_id="private-id")
    data = dialogue_input(request)
    assert "private-id" not in str(data)
    assert "以前" in str(data) and "青柠" in str(data)
    assert request["context"]["working"]["continuous_dialogue"]["exchanges"][0]["id"] == "private-id"
