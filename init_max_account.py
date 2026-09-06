
# /// script
# requires-python = ">=3.13"
# dependencies = ["pyromax>=0.8"]
# ///

import asyncio
import json
import os

from pyromax import MaxApi

async def main():
    api: MaxApi
    if not os.path.exists("tokens.json"):
        password = input("Если на вашем аккаунте юзербота моста есть пароль - введите его, иначе просто нажмите энтер: ")
        print("Сейчас зайдите с телефона на ваш МАКС аккаунт юзербота моста, и отсканируйте им QR код")
        api = await MaxApi(password=password)
    else:
        api = await MaxApi()

    key = "ENVELOPE_MAX_TOKEN_V11WebSocketTransportWEB"
    with open("tokens.json") as srcf:
        src = json.load(srcf)
    token = src.get(key)
    if not token:
        raise KeyError(f'"tokens.json" has no "{key}" key')

    dst: dict
    with open("config.json") as dstf:
        dst = json.load(dstf)

    dst["max_token"] = token

    with open("config.json", "w") as dstf:
        json.dump(dst, dstf, ensure_ascii=False, indent=2)

asyncio.run(main())