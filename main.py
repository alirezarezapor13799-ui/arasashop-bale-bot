
import os
import asyncio
import logging
import httpx

logging.basicConfig(level=logging.INFO)
TOKEN = os.getenv("BALE_TOKEN")
BASE_URL = f"https://tapi.bale.ai/bot{TOKEN}/"

MENU = {
    "keyboard": [
        ["🛍 مشاهده محصولات", "🔍 جستجوی محصولات"],
        ["📦 پیگیری سفارش", "🎧 پشتیبانی"],
        ["🌐 ورود به سایت ارسا شاپ"]
    ],
    "resize_keyboard": True
}

async def send_message(client, chat_id, text, markup=None):
    data = {"chat_id": chat_id, "text": text}
    if markup:
        data["reply_markup"] = markup
    response = await client.post("sendMessage", json=data)
    response.raise_for_status()
    return response.json()

async def handle_message(client, message):
    chat_id = message["chat"]["id"]
    text = message.get("text", "").strip()

    if text in ("/start", "/menu"):
        await send_message(
            client,
            chat_id,
            "سلام 👋\nبه فروشگاه ارسا شاپ خوش آمدید.\n"
            "پوشاک زنانه و الگوهای آماده خیاطی",
            MENU
        )

    elif text == "🌐 ورود به سایت ارسا شاپ":
        await send_message(client, chat_id, "https://arasashop.ir")

    elif text == "🛍 مشاهده محصولات":
        await send_message(client, chat_id, "در حال آماده‌سازی فهرست محصولات هستیم.")

    elif text == "🔍 جستجوی محصولات":
        await send_message(client, chat_id, "نام محصول موردنظر را بنویسید.")

    elif text == "📦 پیگیری سفارش":
        await send_message(client, chat_id, "شماره سفارش خود را ارسال کنید.")

    elif text == "🎧 پشتیبانی":
        await send_message(client, chat_id, "پیام خود را برای پشتیبانی ارسال کنید.")

    else:
        await send_message(client, chat_id, "برای شروع، از منوی زیر یک گزینه انتخاب کنید.", MENU)

async def main():
    if not TOKEN:
        raise RuntimeError("BALE_TOKEN تنظیم نشده است.")

    offset = 0

    async with httpx.AsyncClient(
        base_url=BASE_URL,
        timeout=40
    ) as client:
        logging.info("Arasa Shop Bale bot started")

        while True:
            try:
                response = await client.get(
                    "getUpdates",
                    params={"offset": offset, "timeout": 30}
                )
                response.raise_for_status()
                result = response.json()

                if not result.get("ok"):
                    logging.error("Bale API error: %s", result)
                    await asyncio.sleep(3)
                    continue

                for update in result.get("result", []):
                    offset = update["update_id"] + 1
                    message = update.get("message")

                    if message:
                        await handle_message(client, message)

            except Exception:
                logging.exception("Bot polling error")
                await asyncio.sleep(3)

if __name__ == "__main__":
    asyncio.run(main())
