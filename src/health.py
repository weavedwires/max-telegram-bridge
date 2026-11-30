from __future__ import annotations

import asyncio
import json
import logging
import random
import time
import traceback
import uuid
from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from pathlib import Path

from clients.base import UnifiedClient
from config import Config, GroupMapping, HealthConfig

logger = logging.getLogger(__name__)

HEALTH_MARKER = "🩺 health"
STATE_PATH = Path(".health_state.json")


class Probe(StrEnum):
    TELEGRAM_WRITE = "telegram_write"
    TELEGRAM_READ = "telegram_read"
    MAX_WRITE = "max_write"
    MAX_READ = "max_read"

    @property
    def label(self) -> str:
        return {
            Probe.TELEGRAM_WRITE: "Telegram: отправка в тестовый чат",
            Probe.TELEGRAM_READ: "Telegram: чтение чата",
            Probe.MAX_WRITE: "MAX: отправка в тестовый чат",
            Probe.MAX_READ: "MAX: чтение чата",
        }[self]


@dataclass(frozen=True)
class Failure:
    probe: Probe
    chat_id: int
    detail: str

    def render(self) -> str:
        return f"• {self.probe.label} ({self.chat_id}): {self.detail}"


@dataclass(frozen=True)
class Cycle:
    pair: GroupMapping
    token: str

    @property
    def text(self) -> str:
        return f"{HEALTH_MARKER} {self.token}"


