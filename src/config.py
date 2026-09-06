from __future__ import annotations

import json
import logging
from dataclasses import dataclass, field
from pathlib import Path

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class GroupMapping:
    tg_chat_id: int
    max_chat_id: int


@dataclass(frozen=True)
class TelegramClientConfig:
    proxy: str | None = None


@dataclass(frozen=True)
class Config:
    tg_token: str
    max_token: str
    temp_dir: str
    groups: list[GroupMapping] = field(default_factory=list)
    telegram_client: TelegramClientConfig = field(default_factory=TelegramClientConfig)

    @classmethod
    def load(cls, path: str | Path) -> Config:
        path = Path(path)
        logger.info("Loading config from %s", path.resolve())

        if not path.exists():
            raise FileNotFoundError(f"Config file not found: {path.resolve()}")

        raw = json.loads(path.read_text())
        logger.debug("Raw config keys: %s", list(raw.keys()))

        groups = []
        for i, pair in enumerate(raw.get("groups", [])):
            if len(pair) != 2:
                raise ValueError(f"group[{i}]: expected [tg, max] pair, got {pair!r}")
            tg_entry, max_entry = pair
            if tg_entry["platform"] != "tg" or max_entry["platform"] != "max":
                raise ValueError(f"group[{i}]: expected tg/max pair, got {pair!r}")
            mapping = GroupMapping(
                tg_chat_id=tg_entry["id"],
                max_chat_id=max_entry["id"],
            )
            groups.append(mapping)
            logger.debug(
                "  group[%d]: tg=%s <-> max=%s",
                i,
                mapping.tg_chat_id,
                mapping.max_chat_id,
            )

        tg_raw = raw.get("telegramClient") or {}
        tg_proxy = tg_raw.get("proxy") or None
        telegram_client = TelegramClientConfig(proxy=tg_proxy)

        config = cls(
            tg_token=raw["tg_token"],
            max_token=raw["max_token"],
            temp_dir=raw.get("temp_dir", "/tmp/max-tg-bot"),
            groups=groups,
            telegram_client=telegram_client,
        )
        logger.info(
            "Config loaded: temp_dir=%s, %d group(s), tg_proxy=%s",
            config.temp_dir,
            len(groups),
            tg_proxy,
        )
        return config
