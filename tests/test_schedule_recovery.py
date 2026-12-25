"""Regression for the saved restart failure: rescheduled children must fit ancestors."""
from datetime import timedelta

from artificial_life.models import ScheduleBlock
from test_lifecycle import fixture


def test_routing_an_expired_child_persists_complete_parent_envelope(tmp_path):
    service, life, clock = fixture(tmp_path)
    life.tick()
    child = next(a for a in service.agent.activities.all() if a.parent_activity)
    parent_id = child.parent_activity
    old_parent = service.agent.runtime.schedule.get(parent_id).to_dict()
    clock.set(clock.now()+timedelta(hours=2))
    life._apply_route({"routing":{"action":"select", "activity_id":child.activity_id, "reason":"重启后选择旧活动"}},
                      {"route_candidates":[{"activity_id":child.activity_id}], "default_activity_id":child.activity_id})
    schedule = service.agent.runtime.plan_store.load_schedule()
    parent, selected = schedule.get(parent_id), schedule.get(child.activity_id)
    assert parent.start_at <= selected.start_at < selected.end_at <= parent.end_at
    assert parent.start_at.isoformat().replace("+00:00", "Z") == old_parent["start_at"]
    assert selected.end_at > clock.now()


def test_actual_window_extension_expands_all_ancestors(tmp_path):
    service, life, clock = fixture(tmp_path)
    life.tick()
    child = next(a for a in service.agent.activities.all() if a.parent_activity)
    parent = service.agent.runtime.schedule.get(child.parent_activity)
    grandparent = ScheduleBlock("outer-window", parent.goal_id, parent.start_at, parent.end_at)
    service.agent.runtime.schedule.add(grandparent)
    parent.metadata["parent_schedule_id"] = grandparent.id
    service.agent.runtime.plan_store.save_schedule(service.agent.runtime.schedule)
    clock.set(clock.now()+timedelta(days=5))
    life._ensure_window(child.activity_id, clock.now())
    schedule = service.agent.runtime.plan_store.load_schedule()
    inner, middle, outer = schedule.get(child.activity_id), schedule.get(parent.id), schedule.get(grandparent.id)
    assert outer.start_at <= middle.start_at <= inner.start_at
    assert inner.end_at <= middle.end_at <= outer.end_at
    assert outer.end_at > clock.now()


def test_selecting_future_child_early_keeps_its_siblings_in_parent(tmp_path):
    service, life, clock = fixture(tmp_path)
    life.tick()
    child = next(a for a in service.agent.activities.all() if a.parent_activity)
    blocks = service.agent.runtime.schedule.all()
    for block in blocks:
        if block.id == child.parent_activity or block.metadata.get("parent_schedule_id") == child.parent_activity:
            block.start_at += timedelta(days=1)
            block.end_at += timedelta(days=1)
    service.agent.runtime.plan_store.save_schedule(service.agent.runtime.schedule)
    parent_before = service.agent.runtime.schedule.get(child.parent_activity).to_dict()
    life._apply_route({"routing":{"action":"select", "activity_id":child.activity_id, "reason":"提前选取"}},
        {"route_candidates":[{"activity_id":child.activity_id}], "default_activity_id":child.activity_id})
    saved = service.agent.runtime.plan_store.load_schedule()
    parent = saved.get(child.parent_activity)
    assert parent.start_at == clock.now()
    assert parent.end_at.isoformat().replace("+00:00","Z") == parent_before["end_at"]
    for block in saved.all():
        if block.metadata.get("parent_schedule_id") == parent.id:
            assert parent.start_at <= block.start_at < block.end_at <= parent.end_at