class HealthMonitor:
    def __init__(
        self,
        config: Config,
        tg_client: UnifiedClient,
        max_client: UnifiedClient,
    ) -> None:
        self._tg = tg_client
        self._max = max_client
        self._settings: HealthConfig = config.health
        self._admin_id = config.admin.tg_id
        self._pairs = [group for group in config.groups if group.is_test]
        self._broken = False
        self._alerted_at: float | None = None
        self._load_state()
        logger.debug(
            "Health monitor: %d test pair(s), interval=%ss ±%ss, timeout=%ss, admin=%s",
            len(self._pairs),
            self._settings.interval_seconds,
            self._settings.jitter_seconds,
            self._settings.timeout_seconds,
            self._admin_id,
        )

    def task(self) -> asyncio.Task[None] | None:
        if not self._settings.enabled:
            logger.info("Health monitor: disabled by config")
            return None
        if not self._pairs:
            logger.warning("Health monitor: no group marked isTest, staying off")
            return None
        if self._admin_id is None:
            logger.warning("Health monitor: admin.tgId not set, alerts disabled")
        logger.info(
            "Health monitor: enabled, %d test pair(s), probe every %ds ±%ds",
            len(self._pairs),
            self._settings.interval_seconds,
            self._settings.jitter_seconds,
        )
        return asyncio.create_task(self._run(), name="health-monitor")

    async def _run(self) -> None:
        while True:
            delay = self._next_delay()
            logger.info(
                "Health monitor: next probe at %s",
                datetime.fromtimestamp(time.time() + delay).strftime("%H:%M:%S"),
            )
            await asyncio.sleep(delay)
            try:
                await self._probe_cycle()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.error(
                    "Health monitor: probe cycle crashed:\n%s", traceback.format_exc()
                )

    def _next_delay(self) -> float:
        low = max(1.0, self._settings.interval_seconds - self._settings.jitter_seconds)
        high = self._settings.interval_seconds + self._settings.jitter_seconds
        return random.uniform(low, high)

    async def _probe_cycle(self) -> None:
        failures: list[Failure] = []
        for pair in self._pairs:
            cycle = Cycle(pair=pair, token=uuid.uuid4().hex[:8])
            logger.info(
                "Health monitor: probing tg=%s <-> max=%s token=%s",
                pair.tg_chat_id,
                pair.max_chat_id,
                cycle.token,
            )
            failures.extend(await self._probe_pair(cycle))

        if failures:
            await self._on_broken(failures)
        else:
            await self._on_healthy()

    async def _probe_pair(self, cycle: Cycle) -> list[Failure]:
        steps = (
            (
                Probe.TELEGRAM_WRITE,
                cycle.pair.tg_chat_id,
                self._tg.send_text(cycle.pair.tg_chat_id, cycle.text),
            ),
            (
                Probe.TELEGRAM_READ,
                cycle.pair.tg_chat_id,
                self._tg.check_read(cycle.pair.tg_chat_id),
            ),
            (
                Probe.MAX_WRITE,
                cycle.pair.max_chat_id,
                self._max.send_text(cycle.pair.max_chat_id, cycle.text),
            ),
            (
                Probe.MAX_READ,
                cycle.pair.max_chat_id,
                self._max.check_read(cycle.pair.max_chat_id),
            ),
        )

        failures: list[Failure] = []
        for probe, chat_id, coro in steps:
            failure = await self._step(probe, chat_id, coro)
            if failure is not None:
                failures.append(failure)
        logger.debug("Health monitor: cycle %s done, %d failure(s)", cycle.token, len(failures))
        return failures

    async def _step(
        self,
        probe: Probe,
        chat_id: int,
        coro,
    ) -> Failure | None:
        try:
            await asyncio.wait_for(coro, timeout=self._settings.timeout_seconds)
        except asyncio.CancelledError:
            raise
        except asyncio.TimeoutError:
            logger.error(
                "Health monitor: %s timed out after %ss (chat=%s)",
                probe.label,
                self._settings.timeout_seconds,
                chat_id,
            )
            return Failure(probe, chat_id, f"таймаут {self._settings.timeout_seconds}s")
        except Exception as error:
            logger.error(
                "Health monitor: %s FAILED (chat=%s): %s", probe.label, chat_id, error
            )
            return Failure(probe, chat_id, f"{type(error).__name__}: {error}")
        logger.debug("Health monitor: %s OK (chat=%s)", probe.label, chat_id)
        return None

    async def _on_broken(self, failures: list[Failure]) -> None:
        was_broken = self._broken
        self._broken = True
        logger.error(
            "Health monitor: bridge is BROKEN (%d failure(s))", len(failures)
        )
        if was_broken and not self._cooldown_passed():
            logger.info("Health monitor: alert suppressed by cooldown")
            self._save_state()
            return
        lines = [
            f"💥 Мост MAX↔TG сломался в {time.strftime('%H:%M')}",
            *(failure.render() for failure in failures),
        ]
        await self._alert("\n".join(lines))
        self._alerted_at = time.time()
        self._save_state()

    async def _on_healthy(self) -> None:
        if not self._broken:
            logger.info("Health monitor: bridge is OK")
            return
        self._broken = False
        self._alerted_at = None
        self._save_state()
        logger.info("Health monitor: bridge recovered")
        await self._alert(f"✅ Мост MAX↔TG снова работает ({time.strftime('%H:%M')})")

    def _cooldown_passed(self) -> bool:
        if self._alerted_at is None:
            return True
        return time.time() - self._alerted_at >= self._settings.alert_cooldown_seconds

    def _load_state(self) -> None:
        if not STATE_PATH.exists():
            return
        try:
            state = json.loads(STATE_PATH.read_text())
        except Exception:
            logger.warning(
                "Health monitor: state file is unreadable, ignoring:\n%s",
                traceback.format_exc(),
            )
            return
        self._broken = bool(state.get("broken", False))
        self._alerted_at = state.get("alertedAt")
        if self._broken:
            logger.warning(
                "Health monitor: previous run ended broken, recovery notice armed"
            )

    def _save_state(self) -> None:
        try:
            STATE_PATH.write_text(
                json.dumps({"broken": self._broken, "alertedAt": self._alerted_at})
            )
        except Exception:
            logger.warning(
                "Health monitor: failed to save state:\n%s", traceback.format_exc()
            )

    async def _alert(self, text: str) -> None:
        if self._admin_id is None:
            logger.error("Health monitor: no admin id, alert not sent: %s", text)
            return
        try:
            await self._tg.send_text(self._admin_id, text)
        except Exception:
            logger.critical(
                "Health monitor: failed to deliver alert to admin %s:\n%s\n%s",
                self._admin_id,
                text,
                traceback.format_exc(),
            )
        else:
            logger.info("Health monitor: alert delivered to admin %s", self._admin_id)
