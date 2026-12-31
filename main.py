
import os
import logging
from contextlib import asynccontextmanager

import httpx
from fastapi import FastAPI, Request, HTTPException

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

    try:
        if not BALE_TOKEN:
            raise RuntimeError("BALE_TOKEN تنظیم نشده است.")

        if not MIXIN_API_TOKEN:
            raise RuntimeError("MIXIN_API_TOKEN تنظیم نشده است.")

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
        bot = None

        if api:
            try:
                await api.close()
            except Exception:
                logger.exception("API cleanup error")

        if client:
            try:
                await client.aclose()
            except Exception:
                logger.exception("HTTP client cleanup error")

        client = None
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

        if not isinstance(data, dict):
            raise HTTPException(
                status_code=400,
                detail="Invalid webhook data"
            )

        if not bot:
            raise HTTPException(
                status_code=503,
                detail="Bot is not initialized"
            )

        callback_query = data.get("callback_query")

        if callback_query:
            await bot.handle_callback(callback_query)
            return {"ok": True}

        message = data.get("message")

        if message:
            await bot.handle(message)

        return {"ok": True}

    except HTTPException:
        raise

    except Exception:
        logger.exception("Webhook processing error")
        raise HTTPException(
            status_code=500,
            detail="Webhook processing failed"
        )
