
import os
import asyncio
import logging
import httpx
from fastapi import FastAPI, Request, HTTPException
from contextlib import asynccontextmanager

from shop.api import ShopAPI
from shop.bot import BaleShopBot

logging.basicConfig(level=logging.INFO)

BALE_TOKEN = os.getenv("BALE_TOKEN")
MIXIN_API_TOKEN = os.getenv("MIXIN_API_TOKEN")

BASE_URL = f"https://tapi.bale.ai/bot{BALE_TOKEN}/"

client = None
bot = None
api = None

@asynccontextmanager
async def lifespan(app: FastAPI):
    global client, bot, api

    if not BALE_TOKEN or not MIXIN_API_TOKEN:
        raise RuntimeError("توکن‌ها تنظیم نشده‌اند.")

    client = httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=30
    )

    api = ShopAPI(MIXIN_API_TOKEN)
    bot = BaleShopBot(client, api)

    yield

    await client.aclose()
    await api.close()

app = FastAPI(lifespan=lifespan)

@app.get("/")
async def home():
    return {"status": "Arasa Shop Bale Bot is running"}

@app.post("/webhook")
async def webhook(request: Request):
    data = await request.json()

    message = data.get("message")

    if message:
        await bot.handle(message)

    return {"ok": True}
