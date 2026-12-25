import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from server import Dispatch


class DispatchTest(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name)
        self.config = {"cwd": folder.name}
        self.service = Dispatch(self.path, self.config)
        catalog = patch("server.projects", return_value=[dict(id="music", name="音乐", cwd=folder.name)])
        catalog.start()
        self.addCleanup(catalog.stop)
        self.key = "a" * 64

    def command(self, op, owner="user/a", **fields):
        return self.service.manage(dict(owner=owner, key=self.key, op=op, project_id="music", **fields))

    def test_restart_and_ownership(self):
        args = dict(title="项目", text="检查文档")
        first = self.command("new", **args)
        self.assertEqual(first, self.command("new", **args))
        with self.assertRaises(ValueError):
            self.command("new", title="项目", text="另一件事")
        with self.assertRaises(ValueError):
            self.command("cancelled", "life/a")
        self.assertEqual([], self.command("list", "user/b")["tasks"])
        self.service.update(self.key, "running", thread_id="thread", turn_id="turn")
        self.service = Dispatch(self.path, self.config)
        self.assertEqual("uncertain", self.command("get")["state"])
        self.assertEqual("codex://threads/thread", self.command("get")["chat_url"])

    def test_controls_and_evidence(self):
        self.command("new", title="project", text="work")
        self.command("paused")
        self.command("resume")
        self.service.update(self.key, "running", thread_id="thread")
        self.service.update(self.key, plan=[{"step": "verify", "status": "pending"}])
        self.command("steer", text="new direction")
        self.assertEqual("pending", self.command("get")["plan"][0]["status"])
        self.service.update(self.key, "completed")
        self.assertIn("new direction", self.command("get")["blocker"])
        self.command("ended")
        with self.assertRaises(ValueError):
            self.command("resume")

    def test_project_root_and_multiple_chats(self):
        for key in ("a" * 64, "b" * 64):
            self.key = key
            receipt = self.command("new", title="鼓组", text="work", resources=["file:beat.mid"])
            self.assertEqual(receipt["project_id"], "music")
        rows = self.command("list")["tasks"]
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["resources"], rows[1]["resources"])
        with self.assertRaises(ValueError):
            self.service.manage(
                dict(owner="user/a", op="new", key="c" * 64, project_id="missing", text="work", title="x")
            )

    def test_deadline(self):
        until = datetime.now(timezone.utc) + timedelta(seconds=60)
        self.command("new", title="report", text="work", continuous=True, until=until.isoformat())
        self.service.update(self.key, "completed", result="first")
        self.assertEqual("queued", self.command("get")["state"])
        with patch("server.time.time", return_value=until.timestamp()):
            self.service.update(self.key, "completed", result="last")
        self.assertEqual("expired", self.command("get")["state"])
        self.assertEqual("last", self.command("get")["result"])
