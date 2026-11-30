from __future__ import annotations

import logging
import traceback
from pathlib import Path

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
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
    def __init__(self, token: str, temp_dir: Path, proxy: str | None = None) -> None:
        super().__init__()
        logger.debug("Initializing TelegramClient...")
        logger.debug("  token: %s...%s", token[:6], token[-4:])
        if not proxy:
            logger.debug("  proxy: none (direct connection)")
            self.bot = Bot(token=token)
        else:
            logger.debug("  proxy: %s", proxy)
            session = AiohttpSession(proxy=proxy)
            self.bot = Bot(token=token, session=session)
        self.dp = Dispatcher()
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("  temp_dir: %s", self.temp_dir)

        @self.dp.message()
        async def handler(message: TgMessage) -> None:
            logger.debug(
                "TG INCOMING: chat=%s user=%s msg_id=%s content_type=%s",
                message.chat.id,
                message.from_user.id if message.from_user else "???",
                message.message_id,
                message.content_type,
            )
            try:
                unified = await self._to_unified(message)
                if unified is None:
                    logger.warning(
                        "TG: message msg_id=%s dropped", message.message_id
                    )
                    return
                if self._on_message is None:
                    logger.warning("TG: no on_message callback registered, skipping")
                    return
                logger.debug(
                    "TG: forwarding to bridge: sender=%s text=%r photos=%d video=%s voice=%s doc=%s",
                    unified.sender_name,
                    unified.text[:50] if unified.text else "",
                    len(unified.photos),
                    unified.video is not None,
                    unified.voice is not None,
                    unified.document is not None,
                )
                await self._on_message(unified)
            except Exception:
                logger.error(
                    "TG: failed to handle incoming message msg_id=%s\n%s",
                    message.message_id,
                    traceback.format_exc(),
                )
                logger.warning(
                    "TG: dropping msg_id=%s (polling continues)", message.message_id
                )

        logger.info("Telegram client initialized")

    async def connect(self) -> None:
        logger.info("Connecting to Telegram...")
        try:
            me = await self.bot.get_me()
            logger.info("Telegram connected as: @%s (id=%s)", me.username, me.id)
        except Exception:
            logger.error("Telegram connect FAILED:\n%s", traceback.format_exc())
            raise

    async def start_polling(self) -> None:
        logger.info("Telegram polling started")
        try:
            await self.dp.start_polling(self.bot)
        except Exception:
            logger.error("Telegram polling crashed:\n%s", traceback.format_exc())
            raise

    async def _to_unified(self, msg: TgMessage) -> UnifiedMessage | None:
        if not msg.from_user:
            logger.warning("TG: message %s has no from_user, dropping", msg.message_id)
            return None

        text = msg.text or msg.caption or ""
        sender_name = msg.from_user.full_name
        source_chat_id = msg.chat.id

        logger.debug(
            "TG: converting msg_id=%s from @%s (id=%s) in chat=%s text=%r",
            msg.message_id,
            msg.from_user.username,
            msg.from_user.id,
            source_chat_id,
            text[:50],
        )

        photos: list[UnifiedPhoto] = []
        video: UnifiedVideo | None = None
        voice: UnifiedVoice | None = None
        video_note: UnifiedVideoNote | None = None
        document: UnifiedDocument | None = None

        if msg.photo:
            largest = max(
                msg.photo, key=lambda p: p.file_size or 0
            )
            path = self.temp_dir / f"tg_{msg.message_id}_photo.jpg"
            logger.debug(
                "TG: msg has %d photo size(s), using largest file_id=%s size=%s -> %s",
                len(msg.photo),
                largest.file_id[:20],
                largest.file_size,
                path,
            )
            try:
                buf = await self.bot.download(largest)
                data = buf.read()
                path.write_bytes(data)
                logger.debug(
                    "TG: photo saved: %d bytes -> %s", len(data), path
                )
            except Exception:
                logger.error(
                    "TG: FAILED to download photo file_id=%s\n%s",
                    largest.file_id[:20],
                    traceback.format_exc(),
                )
            else:
                photos.append(
                    UnifiedPhoto(
                        file_id=largest.file_id,
                        path=path,
                        width=largest.width,
                        height=largest.height,
                    )
                )

        elif msg.video:
            logger.debug(
                "TG: msg has video file_id=%s duration=%s",
                msg.video.file_id[:20],
                msg.video.duration,
            )
            path = self.temp_dir / f"tg_{msg.message_id}_video.mp4"
            try:
                buf = await self.bot.download(msg.video)
                data = buf.read()
                path.write_bytes(data)
                logger.debug("TG: video saved: %d bytes -> %s", len(data), path)
            except Exception:
                logger.error(
                    "TG: FAILED to download video file_id=%s\n%s",
                    msg.video.file_id[:20],
                    traceback.format_exc(),
                )
            else:
                video = UnifiedVideo(
                    file_id=msg.video.file_id,
                    path=path,
                    duration=msg.video.duration,
                    width=msg.video.width,
                    height=msg.video.height,
                )

        elif msg.voice:
            logger.debug(
                "TG: msg has voice file_id=%s duration=%s",
                msg.voice.file_id[:20],
                msg.voice.duration,
            )
            path = self.temp_dir / f"tg_{msg.message_id}_voice.ogg"
            try:
                buf = await self.bot.download(msg.voice)
                data = buf.read()
                path.write_bytes(data)
                logger.debug("TG: voice saved: %d bytes -> %s", len(data), path)
            except Exception:
                logger.error(
                    "TG: FAILED to download voice file_id=%s\n%s",
                    msg.voice.file_id[:20],
                    traceback.format_exc(),
                )
            else:
                voice = UnifiedVoice(
                    file_id=msg.voice.file_id,
                    path=path,
                    duration=msg.voice.duration,
                )

        elif msg.video_note:
            logger.debug(
                "TG: msg has video_note file_id=%s duration=%s",
                msg.video_note.file_id[:20],
                msg.video_note.duration,
            )
            path = self.temp_dir / f"tg_{msg.message_id}_video_note.mp4"
            try:
                buf = await self.bot.download(msg.video_note)
                data = buf.read()
                path.write_bytes(data)
                logger.debug(
                    "TG: video_note saved: %d bytes -> %s", len(data), path
                )
            except Exception:
                logger.error(
                    "TG: FAILED to download video_note file_id=%s\n%s",
                    msg.video_note.file_id[:20],
                    traceback.format_exc(),
                )
            else:
                video_note = UnifiedVideoNote(
                    file_id=msg.video_note.file_id,
                    path=path,
                    duration=msg.video_note.duration,
                    length=msg.video_note.length,
                )

        elif msg.document:
            file_name = msg.document.file_name or "file"
            ext = Path(file_name).suffix or ".bin"
            logger.debug(
                "TG: msg has document file_id=%s name=%s mime=%s",
                msg.document.file_id[:20],
                file_name,
                msg.document.mime_type,
            )
            path = self.temp_dir / f"tg_{msg.message_id}_doc{ext}"
            try:
                buf = await self.bot.download(msg.document)
                data = buf.read()
                path.write_bytes(data)
                logger.debug(
                    "TG: document saved: %d bytes -> %s", len(data), path
                )
            except Exception:
                logger.error(
                    "TG: FAILED to download document file_id=%s\n%s",
                    msg.document.file_id[:20],
                    traceback.format_exc(),
                )
            else:
                document = UnifiedDocument(
                    file_id=msg.document.file_id,
                    path=path,
                    file_name=file_name,
                    mime_type=msg.document.mime_type,
                )

        elif msg.audio:
            logger.debug(
                "TG: msg has audio file_id=%s duration=%s",
                msg.audio.file_id[:20],
                msg.audio.duration,
            )
            path = self.temp_dir / f"tg_{msg.message_id}_audio.mp3"
            try:
                buf = await self.bot.download(msg.audio)
                data = buf.read()
                path.write_bytes(data)
                logger.debug("TG: audio saved: %d bytes -> %s", len(data), path)
            except Exception:
                logger.error(
                    "TG: FAILED to download audio file_id=%s\n%s",
                    msg.audio.file_id[:20],
                    traceback.format_exc(),
                )
            else:
                voice = UnifiedVoice(
                    file_id=msg.audio.file_id,
                    path=path,
                    duration=msg.audio.duration,
                )

        else:
            logger.debug("TG: text-only message")

        result = UnifiedMessage(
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
        logger.debug("TG: unified conversion done for msg_id=%s", msg.message_id)
        return result

    async def send(self, chat_id: int, msg: UnifiedMessage) -> None:
        caption = (
            f"[{msg.sender_name}]: {msg.text}"
            if msg.text
            else f"[{msg.sender_name}]"
        )
        logger.debug(
            "TG SEND: chat=%s caption=%r photos=%d video=%s voice=%s vnote=%s doc=%s",
            chat_id,
            caption[:60],
            len(msg.photos),
            msg.video is not None,
            msg.voice is not None,
            msg.video_note is not None,
            msg.document is not None,
        )

        try:
            if msg.photos:
                if len(msg.photos) == 1:
                    logger.debug("TG SEND: sending 1 photo to chat=%s", chat_id)
                    p = msg.photos[0]
                    await self.bot.send_photo(
                        chat_id,
                        photo=BufferedInputFile(p.path.read_bytes(), "photo.jpg"),
                        caption=caption,
                    )
                else:
                    logger.debug(
                        "TG SEND: sending %d photos as media_group to chat=%s",
                        len(msg.photos),
                        chat_id,
                    )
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
                logger.debug("TG SEND: sending video to chat=%s", chat_id)
                await self.bot.send_video(
                    chat_id,
                    video=BufferedInputFile(
                        msg.video.path.read_bytes(), "video.mp4"
                    ),
                    caption=caption,
                )

            elif msg.voice:
                logger.debug("TG SEND: sending voice to chat=%s", chat_id)
                await self.bot.send_voice(
                    chat_id,
                    voice=BufferedInputFile(
                        msg.voice.path.read_bytes(), "voice.ogg"
                    ),
                )

            elif msg.video_note:
                logger.debug("TG SEND: sending video_note to chat=%s", chat_id)
                await self.bot.send_video_note(
                    chat_id,
                    video_note=BufferedInputFile(
                        msg.video_note.path.read_bytes(), "video_note.mp4"
                    ),
                )

            elif msg.document:
                file_name = msg.document.file_name or "file"
                logger.debug(
                    "TG SEND: sending document '%s' to chat=%s", file_name, chat_id
                )
                await self.bot.send_document(
                    chat_id,
                    document=BufferedInputFile(
                        msg.document.path.read_bytes(), file_name
                    ),
                    caption=caption,
                )

            else:
                logger.debug("TG SEND: sending text to chat=%s", chat_id)
                await self.bot.send_message(chat_id, text=caption)

            logger.debug("TG SEND: SUCCESS to chat=%s", chat_id)

        except Exception:
            logger.error(
                "TG SEND: FAILED to chat=%s\n%s", chat_id, traceback.format_exc()
            )
            raise

    async def send_text(self, chat_id: int, text: str) -> None:
        logger.debug("TG SEND TEXT: chat=%s text=%r", chat_id, text[:60])
        try:
            await self.bot.send_message(chat_id, text=text)
        except Exception:
            logger.error(
                "TG SEND TEXT: FAILED to chat=%s\n%s", chat_id, traceback.format_exc()
            )
            raise

    async def check_read(self, chat_id: int) -> None:
        logger.debug("TG CHECK: chat=%s", chat_id)
        await self.bot.get_chat(chat_id)
