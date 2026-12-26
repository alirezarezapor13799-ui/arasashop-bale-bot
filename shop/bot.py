
import os
import logging

from shop.ui import MAIN_MENU, BACK_MENU, SHOP_ERROR, SITE_URL
from shop.products import (
    summary,
    product_url,
    main_image,
    description_text,
    variant_lines,
    spec_lines,
)
from shop.text import parse_order_number

logger = logging.getLogger(__name__)

SUPPORT_CHAT_ID = os.getenv("SUPPORT_CHAT_ID")

WELCOME_TEXT = """🌸 <b>به ارسا شاپ خوش آمدید!</b>

همراه شما برای یک خرید آسان، مطمئن و لذت‌بخش.

🛍️ در ارسا شاپ می‌توانید جدیدترین محصولات پوشاک، لباس‌های زنانه و ورزشی و انواع الگوهای آماده خیاطی را مشاهده و انتخاب کنید.

💜 از همراهی شما خوشحالیم.
<b>ارسا شاپ؛ انتخابی برای سلیقه شما</b>"""

GROUPS = {
    "1": {"name": "الگوهای آماده خیاطی", "ids": [59, 58, 15, 11]},
    "2": {"name": "حراج بزرگ", "ids": [57, 18]},
    "3": {"name": "کت و شلوار زنانه", "ids": [1, 8]},
    "4": {"name": "مانتو و پالتو زنانه", "ids": [56, 10]},
    "5": {"name": "کاپشن و بارانی زنانه", "ids": [92, 7]},
    "6": {"name": "شومیز زنانه", "ids": [23, 22, 5]},
    "7": {"name": "لباس ورزشی", "ids": [19]},
    "8": {"name": "شلوار زنانه", "ids": [21]},
}


def category_keyboard():
    buttons = []
    items = list(GROUPS.items())

    for i in range(0, len(items), 2):
        row = []
        for key, group in items[i:i + 2]:
            row.append({
                "text": group["name"],
                "callback_data": f"cat:{key}"
            })
        buttons.append(row)

    buttons.append([{
        "text": "🔙 بازگشت به منوی اصلی",
        "callback_data": "home"
    }])

    return {"inline_keyboard": buttons}


def back_to_categories():
    return {
        "inline_keyboard": [[
            {
                "text": "🔙 بازگشت به دسته‌بندی‌ها",
                "callback_data": "categories"
            }
        ]]
    }


