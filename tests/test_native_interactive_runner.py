"""Runner integration: no real model or platform credentials are used."""
import json
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest


def free_port():
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


def test_chat_page_configures_models_and_controls_only_autonomy(tmp_path):
    repo = Path(__file__).parents[1]
    out = tmp_path / "run"
    port = free_port()
    # Python is deliberately NOT a Codex executable: the autonomous child exits
    # with an error. This must not stop the other channel or the whole service.
    # Skip opening a real browser from the automated test.
    command = [sys.executable, "-c",
               "import runpy, sys, webbrowser; webbrowser.open = lambda url: None; "
               "sys.path.insert(0, 'src'); import artificial_life.lifecycle as lifecycle; "
               "lifecycle.read_remaining = lambda _: dict(primary=80, secondary=80); "
               "runpy.run_path(sys.argv.pop(1), run_name='__main__')",
               str(repo / "scripts/run_codex_native_trial.py"), "--panel",
               "--root", str(tmp_path / "data"), "--output", str(out),
               "--persona-id", "test-persona", "--persona", "An isolated transport test persona.",
               "--dispatch-directory", str(tmp_path/"dispatch"), "--codex", sys.executable, "--port", str(port)]
    process = subprocess.Popen(command, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    base = f"http://127.0.0.1:{port}"

    def post(path, fields):
        request = Request(base + path, data=json.dumps(fields).encode(),
                          headers={"Content-Type": "application/json"})
        with urlopen(request, timeout=3) as response:
            return json.load(response)

    def configure(model_a, model_c):
        return post("/api/models", {"model_a": model_a, "model_c": model_c, "effort_a": "low", "effort_c": "high"})

    def control(action):
        return post("/api/tools/call", {"name": "lifecycle_control", "arguments": {"action": action}})

    try:
        process.stdout.readline()  # The runner prints its URL after binding.
        with urlopen(base, timeout=3) as response:
            page = response.read().decode("utf-8")
        assert 'id="message-form"' in page and 'name="model_a"' in page and 'name="model_c"' in page
        assert '<select name="model_a"' in page and '<select name="model_c"' in page
        preferences = re.search(r'id="preferences-frame"[^>]*data-src="([^"]+)"', page)[1]
        with urlopen(preferences, timeout=3) as response:
            assert f"frame-ancestors {base}" in response.headers["Content-Security-Policy"]
            assert 'id="settings"' in response.read().decode("utf-8")
        with urlopen(base + "/api/models", timeout=3) as response:
            models = json.load(response)
        with urlopen(preferences + "/api/models", timeout=3) as response:
            assert json.load(response) == models
        assert not list(out.glob("jobs/*"))
        assert not (out / "trial.json").exists()
        with pytest.raises(HTTPError) as error:
            configure("", "chosen-a")
        assert error.value.code == 400
        assert not (out / "trial.json").exists()

        assert configure("chosen-a", "chosen-c")["ok"]
        with urlopen(base + "/api/health", timeout=3) as response:
            life = json.load(response)["lifecycle"]
        assert life["phase"] == "paused" and not life["enabled"] and life["dialogue"]["enabled"]
        assert not list(out.glob("jobs/*"))
        assert control("resume")["enabled"]
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if list(out.glob("jobs/*/final-state.json")):
                break
            assert process.poll() is None
            time.sleep(.1)
        states = list(out.glob("jobs/*/final-state.json"))
        assert states, "Expected a real child process exit receipt"
        receipt = json.loads(states[0].read_text(encoding="utf-8"))
        assert receipt["status"] == "failed"
        child_command = json.loads(states[0].with_name("command.json").read_text(encoding="utf-8"))
        assert child_command["role"] == "A" and child_command["model"] == "chosen-a"
        assert child_command["reasoning_effort"] == "low" and "--output-schema" in child_command["argv"]
        assert process.poll() is None
        assert not (out / "final.json").exists()
        with urlopen(f"http://127.0.0.1:{port}/api/personas", timeout=3) as response:
            personas = json.load(response)
        assert personas["active"] == "test-persona"
        assert any(p["id"] == "test-persona" for p in personas["personas"])
        with urlopen(f"http://127.0.0.1:{port}/api/health", timeout=3) as response:
            health = json.load(response)
        assert health["lifecycle"]["dialogue"]["worker_running"]
        assert health["lifecycle"]["dialogue"]["enabled"]
        assert health["lifecycle"]["execution"]["models"]["C"] == {"model": "chosen-c", "reasoning_effort": "high"}
        paused = control("pause")
        assert not paused["enabled"] and paused["dialogue"]["enabled"]
        assert configure("next-a", "next-c")["ok"]
        with urlopen(base + "/api/health", timeout=3) as response:
            life = json.load(response)["lifecycle"]
        assert not life["enabled"] and life["dialogue"]["enabled"]
        assert life["execution"]["models"]["A"]["model"] == "next-a"
        saved = tmp_path / "data" / "config" / "codex-models.json"
        assert json.loads(saved.read_text(encoding="utf-8"))["C"]["model"] == "next-c"
    finally:
        out.mkdir(exist_ok=True)
        (out / "STOP").touch()
        try:
            process.wait(timeout=20)
        except subprocess.TimeoutExpired:
            process.kill()
            process.wait(timeout=5)
