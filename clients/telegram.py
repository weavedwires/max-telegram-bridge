from __future__ import annotations

import logging
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.types import (
    Message as TgMessage,
    BufferedInputFile,
    InputMediaPhoto,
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


class TelegramClient(UnifiedClient):
    def __init__(self, token: str, temp_dir: Path) -> None:
        super().__init__()
        self.bot = Bot(token=token)
        self.dp = Dispatcher()
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)

        @self.dp.message()
        async def handler(message: TgMessage) -> None:
            unified = await self._to_unified(message)
            if unified and self._on_message:
                await self._on_message(unified)

    async def connect(self) -> None:
        me = await self.bot.get_me()
        logger.info("Telegram bot connected: @%s (id=%s)", me.username, me.id)

    async def start_polling(self) -> None:
        await self.dp.start_polling(self.bot)

    async def _to_unified(self, msg: TgMessage) -> UnifiedMessage | None:
        if not msg.from_user:
            return None

        text = msg.text or msg.caption or ""
        sender_name = msg.from_user.full_name
        source_chat_id = msg.chat.id

        photos: list[UnifiedPhoto] = []
        video: UnifiedVideo | None = None
        voice: UnifiedVoice | None = None
        video_note: UnifiedVideoNote | None = None
        document: UnifiedDocument | None = None

        if msg.photo:
            for i, photo in enumerate(msg.photo):
                path = self.temp_dir / f"{msg.message_id}_photo_{i}.jpg"
                buf = await self.bot.download(photo)
                path.write_bytes(buf.read())
                photos.append(
                    UnifiedPhoto(
                        file_id=photo.file_id,
                        path=path,
                        width=photo.width,
                        height=photo.height,
                    )
                )

        elif msg.video:
            path = self.temp_dir / f"{msg.message_id}_video.mp4"
            buf = await self.bot.download(msg.video)
            path.write_bytes(buf.read())
            video = UnifiedVideo(
                file_id=msg.video.file_id,
                path=path,
                duration=msg.video.duration,
                width=msg.video.width,
                height=msg.video.height,
            )

        elif msg.voice:
            path = self.temp_dir / f"{msg.message_id}_voice.ogg"
            buf = await self.bot.download(msg.voice)
            path.write_bytes(buf.read())
            voice = UnifiedVoice(
                file_id=msg.voice.file_id,
                path=path,
                duration=msg.voice.duration,
            )

        elif msg.video_note:
            path = self.temp_dir / f"{msg.message_id}_video_note.mp4"
            buf = await self.bot.download(msg.video_note)
            path.write_bytes(buf.read())
            video_note = UnifiedVideoNote(
                file_id=msg.video_note.file_id,
                path=path,
                duration=msg.video_note.duration,
                length=msg.video_note.length,
            )

        elif msg.document:
            file_name = msg.document.file_name or "file"
            ext = Path(file_name).suffix or ".bin"
            path = self.temp_dir / f"{msg.message_id}_doc{ext}"
            buf = await self.bot.download(msg.document)
            path.write_bytes(buf.read())
            document = UnifiedDocument(
                file_id=msg.document.file_id,
                path=path,
                file_name=file_name,
                mime_type=msg.document.mime_type,
            )

        elif msg.audio:
            path = self.temp_dir / f"{msg.message_id}_audio.mp3"
            buf = await self.bot.download(msg.audio)
            path.write_bytes(buf.read())
            voice = UnifiedVoice(
                file_id=msg.audio.file_id,
                path=path,
                duration=msg.audio.duration,
            )

        return UnifiedMessage(
            text=text,
            sender_name=sender_name,
            source_chat_id=source_chat_id,
            platform="telegram",
            photos=photos,
            video=video,
            voice=voice,
            video_note=video_note,
            document=document,
        )

    async def send(self, chat_id: int, msg: UnifiedMessage) -> None:
        caption = (
            f"[{msg.sender_name}]: {msg.text}"
            if msg.text
            else f"[{msg.sender_name}]"
        )

        if msg.photos:
            if len(msg.photos) == 1:
                p = msg.photos[0]
                await self.bot.send_photo(
                    chat_id,
                    photo=BufferedInputFile(p.path.read_bytes(), "photo.jpg"),
                    caption=caption,
                )
            else:
                media = []
                for i, p in enumerate(msg.photos):
                    media.append(
                        InputMediaPhoto(
                            media=BufferedInputFile(
                                p.path.read_bytes(), f"photo_{i}.jpg"
                            ),
                            caption=caption if i == 0 else None,
                        )
                    )
                await self.bot.send_media_group(chat_id, media=media)

        elif msg.video:
            await self.bot.send_video(
                chat_id,
                video=BufferedInputFile(msg.video.path.read_bytes(), "video.mp4"),
                caption=caption,
            )

        elif msg.voice:
            await self.bot.send_voice(
                chat_id,
                voice=BufferedInputFile(msg.voice.path.read_bytes(), "voice.ogg"),
            )

        elif msg.video_note:
            await self.bot.send_video_note(
                chat_id,
                video_note=BufferedInputFile(
                    msg.video_note.path.read_bytes(), "video_note.mp4"
                ),
            )

        elif msg.document:
            file_name = msg.document.file_name or "file"
            await self.bot.send_document(
                chat_id,
                document=BufferedInputFile(
                    msg.document.path.read_bytes(), file_name
                ),
                caption=caption,
            )

        else:
            await self.bot.send_message(chat_id, text=caption)