class BaleShopBot:

    def __init__(self, client, api):
        self.client = client
        self.api = api
        self.users = {}
        self.tickets = {}

    async def send(self, chat_id, text, markup=None):
        data = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML"
        }

        if markup:
            data["reply_markup"] = markup

        response = await self.client.post(
            "sendMessage",
            json=data
        )
        response.raise_for_status()
        return response.json()

    async def photo(self, chat_id, url, caption):
        if not url:
            return await self.send(chat_id, caption)

        try:
            response = await self.client.post(
                "sendPhoto",
                json={
                    "chat_id": chat_id,
                    "photo": url,
                    "caption": caption[:1000],
                    "parse_mode": "HTML"
                }
            )
            response.raise_for_status()

        except Exception:
            logger.exception("Photo sending failed")
            await self.send(chat_id, caption)

    async def answer_callback(self, callback_id):
        if callback_id:
            try:
                await self.client.post(
                    "answerCallbackQuery",
                    json={"callback_query_id": callback_id}
                )
            except Exception:
                logger.exception("Callback answer failed")

    async def start(self, chat_id):
        self.users[chat_id] = {"mode": None}
        await self.send(chat_id, WELCOME_TEXT, MAIN_MENU)

    async def categories(self, chat_id):
        self.users[chat_id] = {"mode": "category"}

        await self.send(
            chat_id,
            "🛍 <b>دسته‌بندی محصولات ارسا شاپ</b>\n\n"
            "برای مشاهده محصولات، روی دسته موردنظر بزنید.",
            category_keyboard()
        )

    async def products(self, chat_id, group_number):
        try:
            group = GROUPS.get(str(group_number))

            if not group:
                return await self.send(chat_id, "این دسته‌بندی پیدا نشد.")

            all_items = []
            seen = set()

            for category_id in group["ids"]:
                items = await self.api.category_products(category_id)

                if not isinstance(items, list):
                    continue

                for item in items:
                    pid = item.get("id")
                    if pid not in seen:
                        seen.add(pid)
                        all_items.append(item)

            if not all_items:
                return await self.send(
                    chat_id,
                    "در حال حاضر محصولی در این دسته وجود ندارد.",
                    back_to_categories()
                )

            self.users[chat_id] = {"mode": "product"}

            await self.send(
                chat_id,
                f"🛍 <b>{group['name']}</b>\n"
                f"تعداد محصولات: {len(all_items)}"
            )

            for item in all_items[:20]:
                text = summary(item)
                variants = variant_lines(item)

                if variants:
                    text += "\n\n🎨 <b>رنگ و سایزبندی:</b>\n" + variants

                specs = spec_lines(item)
                if specs:
                    text += "\n\n📋 <b>مشخصات:</b>\n" + specs

                text += f"\n\nشناسه محصول: {item.get('id')}"
                text += f"\n🔗 {product_url(item)}"

                await self.photo(
                    chat_id,
                    main_image(item),
                    text
                )

            await self.send(
                chat_id,
                "برای دیدن دسته‌های دیگر از دکمه زیر استفاده کنید.",
                back_to_categories()
            )

        except Exception:
            logger.exception("Products error")
            await self.send(chat_id, SHOP_ERROR, back_to_categories())

    async def search(self, chat_id, query):
        try:
            items = await self.api.search(query)

            if not items:
                return await self.send(chat_id, "محصولی پیدا نشد.")

            for item in items[:15]:
                text = summary(item)
                variants = variant_lines(item)

                if variants:
                    text += "\n\n🎨 <b>رنگ و سایزبندی:</b>\n" + variants

                text += f"\n\n🔗 {product_url(item)}"
                await self.photo(chat_id, main_image(item), text)

        except Exception:
            logger.exception("Search error")
            await self.send(chat_id, SHOP_ERROR)

    async def product_detail(self, chat_id, product_id):
        try:
            item = await self.api.product(product_id)

            if not item:
                return await self.send(chat_id, "محصول پیدا نشد.")

            text = summary(item)
            description = description_text(item)
            variants = variant_lines(item)
            specs = spec_lines(item)

            if variants:
                text += "\n\n🎨 <b>رنگ و تنوع:</b>\n" + variants

            if specs:
                text += "\n\n📋 <b>مشخصات:</b>\n" + specs

            if description:
                text += "\n\n" + description[:2500]

            text += f"\n\n🛒 خرید از سایت:\n{product_url(item)}"
            await self.photo(chat_id, main_image(item), text)

        except Exception:
            logger.exception("Product detail error")
            await self.send(chat_id, "اطلاعات محصول دریافت نشد.")

    async def track_order(self, chat_id, number):
        number = parse_order_number(number)

        if not number:
            return await self.send(
                chat_id,
                "شماره سفارش معتبر نیست. دوباره ارسال کنید."
            )

        try:
            order = await self.api.order(number)

            if not order:
                return await self.send(
                    chat_id,
                    "سفارشی با این شماره پیدا نشد."
                )

            status = order.get("status", "در حال بررسی")
            created = order.get("created_at", order.get("created", ""))
            tracking = order.get("tracking_code", "ثبت نشده")

            await self.send(
                chat_id,
                f"📦 <b>وضعیت سفارش {number}</b>\n\n"
                f"وضعیت: {status}\n"
                f"تاریخ ثبت: {created}\n"
                f"کد رهگیری ارسال: {tracking}"
            )

        except Exception:
            logger.exception("Order error")
            await self.send(chat_id, "پیگیری سفارش فعلاً ممکن نیست.")

    async def support(self, chat_id, user, message_text):
        if not SUPPORT_CHAT_ID:
            return await self.send(
                chat_id,
                "پشتیبانی هنوز تنظیم نشده است."
            )

        user_id = user.get("id", chat_id)
        name = user.get("first_name", "مشتری")

        ticket = (
            "🎧 <b>پیام جدید پشتیبانی ارسا شاپ</b>\n\n"
            f"شناسه مشتری: {user_id}\n"
            f"نام: {name}\n"
            f"پیام:\n{message_text}"
        )

        try:
            result = await self.send(SUPPORT_CHAT_ID, ticket)
            manager_message = result.get("result", {}).get("message_id")

            if manager_message:
                self.tickets[str(manager_message)] = str(chat_id)

            await self.send(
                chat_id,
                "✅ پیام شما برای پشتیبانی ارسال شد."
            )

        except Exception:
            logger.exception("Support error")
            await self.send(chat_id, "ارسال پیام پشتیبانی ناموفق بود.")

    async def handle_callback(self, callback):
        callback_id = callback.get("id")
        data = callback.get("data", "")
        message = callback.get("message", {})
        chat_id = message.get("chat", {}).get("id")

        await self.answer_callback(callback_id)

        if not chat_id:
            return

        if data == "home":
            return await self.start(chat_id)

        if data == "categories":
            return await self.categories(chat_id)

        if data.startswith("cat:"):
            group_number = data.split(":", 1)[1]
            return await self.products(chat_id, group_number)

    async def handle(self, message):
        chat = message.get("chat", {})
        chat_id = chat.get("id")
        user = message.get("from", {})
        text = message.get("text", "").strip()

        if not chat_id:
            return

        if (
            SUPPORT_CHAT_ID
            and str(chat_id) == str(SUPPORT_CHAT_ID)
            and message.get("reply_to_message")
        ):
            replied_id = str(
                message["reply_to_message"].get("message_id")
            )
            customer_id = self.tickets.get(replied_id)

            if customer_id and text:
                await self.send(
                    customer_id,
                    "🎧 <b>پاسخ پشتیبانی:</b>\n\n" + text
                )
            return

        if text in ("/start", "/menu", "🔙 منوی اصلی"):
            return await self.start(chat_id)

        if text == "🛍 مشاهده محصولات":
            return await self.categories(chat_id)

        if text == "🔍 جستجوی محصولات":
            self.users[chat_id] = {"mode": "search"}
            return await self.send(chat_id, "نام محصول را بنویسید.")

        if text == "📦 پیگیری سفارش":
            self.users[chat_id] = {"mode": "track"}
            return await self.send(chat_id, "شماره سفارش را ارسال کنید.")

        if text == "🎧 پشتیبانی":
            self.users[chat_id] = {"mode": "support"}
            return await self.send(chat_id, "پیام خود را بنویسید.")

        if text == "🌐 ورود به سایت ارسا شاپ":
            return await self.send(chat_id, SITE_URL)

        state = self.users.get(chat_id, {})
        mode = state.get("mode")

        if mode == "search":
            self.users[chat_id] = {"mode": None}
            return await self.search(chat_id, text)

        if mode == "track":
            self.users[chat_id] = {"mode": None}
            return await self.track_order(chat_id, text)

        if mode == "support":
            self.users[chat_id] = {"mode": None}
            return await self.support(chat_id, user, text)

        await self.send(
            chat_id,
            "برای شروع از منوی اصلی یک گزینه انتخاب کنید.",
            MAIN_MENU
        )
