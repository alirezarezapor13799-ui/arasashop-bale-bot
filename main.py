
import os
import asyncio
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

SCAN_INTERVAL = 6 * 60 * 60

client = None
bot = None
api = None
database = None
scanner_task = None


async def product_scan_loop():
    """
    بررسی محصولات هر ۶ ساعت.
    انتشار فقط با تأیید ادمین انجام می‌شود.
    """

    logger.info("Product scanner scheduled.")

    # فرصت برای تکمیل راه‌اندازی سرویس
    await asyncio.sleep(30)

    while True:
        try:
            if bot:
                logger.info("Starting automatic product scan...")

                count = await bot.scan_products_for_channel(
                    notify_admin=True
                )

                logger.info(
                    "Automatic scan finished. New drafts: %s",
                    count
                )

        except asyncio.CancelledError:
            raise

        except Exception:
            logger.exception("Automatic product scan failed")

        await asyncio.sleep(SCAN_INTERVAL)


@asynccontextmanager
async def lifespan(app: FastAPI):
    global client, bot, api, database, scanner_task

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

        # شروع بررسی خودکار محصولات
        scanner_task = asyncio.create_task(
            product_scan_loop()
        )

        logger.info("Arasa Shop Bale Bot started successfully")
        logger.info("Automatic product scanner enabled: every 6 hours")

        yield

    except Exception:
        logger.exception("Bot startup or runtime error")
        raise

    finally:
        if scanner_task:
            scanner_task.cancel()

            try:
                await scanner_task
            except asyncio.CancelledError:
                pass
            except Exception:
                logger.exception("Scanner shutdown error")

        scanner_task = None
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
        "bot": "running" if bot else "starting",
        "scanner": "running" if scanner_task else "stopped"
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
