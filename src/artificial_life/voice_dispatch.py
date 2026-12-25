"""Client for the separately running Codex task dispatcher."""

import http.client
import json
from contextlib import closing


class VoiceDispatch:
    def __init__(self, port, token_file):
        self.port = port
        self.token = token_file.read_text(encoding="ascii").strip()
        if len(self.token) < 32:
            raise ValueError("Invalid voice dispatch service token")

    def request(self, path, payload, timeout, limit):
        body = json.dumps(payload, ensure_ascii=False).encode()
        try:
            with closing(http.client.HTTPConnection("127.0.0.1", self.port, timeout=timeout)) as conn:
                conn.request("POST", path, body, {"Content-Type": "application/json",
                             "Authorization": "Bearer " + self.token})
                response = conn.getresponse()
                if response.status != 200:
                    raise OSError("Voice dispatch service returned an error")
                data = response.read(limit + 1)
        except http.client.HTTPException as exc:
            raise OSError("Voice dispatch response interrupted") from exc
        if len(data) > limit:
            raise ValueError("Voice dispatch response too large")
        return data
