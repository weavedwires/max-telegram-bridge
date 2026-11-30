from __future__ import annotations

import logging
import traceback

from clients.base import UnifiedClient
from config import Config
from health import HEALTH_MARKER
from models import UnifiedMessage

logger = logging.getLogger(__name__)


class Bridge:
    def __init__(
        self,
        config: Config,
        tg_client: UnifiedClient,
        max_client: UnifiedClient,
    ) -> None:
        logger.debug("Initializing Bridge...")
        self.config = config
        self.tg = tg_client
        self.max = max_client

        self._tg_to_max: dict[int, int] = {}
        self._max_to_tg: dict[int, int] = {}
        for group in config.groups:
            self._tg_to_max[group.tg_chat_id] = group.max_chat_id
            self._max_to_tg[group.max_chat_id] = group.tg_chat_id
            logger.debug(
                "  mapping: TG %s <-> MAX %s",
                group.tg_chat_id,
                group.max_chat_id,
            )

        self.tg.on_message(self._handle_tg_message)
        self.max.on_message(self._handle_max_message)
        logger.info(
            "Bridge ready: %d group mapping(s)",
            len(self._tg_to_max),
        )

    async def _handle_tg_message(self, msg: UnifiedMessage) -> None:
        if HEALTH_MARKER in msg.text:
            logger.debug("BRIDGE: health probe from TG, not forwarded")
            return

        dest = self._tg_to_max.get(msg.source_chat_id)
        if dest is None:
            logger.debug(
                "BRIDGE: TG msg from chat=%s ignored (not in mapping)",
                msg.source_chat_id,
            )
            return

        logger.info(
            "Forwarding: [Telegram:%s] -> [MAX:%s] | %s | %s",
            msg.source_chat_id,
            dest,
            msg.sender_name,
            msg.text[:50] if msg.text else "(media)",
        )

        try:
            await self.max.send(dest, msg)
            logger.info("Delivered to MAX chat %s", dest)
        except Exception:
            logger.error(
                "FAILED to deliver to MAX chat %s:\n%s",
                dest,
                traceback.format_exc(),
            )
        finally:
            self._cleanup(msg)

    async def _handle_max_message(self, msg: UnifiedMessage) -> None:
        if HEALTH_MARKER in msg.text:
            logger.debug("BRIDGE: health probe from MAX, not forwarded")
            return

        dest = self._max_to_tg.get(msg.source_chat_id)
        if dest is None:
            logger.debug(
                "BRIDGE: MAX msg from chat=%s ignored (not in mapping)",
                msg.source_chat_id,
            )
            return

        logger.info(
            "Forwarding: [MAX:%s] -> [Telegram:%s] | %s | %s",
            msg.source_chat_id,
            dest,
            msg.sender_name,
            msg.text[:50] if msg.text else "(media)",
        )

        try:
            await self.tg.send(dest, msg)
            logger.info("Delivered to Telegram chat %s", dest)
        except Exception:
            logger.error(
                "FAILED to deliver to Telegram chat %s:\n%s",
                dest,
                traceback.format_exc(),
            )
        finally:
            self._cleanup(msg)

    def _cleanup(self, msg: UnifiedMessage) -> None:
        logger.debug("BRIDGE: cleaning up temp files for msg from %s", msg.platform)
        cleaned = 0

        for p in msg.photos:
            if p.path.exists():
                p.path.unlink()
                cleaned += 1
                logger.debug("BRIDGE: deleted %s", p.path)

        for attr in ("video", "voice", "video_note", "document"):
            obj = getattr(msg, attr)
            if obj is not None and obj.path.exists():
                obj.path.unlink()
                cleaned += 1
                logger.debug("BRIDGE: deleted %s", obj.path)

        logger.debug("BRIDGE: cleaned up %d file(s)", cleaned)
