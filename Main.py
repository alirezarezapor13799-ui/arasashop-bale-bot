
import os
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request

from shop.api import ShopAPI
from shop.bot import BaleShopBot
from shop.database import Database


logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(levelname)s - %(name)s - %(message)s"
)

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

    try:
        database = Database()

        client = httpx.AsyncClient(
            base_url=f"https://tapi.bale.ai/bot{BALE_TOKEN}/",
            timeout=30
        )

        api = ShopAPI(
            token=MIXIN_API_TOKEN,
            timeout=30
        )

        bot = BaleShopBot(
            client,
            api,
            database=database
        )

        logger.info("Arasa Shop Bale Bot started successfully")

        yield

    except Exception:
        logger.exception("Bot startup or runtime error")
        raise

    finally:
        if api:
            await api.close()

        if client:
            await client.aclose()

        client = None
        bot = None
        api = None
        database = None

        logger.info("Arasa Shop Bale Bot stopped")


app = FastAPI(lifespan=lifespan)


@app.get("/")
async def home():
    return {
        "status": "Arasa Shop Bale Bot is running"
    }


@app.get("/health")
async def health():
    return {
        "status": "ok",
        "bot": "running" if bot else "starting"
    }


@app.post("/webhook")
async def webhook(request: Request):
    try:
        data = await request.json()

        if not bot:
            logger.warning(
                "Webhook received before bot initialization"
            )
            return {"ok": False}

        if not isinstance(data, dict):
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
        logger.exception("Webhook processing error")
        return {"ok": True}
