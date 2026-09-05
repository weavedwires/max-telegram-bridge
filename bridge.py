from __future__ import annotations

import logging

from clients.base import UnifiedClient
from config import Config
from models import UnifiedMessage

logger = logging.getLogger(__name__)


class Bridge:
    def __init__(
        self,
        config: Config,
        tg_client: UnifiedClient,
        max_client: UnifiedClient,
    ) -> None:
        self.config = config
        self.tg = tg_client
        self.max = max_client

        self._tg_to_max: dict[int, int] = {}
        self._max_to_tg: dict[int, int] = {}
        for group in config.groups:
            self._tg_to_max[group.tg_chat_id] = group.max_chat_id
            self._max_to_tg[group.max_chat_id] = group.tg_chat_id

        self.tg.on_message(self._handle_tg_message)
        self.max.on_message(self._handle_max_message)

    async def _handle_tg_message(self, msg: UnifiedMessage) -> None:
        dest = self._tg_to_max.get(msg.source_chat_id)
        if dest is None:
            logger.debug(
                "Ignoring TG message from chat %s (not in mapping)", msg.source_chat_id
            )
            return
        logger.info(
            "TG->MAX: %s from chat %s -> chat %s",
            msg.sender_name,
            msg.source_chat_id,
            dest,
        )
        await self.max.send(dest, msg)
        self._cleanup(msg)

    async def _handle_max_message(self, msg: UnifiedMessage) -> None:
        dest = self._max_to_tg.get(msg.source_chat_id)
        if dest is None:
            logger.debug(
                "Ignoring MAX message from chat %s (not in mapping)", msg.source_chat_id
            )
            return
        logger.info(
            "MAX->TG: %s from chat %s -> chat %s",
            msg.sender_name,
            msg.source_chat_id,
            dest,
        )
        await self.tg.send(dest, msg)
        self._cleanup(msg)

    def _cleanup(self, msg: UnifiedMessage) -> None:
        for p in msg.photos:
            if p.path.exists():
                p.path.unlink()
        for attr in ("video", "voice", "video_note", "document"):
            obj = getattr(msg, attr)
            if obj is not None and obj.path.exists():
                obj.path.unlink()
