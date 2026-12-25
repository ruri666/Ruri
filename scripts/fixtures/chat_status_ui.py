"""Local browser fixture: real pending/commit/SSE paths, no model or life worker."""
import argparse
import json
from pathlib import Path

from artificial_life import PersistentLifeAgent, MockLLMProvider
from artificial_life.plugin import HarnessProvider, PluginService
from artificial_life.storage import atomic_write_json
from artificial_life.webui import AgentWebUIHandler, create_server, WebUIConfig


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("root", type=Path)
    parser.add_argument("--port", type=int, default=57078)
    args = parser.parse_args()
    service = PluginService(PersistentLifeAgent.initialize(args.root.resolve(), provider=HarnessProvider()))
    class FixtureHandler(AgentWebUIHandler):
        def do_POST(self):
            if self.path == "/fixture/complete":
                pending = service.state()["pending_turns"][0]
                service.call("dialogue_commit", {"turn_id":pending["turn_id"], "reply":"这是已提交的真实测试回复。"})
                self._send_json({"ok":True})
            elif self.path == "/fixture/direct":
                service.agent.provider = MockLLMProvider()
                self._send_json({"ok":True})
            elif self.path in {"/fixture/retrying", "/fixture/paused", "/fixture/waiting"}:
                atomic_write_json(service.agent.root / "state/lifecycle.json", {"dialogue":{"phase":self.path.rsplit("/",1)[1]}})
                self._send_json({"ok":True})
            else:
                super().do_POST()
    server = create_server(service, WebUIConfig(port=args.port, auto_heartbeat=False, title="异步状态测试夹具"))
    server.RequestHandlerClass = FixtureHandler
    try:
        print(f"http://127.0.0.1:{server.server_address[1]}/", flush=True)
        server.serve_forever()
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
