from __future__ import annotations

import asyncio
import logging
import os
import sys
import traceback
from pathlib import Path

from bridge import Bridge
from clients.max import MaxClient
from clients.telegram import TelegramClient
from config import Config
from health import HealthMonitor

logger = logging.getLogger(__name__)


async def main() -> None:
    level = logging.DEBUG if os.environ.get("DEBUG") else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        stream=sys.stdout,
    )
    # Шум от aiogram/pyromax — только WARNING и выше
    logging.getLogger("aiogram").setLevel(logging.WARNING)
    logging.getLogger("pyromax").setLevel(logging.WARNING)

    logger.info("=" * 60)
    logger.info("MAX-TG Bridge starting up")
    logger.info("=" * 60)

    try:
        config = Config.load("config.json")
    except Exception:
        logger.critical("Failed to load config.json:\n%s", traceback.format_exc())
        return

    temp_dir = Path(config.temp_dir)
    logger.info("Temp directory: %s", temp_dir)

    try:
        tg_client = TelegramClient(
            token=config.tg_token,
            temp_dir=temp_dir,
            proxy=config.telegram_client.proxy,
        )
        max_client = MaxClient(token=config.max_token, temp_dir=temp_dir)
    except Exception:
        logger.critical("Failed to create clients:\n%s", traceback.format_exc())
        return

    bridge = Bridge(config, tg_client, max_client)
    health = HealthMonitor(config, tg_client, max_client)

    try:
        await tg_client.connect()
    except Exception:
        logger.critical("Telegram connection failed:\n%s", traceback.format_exc())
        return

    try:
        await max_client.connect()
    except Exception:
        logger.critical("MAX connection failed:\n%s", traceback.format_exc())
        return

    logger.info("=" * 60)
    logger.info(
        "Bridge ready: %d group mapping(s), polling", len(config.groups)
    )
    logger.info("=" * 60)

    try:
        health_task = health.task()
        polling = [
            tg_client.start_polling(),
            max_client.start_polling(),
        ]
        if health_task is not None:
            polling.append(health_task)
        await asyncio.gather(*polling)
    except KeyboardInterrupt:
        logger.info("Interrupted by user")
    except Exception:
        logger.critical("Polling crashed:\n%s", traceback.format_exc())


if __name__ == "__main__":
    asyncio.run(main())


def command() -> None:
    asyncio.run(main())
