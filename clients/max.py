from __future__ import annotations

import logging
from pathlib import Path

from pyromax import Dispatcher as MaxDispatcher, MaxApi
from pyromax.models import (
    Message as MaxMessage,
    PhotoAttachment,
    VideoAttachment,
    VoiceAttachment,
    VideoNoteAttachment,
    FileAttachment,
    Contact,
)

from clients.base import UnifiedClient
from models import (
    UnifiedDocument,
    UnifiedMessage,
    UnifiedPhoto,
    UnifiedVideo,
    UnifiedVideoNote,
    UnifiedVoice,
)

logger = logging.getLogger(__name__)


class MaxClient(UnifiedClient):
    def __init__(self, token: str, temp_dir: Path) -> None:
        super().__init__()
        self.token = token
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        self.dp = MaxDispatcher()
        self.api: MaxApi | None = None

        @self.dp.message()
        async def handler(message: MaxMessage, max_api: MaxApi) -> None:
            unified = await self._to_unified(message, max_api)
            if unified and self._on_message:
                await self._on_message(unified)

    async def connect(self) -> None:
        self.api = await MaxApi(token=self.token)
        me = self.api.me
        if me and me.contact:
            name = f"{me.contact.first_name} {me.contact.last_name}".strip()
            logger.info("MAX client connected: %s (id=%s)", name, me.contact.id)
        else:
            logger.info("MAX client connected")

    async def start_polling(self) -> None:
        if not self.api:
            raise RuntimeError("MaxClient.connect() must be called first")
        await self.dp.start_polling(max_api=self.api)

    async def _to_unified(
        self, msg: MaxMessage, max_api: MaxApi
    ) -> UnifiedMessage | None:
        sender_name = self._resolve_sender_name(msg, max_api)
        text = msg.text or ""

        photos: list[UnifiedPhoto] = []
        video: UnifiedVideo | None = None
        voice: UnifiedVoice | None = None
        video_note: UnifiedVideoNote | None = None
        document: UnifiedDocument | None = None

        for i, attach in enumerate(msg.attaches or []):
            if isinstance(attach, PhotoAttachment):
                data, _ = await max_api.download_file(attach)
                if data:
                    path = self.temp_dir / f"{msg.message_id}_photo_{i}.jpg"
                    path.write_bytes(data)
                    photos.append(
                        UnifiedPhoto(
                            file_id=str(getattr(attach, "photo_id", i)),
                            path=path,
                            width=getattr(attach, "width", None),
                            height=getattr(attach, "height", None),
                        )
                    )

            elif isinstance(attach, VideoAttachment):
                data, _ = await max_api.download_file(attach)
                if data:
                    path = self.temp_dir / f"{msg.message_id}_video.mp4"
                    path.write_bytes(data)
                    video = UnifiedVideo(
                        file_id=str(getattr(attach, "video_id", 0)),
                        path=path,
                        duration=getattr(attach, "duration", None),
                        width=getattr(attach, "width", None),
                        height=getattr(attach, "height", None),
                    )

            elif isinstance(attach, VoiceAttachment):
                data, _ = await max_api.download_file(attach)
                if data:
                    path = self.temp_dir / f"{msg.message_id}_voice.ogg"
                    path.write_bytes(data)
                    voice = UnifiedVoice(
                        file_id=str(getattr(attach, "audio_id", 0)),
                        path=path,
                    )

            elif isinstance(attach, VideoNoteAttachment):
                data, _ = await max_api.download_file(attach)
                if data:
                    path = self.temp_dir / f"{msg.message_id}_video_note.mp4"
                    path.write_bytes(data)
                    video_note = UnifiedVideoNote(
                        file_id="0",
                        path=path,
                    )

            elif isinstance(attach, FileAttachment):
                data, _ = await max_api.download_file(attach)
                if data:
                    file_name = getattr(attach, "name", None) or "file"
                    ext = Path(file_name).suffix or ".bin"
                    path = self.temp_dir / f"{msg.message_id}_doc{ext}"
                    path.write_bytes(data)
                    document = UnifiedDocument(
                        file_id=str(getattr(attach, "file_id", 0)),
                        path=path,
                        file_name=file_name,
                    )

        return UnifiedMessage(
            text=text,
            sender_name=sender_name,
            source_chat_id=msg.chat_id,
            platform="max",
            photos=photos,
            video=video,
            voice=voice,
            video_note=video_note,
            document=document,
        )

    def _resolve_sender_name(self, msg: MaxMessage, max_api: MaxApi) -> str:
        if not msg.sender_id:
            return "Unknown"
        contact = max_api.users.get(msg.sender_id)
        if contact:
            return self._contact_full_name(contact)
        return f"User {msg.sender_id}"

    @staticmethod
    def _contact_full_name(contact: Contact) -> str:
        name = f"{contact.first_name} {contact.last_name}".strip()
        return name or f"User {contact.id}"

    async def send(self, chat_id: int, msg: UnifiedMessage) -> None:
        assert self.api is not None

        text = (
            f"[{msg.sender_name}]: {msg.text}"
            if msg.text
            else f"[{msg.sender_name}]"
        )

        attaches = []

        for p in msg.photos:
            result = await self.api.upload_file(
                data=p.path.read_bytes(), typeof=PhotoAttachment
            )
            attaches.extend(result)

        if msg.video:
            result = await self.api.upload_file(
                data=msg.video.path.read_bytes(), typeof=VideoAttachment
            )
            attaches.extend(result)

        elif msg.voice:
            result = await self.api.upload_file(
                data=msg.voice.path.read_bytes(), typeof=VoiceAttachment
            )
            attaches.extend(result)

        elif msg.video_note:
            result = await self.api.upload_file(
                data=msg.video_note.path.read_bytes(), typeof=VideoNoteAttachment
            )
            attaches.extend(result)

        elif msg.document:
            result = await self.api.upload_file(
                data=msg.document.path.read_bytes(), typeof=FileAttachment
            )
            attaches.extend(result)

        await self.api.send_message(
            chat_id=chat_id,
            text=text,
            attaches=attaches if attaches else None,
        )
