import logging
import time
import traceback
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
    ErrorEvent,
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
    NAME_CACHE_TTL_SECONDS = 10 * 60

    def __init__(self, token: str, temp_dir: Path) -> None:
        super().__init__()
        logger.debug("Initializing MaxClient...")
        logger.debug("  token: %s...%s", token[:6], token[-4:])
        self.token = token
        self.temp_dir = temp_dir
        self.temp_dir.mkdir(parents=True, exist_ok=True)
        logger.debug("  temp_dir: %s", self.temp_dir)
        logger.debug("  name cache TTL: %s s", self.NAME_CACHE_TTL_SECONDS)
        self.dp = MaxDispatcher()
        self.api: MaxApi | None = None
        self._name_cache: dict[int, tuple[Contact | None, float]] = {}

        @self.dp.message()
        async def handler(message: MaxMessage, max_api: MaxApi) -> None:
            logger.debug(
                "MAX INCOMING: chat=%s sender=%s msg_id=%s status=%s text=%r attaches=%d",
                message.chat_id,
                message.sender_id,
                message.message_id,
                message.status,
                (message.text or "")[:50],
                len(message.attaches or []),
            )
            try:
                unified = await self._to_unified(message, max_api)
                if unified is None:
                    logger.warning(
                        "MAX: message msg_id=%s dropped", message.message_id
                    )
                    return
                if self._on_message is None:
                    logger.warning("MAX: no on_message callback registered, skipping")
                    return
                logger.debug(
                    "MAX: forwarding to bridge: sender=%s text=%r photos=%d video=%s voice=%s doc=%s",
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
                    "MAX: failed to handle incoming message msg_id=%s\n%s",
                    message.message_id,
                    traceback.format_exc(),
                )
                logger.warning(
                    "MAX: dropping msg_id=%s (polling continues)", message.message_id
                )

        @self.dp.error()
        async def on_max_error(event: ErrorEvent) -> None:
            logger.error(
                "MAX: update handler raised:\n%s", traceback.format_exc()
            )

        logger.info("MAX client initialized")

    async def connect(self) -> None:
        logger.info("Connecting to MAX...")
        try:
            self.api = await MaxApi(token=self.token)
            logger.debug("MAX: MaxApi instance created")
        except Exception:
            logger.error("MAX connect FAILED:\n%s", traceback.format_exc())
            raise

        me = self.api.me
        if me and me.contact:
            name = f"{me.contact.first_name} {me.contact.last_name}".strip()
            logger.info("MAX connected as: %s (id=%s)", name, me.contact.id)
        else:
            logger.warning("MAX: connected but no account info available")

        logger.debug("MAX: users cache size=%d", len(self.api.users))

    async def start_polling(self) -> None:
        if not self.api:
            raise RuntimeError("MaxClient.connect() must be called first")
        logger.info("MAX polling started")
        try:
            await self.dp.start_polling(max_api=self.api)
        except Exception:
            logger.error("MAX polling crashed:\n%s", traceback.format_exc())
            raise

    async def _to_unified(
        self, msg: MaxMessage, max_api: MaxApi
    ) -> UnifiedMessage | None:
        sender_name = await self._resolve_sender_name(msg, max_api)
        text = msg.text or ""

        logger.debug(
            "MAX: converting msg_id=%s chat=%s sender=%s -> sender_name=%r",
            msg.message_id,
            msg.chat_id,
            msg.sender_id,
            sender_name,
        )

        photos: list[UnifiedPhoto] = []
        video: UnifiedVideo | None = None
        voice: UnifiedVoice | None = None
        video_note: UnifiedVideoNote | None = None
        document: UnifiedDocument | None = None

        attaches = msg.attaches or []
        if not attaches:
            logger.debug("MAX: no attachments in msg_id=%s", msg.message_id)

        for i, attach in enumerate(attaches):
            attach_type = type(attach).__name__
            logger.debug("MAX: processing attach[%d] type=%s", i, attach_type)

            try:
                if isinstance(attach, PhotoAttachment):
                    logger.debug(
                        "MAX: downloading photo[%d] photo_id=%s",
                        i,
                        getattr(attach, "photo_id", "???"),
                    )
                    data, headers = await max_api.download_file(attach)
                    if data:
                        path = self.temp_dir / f"max_{msg.message_id}_photo_{i}.jpg"
                        path.write_bytes(data)
                        logger.debug(
                            "MAX: photo[%d] saved: %d bytes -> %s",
                            i,
                            len(data),
                            path,
                        )
                        photos.append(
                            UnifiedPhoto(
                                file_id=str(getattr(attach, "photo_id", i)),
                                path=path,
                                width=getattr(attach, "width", None),
                                height=getattr(attach, "height", None),
                            )
                        )
                    else:
                        logger.error(
                            "MAX: photo[%d] download returned no data (headers=%s)",
                            i,
                            headers,
                        )

                elif isinstance(attach, VideoAttachment):
                    logger.debug(
                        "MAX: downloading video[%d] video_id=%s",
                        i,
                        getattr(attach, "video_id", "???"),
                    )
                    data, headers = await max_api.download_file(attach)
                    if data:
                        path = self.temp_dir / f"max_{msg.message_id}_video.mp4"
                        path.write_bytes(data)
                        logger.debug(
                            "MAX: video[%d] saved: %d bytes -> %s",
                            i,
                            len(data),
                            path,
                        )
                        video = UnifiedVideo(
                            file_id=str(getattr(attach, "video_id", 0)),
                            path=path,
                            duration=getattr(attach, "duration", None),
                            width=getattr(attach, "width", None),
                            height=getattr(attach, "height", None),
                        )
                    else:
                        logger.error(
                            "MAX: video[%d] download returned no data (headers=%s)",
                            i,
                            headers,
                        )

                elif isinstance(attach, VoiceAttachment):
                    logger.debug(
                        "MAX: downloading voice[%d] audio_id=%s",
                        i,
                        getattr(attach, "audio_id", "???"),
                    )
                    data, headers = await max_api.download_file(attach)
                    if data:
                        path = self.temp_dir / f"max_{msg.message_id}_voice.ogg"
                        path.write_bytes(data)
                        logger.debug(
                            "MAX: voice[%d] saved: %d bytes -> %s",
                            i,
                            len(data),
                            path,
                        )
                        voice = UnifiedVoice(
                            file_id=str(getattr(attach, "audio_id", 0)),
                            path=path,
                        )
                    else:
                        logger.error(
                            "MAX: voice[%d] download returned no data (headers=%s)",
                            i,
                            headers,
                        )

                elif isinstance(attach, VideoNoteAttachment):
                    logger.debug("MAX: downloading video_note[%d]", i)
                    data, headers = await max_api.download_file(attach)
                    if data:
                        path = self.temp_dir / f"max_{msg.message_id}_video_note.mp4"
                        path.write_bytes(data)
                        logger.debug(
                            "MAX: video_note[%d] saved: %d bytes -> %s",
                            i,
                            len(data),
                            path,
                        )
                        video_note = UnifiedVideoNote(
                            file_id="0",
                            path=path,
                        )
                    else:
                        logger.error(
                            "MAX: video_note[%d] download returned no data (headers=%s)",
                            i,
                            headers,
                        )

                elif isinstance(attach, FileAttachment):
                    file_name = getattr(attach, "name", None) or "file"
                    logger.debug(
                        "MAX: downloading file[%d] file_id=%s name=%s",
                        i,
                        getattr(attach, "file_id", "???"),
                        file_name,
                    )
                    data, headers = await max_api.download_file(attach)
                    if data:
                        ext = Path(file_name).suffix or ".bin"
                        path = self.temp_dir / f"max_{msg.message_id}_doc{ext}"
                        path.write_bytes(data)
                        logger.debug(
                            "MAX: file[%d] saved: %d bytes -> %s",
                            i,
                            len(data),
                            path,
                        )
                        document = UnifiedDocument(
                            file_id=str(getattr(attach, "file_id", 0)),
                            path=path,
                            file_name=file_name,
                        )
                    else:
                        logger.error(
                            "MAX: file[%d] download returned no data (headers=%s)",
                            i,
                            headers,
                        )

                else:
                    logger.warning(
                        "MAX: unknown attach type: %s (skipping)", attach_type
                    )

            except Exception:
                logger.error(
                    "MAX: FAILED to download attach[%d] type=%s, skipping it\n%s",
                    i,
                    attach_type,
                    traceback.format_exc(),
                )
                continue

        result = UnifiedMessage(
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
        logger.debug("MAX: unified conversion done for msg_id=%s", msg.message_id)
        return result

    async def _resolve_sender_name(self, msg: MaxMessage, max_api: MaxApi) -> str:
        sender_id = msg.sender_id
        if not sender_id:
            logger.warning(
                "MAX: msg_id=%s has no sender_id, using 'Unknown'", msg.message_id
            )
            return "Unknown"

        now = time.monotonic()

        cached = self._name_cache.get(sender_id)
        if cached is not None:
            contact, ts = cached
            if now - ts <= self.NAME_CACHE_TTL_SECONDS:
                name = (
                    self._contact_full_name(contact)
                    if contact
                    else f"User {sender_id}"
                )
                logger.debug(
                    "MAX: resolved sender %s -> %r (TTL cache hit)",
                    sender_id,
                    name,
                )
                return name
            logger.debug("MAX: sender %s name cache expired", sender_id)

        contact = max_api.users.get(sender_id)
        if contact:
            self._name_cache[sender_id] = (contact, now)
            name = self._contact_full_name(contact)
            logger.debug(
                "MAX: resolved sender %s -> %r (from users cache)",
                sender_id,
                name,
            )
            return name

        logger.debug("MAX: sender %s not cached, fetching via get_user()", sender_id)
        try:
            contact = await max_api.get_user(sender_id)
        except Exception:
            logger.error(
                "MAX: get_user(%s) failed, using fallback id:\n%s",
                sender_id,
                traceback.format_exc(),
            )
            return f"User {sender_id}"

        self._name_cache[sender_id] = (contact, now)
        if contact:
            name = self._contact_full_name(contact)
            logger.debug(
                "MAX: resolved sender %s -> %r (network)",
                sender_id,
                name,
            )
            return name

        logger.warning("MAX: get_user(%s) returned no contact, using fallback id", sender_id)
        return f"User {sender_id}"

    @staticmethod
    def _contact_full_name(contact: Contact) -> str:
        name = f"{contact.first_name} {contact.last_name}".strip()
        return name or f"User {contact.id}"

    async def send(self, chat_id: int, msg: UnifiedMessage) -> None:
        assert self.api is not None, "MaxClient.send() called before connect()"

        text = (
            f"[{msg.sender_name}]: {msg.text}"
            if msg.text
            else f"[{msg.sender_name}]"
        )
        logger.debug(
            "MAX SEND: chat=%s text=%r photos=%d video=%s voice=%s vnote=%s doc=%s",
            chat_id,
            text[:60],
            len(msg.photos),
            msg.video is not None,
            msg.voice is not None,
            msg.video_note is not None,
            msg.document is not None,
        )

        attaches = []

        try:
            for i, p in enumerate(msg.photos):
                logger.debug("MAX SEND: uploading photo[%d] from %s", i, p.path)
                result = await self.api.upload_file(
                    data=p.path.read_bytes(), typeof=PhotoAttachment
                )
                logger.debug(
                    "MAX SEND: photo[%d] uploaded, got %d attachment(s)",
                    i,
                    len(result),
                )
                attaches.extend(result)

            if msg.video:
                logger.debug("MAX SEND: uploading video from %s", msg.video.path)
                result = await self.api.upload_file(
                    data=msg.video.path.read_bytes(), typeof=VideoAttachment
                )
                logger.debug(
                    "MAX SEND: video uploaded, got %d attachment(s)", len(result)
                )
                attaches.extend(result)

            elif msg.voice:
                logger.debug("MAX SEND: uploading voice from %s", msg.voice.path)
                result = await self.api.upload_file(
                    data=msg.voice.path.read_bytes(), typeof=VoiceAttachment
                )
                logger.debug(
                    "MAX SEND: voice uploaded, got %d attachment(s)", len(result)
                )
                attaches.extend(result)

            elif msg.video_note:
                logger.debug(
                    "MAX SEND: uploading video_note from %s", msg.video_note.path
                )
                result = await self.api.upload_file(
                    data=msg.video_note.path.read_bytes(), typeof=VideoNoteAttachment
                )
                logger.debug(
                    "MAX SEND: video_note uploaded, got %d attachment(s)", len(result)
                )
                attaches.extend(result)

            elif msg.document:
                logger.debug(
                    "MAX SEND: uploading document '%s' from %s",
                    msg.document.file_name,
                    msg.document.path,
                )
                result = await self.api.upload_file(
                    data=msg.document.path.read_bytes(), typeof=FileAttachment
                )
                logger.debug(
                    "MAX SEND: document uploaded, got %d attachment(s)", len(result)
                )
                attaches.extend(result)

            logger.debug(
                "MAX SEND: sending message to chat=%s with %d attach(es)",
                chat_id,
                len(attaches),
            )
            await self.api.send_message(
                chat_id=chat_id,
                text=text,
                attaches=attaches if attaches else None,
            )
            logger.debug("MAX SEND: SUCCESS to chat=%s", chat_id)

        except Exception:
            logger.error(
                "MAX SEND: FAILED to chat=%s\n%s", chat_id, traceback.format_exc()
            )
            raise

    async def send_text(self, chat_id: int, text: str) -> None:
        assert self.api is not None, "MaxClient.send_text() called before connect()"
        logger.debug("MAX SEND TEXT: chat=%s text=%r", chat_id, text[:60])
        try:
            await self.api.send_message(chat_id=chat_id, text=text)
        except Exception:
            logger.error(
                "MAX SEND TEXT: FAILED to chat=%s\n%s", chat_id, traceback.format_exc()
            )
            raise

    async def check_read(self, chat_id: int) -> None:
        assert self.api is not None, "MaxClient.check_read() called before connect()"
        logger.debug("MAX CHECK: chat=%s", chat_id)
        await self.api.get_chat(chat_id)
