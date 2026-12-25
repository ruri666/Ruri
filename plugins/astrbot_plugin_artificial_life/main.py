import asyncio
import base64
from contextlib import suppress
from pathlib import Path
from tempfile import TemporaryDirectory

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import File, Plain, Record
from astrbot.api.star import Context, Star, StarTools

from .bridge import Bridge


class ArtificialLifeBridge(Star):
    def __init__(self, context: Context, config: dict):
        super().__init__(context)
        self.config = config
        self.bridge = Bridge(StarTools.get_data_dir("astrbot_plugin_artificial_life") / "bridge.sqlite3",
                             config.get("service_url", "http://127.0.0.1:8771"), config.get("persona_id", "lindeng"))
        self.task = None
        self.voice_task = None

    async def initialize(self):
        self.task = asyncio.create_task(self.pump())
        self.voice_task = asyncio.create_task(self.pump_voice())

    async def send(self, session, text):
        return await self.context.send_message(session, MessageChain([Plain(text)]))

    async def send_voice(self, session, audio):
        if session not in self.sessions():
            return False
        platform = self.context.get_platform_inst(session.split(":", 1)[0])
        if platform and platform.meta().name == "weixin_oc":
            with TemporaryDirectory(prefix="life-speech-") as directory:
                wav = Path(directory) / "speech.wav"
                wav.write_bytes(audio)
                component = File(file=str(wav), name="语音回复.wav")
                return await self.context.send_message(session, MessageChain([component]))
        component = Record.fromBase64(base64.b64encode(audio).decode("ascii"))
        return await self.context.send_message(session, MessageChain([component]))

    def sessions(self):
        return set(self.config.get("allowed_sessions", [])) if self.config.get("enabled", False) else set()

    async def pump(self):
        while True:
            if self.config.get("enabled", False):
                try:
                    await self.bridge.poll(self.send, self.sessions(), voice_enabled=self.config.get("voice_replies", True))
                except Exception as exc:
                    # Do not log message bodies, account/session IDs or credentials.
                    logger.warning("Artificial Life transport retry: %s", type(exc).__name__)
            await asyncio.sleep(3)

    async def pump_voice(self):
        while True:
            if self.sessions() and self.config.get("voice_replies", True):
                try:
                    await self.bridge.poll_voice(self.bridge.synthesize, self.send_voice, self.sessions)
                except Exception as exc:
                    logger.warning("Artificial Life voice delivery: %s", type(exc).__name__)
            await asyncio.sleep(1)

    @filter.event_message_type(filter.EventMessageType.ALL, priority=100)
    async def receive(self, event: AstrMessageEvent):
        if not self.config.get("enabled", False):
            return
        session = event.unified_msg_origin
        if session not in self.config.get("allowed_sessions", []):
            return
        if event.get_platform_name() not in {"aiocqhttp", "weixin_oc", "wecom", "wecom_ai_bot"}:
            return
        if event.get_sender_id() == event.get_self_id():
            return
        if not event.is_private_chat() and not event.is_at_or_wake_command:
            return
        text = event.get_message_str().strip()
        records = [part for part in event.get_messages() if isinstance(part, Record)]
        if not text and not records:
            return
        message_id = getattr(event.message_obj, "message_id", None)
        if message_id is None or str(message_id) == "":
            logger.warning("Artificial Life ignored message without a stable platform ID")
            event.stop_event()
            return
        # Suppress AstrBot's own provider: only the existing life dialogue replies.
        event.stop_event()
        if self.bridge.received(session, str(message_id)):
            return
        if records:
            text = " ".join((getattr(record, "text", None) or "").strip() for record in records).strip() or text
        if text and session in self.sessions():
            self.bridge.enqueue(session, str(message_id), text, self.config.get("conversation_id") or None)

    async def terminate(self):
        for task in (self.task, self.voice_task):
            if task:
                task.cancel()
                with suppress(asyncio.CancelledError):
                    await task
        self.bridge.close()
