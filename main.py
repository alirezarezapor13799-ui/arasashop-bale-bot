
import os
import logging
import httpx

from fastapi import FastAPI, Request
from contextlib import asynccontextmanager

from shop.api import ShopAPI
from shop.bot import BaleShopBot
from shop.database import Database


logging.basicConfig(level=logging.INFO)

logger = logging.getLogger(__name__)

BALE_TOKEN = os.getenv("BALE_TOKEN")
MIXIN_API_TOKEN = os.getenv("MIXIN_API_TOKEN")

client = None
bot = None
api = None
database = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    global client, bot, api, database

    if not BALE_TOKEN:
        raise RuntimeError("BALE_TOKEN تنظیم نشده است.")

    if not MIXIN_API_TOKEN:
        raise RuntimeError("MIXIN_API_TOKEN تنظیم نشده است.")

    database = Database()

    client = httpx.AsyncClient(
        base_url=f"https://tapi.bale.ai/bot{BALE_TOKEN}/",
        timeout=30
    )

    api = ShopAPI(MIXIN_API_TOKEN)

    bot = BaleShopBot(
        client,
        api,
        database=database
    )

    logger.info("Arasa Shop Bale Bot started")

    try:
        yield
    finally:
        await client.aclose()
        await api.close()


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def home():
    return {
        "status": "Arasa Shop Bale Bot is running"
    }


@app.get("/health")
async def health():
    return {
        "status": "ok"
    }


@app.post("/webhook")
async def webhook(request: Request):
    try:
        data = await request.json()

        if not bot:
            return {"ok": False}

        callback_query = data.get("callback_query")

        if callback_query:
            await bot.handle_callback(callback_query)
            return {"ok": True}

        message = data.get("message")

        if message:
            await bot.handle(message)

        return {"ok": True}

    except Exception:
        logger.exception("Webhook error")
        return {"ok": True}
