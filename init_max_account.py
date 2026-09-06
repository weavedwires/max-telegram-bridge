
import asyncio
import json
import os

from pyromax import MaxApi, Dispatcher

async def main():
    api: MaxApi
    if not os.path.exists("tokens.json"):
        password = input("If you have password on your max userbot account - input it now. Otherwise keep field empty and click enter: ")
        api = await MaxApi(password=password)
    else:
        api = await MaxApi()

    src = json.load(open("tokens.json"))
    token = src["ENVELOPE_MAX_TOKEN_V11WebSocketTransportWEB"]

    dst: dict
    with open("config.json") as dstf:
        dst = json.load(dstf)

    dst["max_token"] = token

    with open("config.json", "w") as dstf:
        json.dump(dst, dstf, ensure_ascii=False, indent=2)

asyncio.run(main())