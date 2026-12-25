"""Local speech I/O shared by the web and messaging transports."""

import http.client
import json
import re
import subprocess
import time
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit


MAX_AUDIO = 8 * 1024 * 1024
VOICE_HOME = Path.home() / ".artificial-life"


def speech_segments(text):
    text = re.sub(r"```.*?(?:```|\Z)|~~~.*?(?:~~~|\Z)", "。", text, flags=re.S)
    text = re.sub(r"!?\[([^\]\n]*)\]\([^\n)]*\)", r"\1", text)
    text = re.sub(r"https?://[^\s<>，。！？；]+", "", text)
    text = re.sub(r"(?m)^\s*(?:#{1,6}|>|[-*+]|\d+[.)])\s+", "", text)
    text = re.sub(r"`|\*{1,3}|_{2,}|~~", "", text)
    parts = re.split(r"(?<=[。！？!?；;])|(?<=[.!?])\s+|\n+", text)
    batch = ""
    minimum = 10
    for part in parts:
        part = " ".join(part.split())
        if not any(char.isalnum() for char in part):
            continue
        if batch and len(batch) + len(part) > 90:
            yield batch
            batch = ""
            minimum = 24
        while len(part) > 140:
            cut = max(part.rfind(char, 60, 140) for char in "，、,：: ")
            cut = cut + 1 if cut >= 0 else 140
            yield part[:cut].strip()
            part = part[cut:].lstrip()
            minimum = 24
        batch = f"{batch} {part}".strip()
        if len(batch) >= minimum:
            yield batch
            batch = ""
            minimum = 24
    if batch:
        yield batch


def transcode(audio, *options):
    command = ["ffmpeg", "-hide_banner", "-loglevel", "error", "-nostdin",
               "-protocol_whitelist", "pipe"]
    command += ["-i", "pipe:0", "-map", "0:a:0", "-t", "90", *options, "pipe:1"]
    try:
        result = subprocess.run(command, input=audio, capture_output=True, timeout=20,
                                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise OSError("本机 FFmpeg 无法解码音频") from exc
    if result.returncode or not result.stdout:
        raise ValueError("录音格式无法解码或没有音轨")
    return result.stdout


class LocalSpeech:
    def __init__(self, directory=VOICE_HOME):
        self.directory = directory

    def synthesize(self, text):
        # The installed Genie Chinese frontend returns an empty final for 嗯 in tone sandhi.
        text = text.replace("嗯", "恩")
        try:
            settings = json.loads((self.directory / "voice-dispatch/settings.json").read_text(encoding="utf-8-sig"))
            config = settings["tts"]
            url = urlsplit(config["url"])
            if url.scheme != "http" or url.hostname != "127.0.0.1" or url.username or url.query or url.fragment:
                raise ValueError("Expected a local Genie-TTS endpoint")
            token = json.loads(Path(config["credentials_file"]).read_text(encoding="utf-8-sig"))["token"]
            body = json.dumps({"input": text, "model": config["model"], "voice": config["voice"],
                               "response_format": "wav"}, ensure_ascii=False).encode()
            deadline = time.monotonic() + 45
            while True:
                with closing(http.client.HTTPConnection("127.0.0.1", url.port, timeout=60)) as conn:
                    conn.request("POST", url.path, body, {"Content-Type": "application/json",
                                                        "Authorization": "Bearer " + token})
                    response = conn.getresponse()
                    if response.status == 200:
                        audio = response.read(MAX_AUDIO + 1)
                        break
                    if response.status != 429 or time.monotonic() >= deadline:
                        raise OSError("Genie-TTS 请求失败")
                time.sleep(0.3)
        except (OSError, ValueError, KeyError, TypeError, http.client.HTTPException) as exc:
            raise OSError("Genie-TTS 暂不可用，请检查本机服务") from exc
        if not 44 < len(audio) <= MAX_AUDIO or audio[:4] != b"RIFF" or audio[8:12] != b"WAVE":
            raise OSError("Genie-TTS 返回了无效音频")
        return audio
