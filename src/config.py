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
    is_test: bool = False


@dataclass(frozen=True)
class TelegramClientConfig:
    proxy: str | None = None


@dataclass(frozen=True)
class AdminConfig:
    tg_id: int | None = None


@dataclass(frozen=True)
class HealthConfig:
    enabled: bool = True
    interval_seconds: int = 600
    jitter_seconds: int = 300
    timeout_seconds: int = 90
    alert_cooldown_seconds: int = 3600


@dataclass(frozen=True)
class Config:
    tg_token: str
    max_token: str
    temp_dir: str
    groups: list[GroupMapping] = field(default_factory=list)
    telegram_client: TelegramClientConfig = field(default_factory=TelegramClientConfig)
    admin: AdminConfig = field(default_factory=AdminConfig)
    health: HealthConfig = field(default_factory=HealthConfig)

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
                is_test=bool(tg_entry.get("isTest", False)),
            )
            groups.append(mapping)
            logger.debug(
                "  group[%d]: tg=%s <-> max=%s%s",
                i,
                mapping.tg_chat_id,
                mapping.max_chat_id,
                " (test)" if mapping.is_test else "",
            )

        tg_raw = raw.get("telegramClient") or {}
        tg_proxy = tg_raw.get("proxy") or None
        telegram_client = TelegramClientConfig(proxy=tg_proxy)

        admin_raw = raw.get("admin") or {}
        admin = AdminConfig(tg_id=admin_raw.get("tgId") or None)

        health_raw = raw.get("health") or {}
        health = HealthConfig(
            enabled=bool(health_raw.get("enabled", True)),
            interval_seconds=int(health_raw.get("intervalSeconds", 600)),
            jitter_seconds=int(health_raw.get("jitterSeconds", 300)),
            timeout_seconds=int(health_raw.get("timeoutSeconds", 90)),
            alert_cooldown_seconds=int(health_raw.get("alertCooldownSeconds", 3600)),
        )

        config = cls(
            tg_token=raw["tg_token"],
            max_token=raw["max_token"],
            temp_dir=raw.get("temp_dir", "/tmp/max-tg-bot"),
            groups=groups,
            telegram_client=telegram_client,
            admin=admin,
            health=health,
        )
        logger.info(
            "Config loaded: temp_dir=%s, %d group(s), tg_proxy=%s, admin=%s, health=%s",
            config.temp_dir,
            len(groups),
            tg_proxy,
            admin.tg_id,
            "on" if health.enabled else "off",
        )
        return config
