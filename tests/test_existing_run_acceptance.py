"""Legacy artifact reuse must never launch producers or fabricate success."""
import runpy
import subprocess
import urllib.request
from pathlib import Path

import pytest


legacy = runpy.run_path(str(Path(__file__).parents[1] / "scripts/verify_existing_run.py"))


def test_missing_finished_artifacts_fail_without_network_or_model(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Artifact-only acceptance attempted production execution")
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(urllib.request, "build_opener", forbidden)
    report = legacy["verify"](tmp_path)
    assert report["model_calls"] == 0 and report["production_rerun"] is False
    assert report["user_acceptance"] == "pending"
    assert all(r["status"] == "failed" for r in report["agent_acceptance"].values())


def test_recheck_preserves_user_scores(tmp_path):
    review = tmp_path / "user-review.md"
    review.write_text("用户已经填写的评分，不可覆盖。", encoding="utf-8")
    legacy["verify"](tmp_path)
    assert review.read_text(encoding="utf-8") == "用户已经填写的评分，不可覆盖。"
