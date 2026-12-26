
import os
import logging
import httpx

from fastapi import FastAPI, Request
from contextlib import asynccontextmanager

from shop.api import ShopAPI
from shop.bot import BaleShopBot

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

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

    logger.info("Arasa Shop bot started")

    yield

    await client.aclose()
    await api.close()

    logger.info("Arasa Shop bot stopped")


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

        # دریافت کلیک روی دکمه‌های دسته‌بندی
        callback_query = data.get("callback_query")

        if callback_query:
            await bot.handle_callback(callback_query)
            return {"ok": True}

        # دریافت پیام‌های متنی مشتری
        message = data.get("message")

        if message:
            await bot.handle(message)

        return {"ok": True}

    except Exception:
        logger.exception("Webhook error")
        return {"ok": True}
