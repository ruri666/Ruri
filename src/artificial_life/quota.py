"""Read the signed-in Codex account's usage without starting a model turn."""
import json
import subprocess
import threading


def read_remaining(executable):
    with subprocess.Popen([executable, "app-server"], stdin=subprocess.PIPE,
                          stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                          creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)) as process:
        timeout = threading.Timer(15, process.kill)
        timeout.start()
        try:
            def request(number, method, params):
                message = {"id": number, "method": method, "params": params}
                process.stdin.write(json.dumps(message).encode() + b"\n")
                process.stdin.flush()
                for line in process.stdout:
                    response = json.loads(line)
                    if response.get("id") == number:
                        return response["result"]
                raise OSError("Codex quota probe closed")

            request(1, "initialize", {"clientInfo": {"name": "artificial_life", "version": "1"}})
            process.stdin.write(b'{"method":"initialized"}\n')
            limits = request(2, "account/rateLimits/read", None)["rateLimits"]
            return {key: 100 - limits[key]["usedPercent"] for key in ("primary", "secondary")}
        finally:
            timeout.cancel()
            process.kill()
