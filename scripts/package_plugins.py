"""Generate local installable plugin packages with an absolute Python path."""
import argparse
import json
import shutil
import sys
from pathlib import Path


def build(output: Path, connect: str | None = None, dsh_connect: str | None = None):
    root = Path(__file__).resolve().parents[1]
    arguments = ["-m", "artificial_life.mcp_server"]
    if connect:
        arguments += ["--connect", connect]
    for name in ("artificial-life", "dsh-artificial-life"):
        target = output / name
        shutil.copytree(root / "plugins" / name, target, dirs_exist_ok=True)
    config = {"mcpServers": {"artificial-life": {"command": sys.executable, "args": arguments}}}
    (output / "artificial-life" / ".mcp.json").write_text(json.dumps(config, indent=2), encoding="utf-8")
    portable = {"$schema": "https://agent-plugins.org/schemas/1.0.0/mcp.schema.json",
                "mcpServers": {"artificial-life": {"type": "stdio", "command": sys.executable, "args": arguments}}}
    (output / "artificial-life" / "mcp.json").write_text(json.dumps(portable, indent=2), encoding="utf-8")
    # JSON is a YAML subset: preserve exact paths and avoid shell quoting.
    patch = [{"insert": [{"id": "artificial-life-mcp", "name": "@deepseek-ai/dsh-mcp-client", "config": {
        "serverName": "artificial-life", "transport": "stdio", "command": sys.executable,
        "args": ["-m", "artificial_life.mcp_server", "--connect", dsh_connect] if dsh_connect else arguments, "failOnStartupError": True,
    }}]}]
    (output / "dsh-artificial-life" / "cordis.patch.yml").write_text(json.dumps(patch, indent=2), encoding="utf-8")
    marketplace = output / ".agents" / "plugins"
    marketplace.mkdir(parents=True, exist_ok=True)
    (marketplace / "marketplace.json").write_text(json.dumps({"name": "artificial-life-local", "plugins": [
        {"name": "artificial-life", "source": {"source": "local", "path": "./artificial-life"},
         "policy": {"installation": "AVAILABLE", "authentication": "ON_INSTALL"}, "category": "Productivity"}
    ]}, indent=2), encoding="utf-8")
    return output.resolve()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=Path("var/plugin-packages"))
    parser.add_argument("--connect", default="http://127.0.0.1:8771")
    parser.add_argument("--dsh-connect", default="http://127.0.0.1:8770")
    args = parser.parse_args()
    print(build(args.output, args.connect, args.dsh_connect))
