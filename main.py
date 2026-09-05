from __future__ import annotations

import asyncio
import logging
from pathlib import Path

from bridge import Bridge
from clients.max import MaxClient
from clients.telegram import TelegramClient
from config import Config


async def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    config = Config.load("config.json")
    temp_dir = Path(config.temp_dir)

    tg_client = TelegramClient(token=config.tg_token, temp_dir=temp_dir)
    max_client = MaxClient(token=config.max_token, temp_dir=temp_dir)

    bridge = Bridge(config, tg_client, max_client)

    await tg_client.connect()
    await max_client.connect()

    logger = logging.getLogger(__name__)
    logger.info(
        "Bridge started: %d group mapping(s)", len(config.groups)
    )

    await asyncio.gather(
        tg_client.start_polling(),
        max_client.start_polling(),
    )


if __name__ == "__main__":
    asyncio.run(main())
