
import os
import logging
from html import escape

from shop.ui import (
    SITE_URL,
    WELCOME,
    SHOP_ERROR,
    MAIN_MENU,
    BACK_MENU,
    SITE_BUTTON,
)

from shop.products import (
    product_url,
    summary,
    main_image,
    description_text,
    variant_lines,
    spec_lines,
)

from shop.text import parse_order_number


logger = logging.getLogger(__name__)

ADMIN_ID = "450882505"
CHANNEL_USERNAME = "@arasa_shop"
CHANNEL_URL = "https://ble.ir/arasa_shop"
SUPPORT_CHAT_ID = os.getenv("SUPPORT_CHAT_ID")
WHOLESALE_PHONE = "09225220341"


STATUS_TRANSLATIONS = {
    "pending": "در انتظار بررسی",
    "pending_payment": "در انتظار پرداخت",
    "processing": "در حال آماده‌سازی",
    "completed": "تکمیل شده",
    "cancelled": "لغو شده",
    "canceled": "لغو شده",
    "refunded": "مبلغ بازپرداخت شده",
    "failed": "ناموفق",
    "on-hold": "در انتظار تأیید",
    "on_hold": "در انتظار تأیید",
    "shipping": "در حال ارسال به مشتری",
    "shipped": "ارسال شده",
    "delivered": "تحویل داده شده",
}


VIRTUAL_CATEGORIES = {
    "🧵 الگوهای آماده خیاطی": [59, 58, 15, 11],
    "🔥 حراج بزرگ": [57, 18],
    "👗 کت و شلوار زنانه": [1, 8],
    "🧥 مانتو و پالتو زنانه": [56, 10],
    "🌧️ کاپشن و بارانی زنانه": [92, 7],
    "👚 شومیز زنانه": [23, 22, 5],
    "🏃 لباس ورزشی": [19],
    "👖 شلوار زنانه": [21],
}


class BaleShopBot:

    def __init__(self, client, api, database=None):
        self.client = client
        self.api = api
        self.database = database

        self.users = {}
        self.tickets = {}
        self.tracking_requests = {}

        self.order_states = {}
        self.search_states = {}
        self.photo_requests = {}

    # -------------------------------------------------
    # ابزارهای پایه
    # -------------------------------------------------

    @staticmethod
    def user_id(message):
        return str(
            message.get("from", {}).get("id", "")
        )

    @staticmethod
    def chat_id(message):
        return message.get(
            "chat", {}
        ).get("id")

    @staticmethod
    def first_name(message):
        return (
            message.get("from", {}).get("first_name")
            or "کاربر"
        )

    async def send(
        self,
        chat_id,
        text,
        reply_markup=None,
        parse_mode="HTML"
    ):
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }

        if reply_markup:
            payload["reply_markup"] = reply_markup

        response = await self.client.post(
            "sendMessage",
            json=payload
        )

        response.raise_for_status()
        return response.json()

    async def photo(
        self,
        chat_id,
        image_url,
        caption=None,
        reply_markup=None
    ):
        payload = {
            "chat_id": chat_id,
            "photo": image_url,
        }

        if caption:
            payload["caption"] = caption
            payload["parse_mode"] = "HTML"

        if reply_markup:
            payload["reply_markup"] = reply_markup

        response = await self.client.post(
            "sendPhoto",
            json=payload
        )

        response.raise_for_status()
        return response.json()

    async def answer_callback(self, callback_id, text=None):
        payload = {
            "callback_query_id": callback_id
        }

        if text:
            payload["text"] = text

        try:
            await self.client.post(
                "answerCallbackQuery",
                json=payload
            )
        except Exception:
            logger.exception("Callback answer failed")

    async def send_admin(self, text):
        try:
            await self.send(
                int(ADMIN_ID),
                text
            )
        except Exception:
            logger.exception("Admin message failed")

    def main_keyboard(self):
        return {
            "keyboard": [
                [{"text": "🛍 مشاهده محصولات"}],
                [{"text": "🔍 جستجوی محصولات"}],
                [{"text": "📦 پیگیری سفارش"}],
                [{"text": "📸 دریافت عکس غیرژورنالی"}],
                [{"text": "🎧 پشتیبانی"}],
                [{"text": "🛒 خرید عمده"}],
                [{"text": "🤝 همکاری با ارسا شاپ"}],
                [{"text": "☎️ مشاوره و تماس"}],
                [{"text": "🌐 ورود به سایت ارسا شاپ"}],
            ],
            "resize_keyboard": True
        }

    def back_keyboard(self):
        return {
            "keyboard": [
                [{"text": "🔙 بازگشت به منوی اصلی"}]
            ],
            "resize_keyboard": True
        }

    def membership_keyboard(self):
        return {
            "inline_keyboard": [
                [{
                    "text": "📢 عضویت در کانال ارسا شاپ",
                    "url": CHANNEL_URL
                }],
                [{
                    "text": "✅ بررسی عضویت",
                    "callback_data": "check_membership"
                }]
            ]
        }

    # -------------------------------------------------
    # عضویت اجباری کانال
    # -------------------------------------------------

    async def is_member(self, user_id):
        try:
            response = await self.client.post(
                "getChatMember",
                json={
                    "chat_id": CHANNEL_USERNAME,
                    "user_id": int(user_id)
                }
            )

            response.raise_for_status()
            result = response.json()

            if not result.get("ok"):
                return False

            member = result.get("result", {})
            status = member.get("status")

            return status in (
                "creator",
                "administrator",
                "member"
            )

        except Exception:
            logger.exception("Membership check failed")
            return False

    async def membership_required(self, chat_id):
        await self.send(
            chat_id,
            "برای استفاده از امکانات ربات، ابتدا عضو کانال رسمی ارسا شاپ شوید.",
            reply_markup=self.membership_keyboard()
        )

    # -------------------------------------------------
    # شروع ربات
    # -------------------------------------------------

    async def start(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)

        if not user_id or not chat_id:
            return

        if self.database:
            self.database.save_user(
                user_id=user_id,
                first_name=self.first_name(message),
                username=message.get("from", {}).get("username")
            )

        if not await self.is_member(user_id):
            await self.membership_required(chat_id)
            return

        await self.send(
            chat_id,
            WELCOME,
            reply_markup=self.main_keyboard()
        )

    # -------------------------------------------------
    # دسته بندی محصولات
    # -------------------------------------------------

    async def categories(self, chat_id):
        keyboard = []

        for category in VIRTUAL_CATEGORIES:
            keyboard.append([{
                "text": category
            }])

        keyboard.append([{
            "text": "🔙 بازگشت به منوی اصلی"
        }])

        await self.send(
            chat_id,
            "🛍 <b>دسته‌بندی محصولات ارسا شاپ</b>\n\nدسته موردنظر را انتخاب کنید:",
            reply_markup={
                "keyboard": keyboard,
                "resize_keyboard": True
            }
        )

    async def virtual_products(self, chat_id, category_name):
        category_ids = VIRTUAL_CATEGORIES.get(category_name)

        if not category_ids:
            await self.send(
                chat_id,
                "دسته‌بندی موردنظر پیدا نشد.",
                reply_markup=self.main_keyboard()
            )
            return

        try:
            products = await self.api.all_products()

            selected = []

            for product in products:
                if not isinstance(product, dict):
                    continue

                category = product.get("main_category") or {}
                category_id = category.get("id")

                if str(category_id) in [
                    str(x) for x in category_ids
                ]:
                    selected.append(product)

            if not selected:
                await self.send(
                    chat_id,
                    "در حال حاضر محصولی در این دسته وجود ندارد.",
                    reply_markup=self.back_keyboard()
                )
                return

            for product in selected[:30]:
                await self.show_product_card(chat_id, product)

        except Exception:
            logger.exception("Category products failed")
            await self.send(
                chat_id,
                SHOP_ERROR,
                reply_markup=self.main_keyboard()
            )

    async def show_products(self, chat_id):
        await self.categories(chat_id)

    async def show_product_card(self, chat_id, product):
        product_id = product.get("id")

        if not product_id:
            return

        keyboard = {
            "inline_keyboard": [
                [{
                    "text": "مشاهده محصول",
                    "url": product_url(product)
                }],
                [{
                    "text": "🛒 ثبت سفارش",
                    "callback_data": f"order:{product_id}"
                }]
            ]
        }

        image = main_image(product)
        caption = summary(product)

        try:
            if image:
                await self.photo(
                    chat_id,
                    image,
                    caption,
                    keyboard
                )
            else:
                await self.send(
                    chat_id,
                    caption,
                    reply_markup=keyboard
                )

        except Exception:
            logger.exception("Product card failed")
            await self.send(
                chat_id,
                caption,
                reply_markup=keyboard
            )

    # -------------------------------------------------
    # جزئیات محصول
    # -------------------------------------------------

    async def product_detail(self, chat_id, product_id):
        try:
            product = await self.api.product(product_id)

            if not isinstance(product, dict):
                await self.send(
                    chat_id,
                    "محصول پیدا نشد."
                )
                return

            parts = [
                summary(product),
                "",
                "📝 <b>توضیحات محصول</b>",
                escape(description_text(product) or "توضیحی ثبت نشده است.")
            ]

            variants = variant_lines(product)
            specs = spec_lines(product)

            if variants:
                parts.extend([
                    "",
                    "🎨 <b>تنوع محصول</b>",
                    escape(variants)
                ])

            if specs:
                parts.extend([
                    "",
                    "📋 <b>مشخصات</b>",
                    escape(specs)
                ])

            keyboard = {
                "inline_keyboard": [
                    [{
                        "text": "🛒 ثبت سفارش",
                        "callback_data": f"order:{product_id}"
                    }],
                    [{
                        "text": "🌐 مشاهده در سایت",
                        "url": product_url(product)
                    }]
                ]
            }

            image = main_image(product)

            if image:
                await self.photo(
                    chat_id,
                    image,
                    "\n".join(parts),
                    keyboard
                )
            else:
                await self.send(
                    chat_id,
                    "\n".join(parts),
                    reply_markup=keyboard
                )

        except Exception:
            logger.exception("Product detail failed")
            await self.send(chat_id, SHOP_ERROR)

    # -------------------------------------------------
    # جستجوی محصولات
    # -------------------------------------------------

    async def search(self, chat_id, query):
        try:
            products = await self.api.search(query)

            if not products:
                await self.send(
                    chat_id,
                    "محصولی با این عبارت پیدا نشد.",
                    reply_markup=self.back_keyboard()
                )
                return

            await self.send(
                chat_id,
                f"🔍 تعداد نتایج پیدا شده: {len(products)}"
            )

            for product in products[:15]:
                await self.show_product_card(chat_id, product)

        except Exception:
            logger.exception("Search failed")
            await self.send(chat_id, SHOP_ERROR)

    # -------------------------------------------------
    # ثبت سفارش
    # -------------------------------------------------

    async def begin_order(self, chat_id, user_id, product_id):
        try:
            product = await self.api.product(product_id)

            if not isinstance(product, dict):
                await self.send(chat_id, "محصول پیدا نشد.")
                return

            self.order_states[user_id] = {
                "step": "variant",
                "product_id": str(product_id),
                "product": product,
                "variant": None,
                "quantity": 1,
                "buyer_name": None,
                "phone": None,
                "address": None
            }

            variants = variant_lines(product)

            if variants:
                text = (
                    "🛒 <b>ثبت سفارش</b>\n\n"
                    "تنوع موردنظر را دقیقاً مطابق فهرست زیر ارسال کنید:\n\n"
                    + escape(variants)
                )
            else:
                self.order_states[user_id]["step"] = "name"
                text = (
                    "🛒 <b>ثبت سفارش</b>\n\n"
                    "لطفاً نام و نام خانوادگی خود را ارسال کنید."
                )

            await self.send(
                chat_id,
                text,
                reply_markup=self.back_keyboard()
            )

        except Exception:
            logger.exception("Begin order failed")
            await self.send(chat_id, SHOP_ERROR)

    async def handle_order_text(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        text = (message.get("text") or "").strip()

        state = self.order_states.get(user_id)

        if not state:
            return False

        step = state.get("step")

        if step == "variant":
            state["variant"] = text
            state["step"] = "name"

            await self.send(
                chat_id,
                "نام و نام خانوادگی خود را ارسال کنید."
            )
            return True

        if step == "name":
            state["buyer_name"] = text
            state["step"] = "phone"

            await self.send(
                chat_id,
                "شماره تماس خود را ارسال کنید."
            )
            return True

        if step == "phone":
            digits = "".join(
                str(ord(c) - 1776) if "۰" <= c <= "۹"
                else str(ord(c) - 1632) if "٠" <= c <= "٩"
                else c
                for c in text
            )

            digits = digits.replace(" ", "").replace("-", "")

            if not digits.isdigit() or len(digits) < 10:
                await self.send(
                    chat_id,
                    "شماره تماس معتبر نیست. لطفاً دوباره ارسال کنید."
                )
                return True

            state["phone"] = digits
            state["step"] = "address"

            await self.send(
                chat_id,
                "آدرس کامل پستی خود را ارسال کنید."
            )
            return True

        if step == "address":
            state["address"] = text
            state["step"] = "confirm"

            product = state["product"]
            price = product.get("price") or 0

            try:
                price = int(price)
            except (TypeError, ValueError):
                price = 0

            state["unit_price"] = price
            state["total_price"] = price * state["quantity"]

            confirm_text = (
                "📋 <b>پیش‌نمایش سفارش</b>\n\n"
                f"محصول: {escape(str(product.get('name', '')))}\n"
                f"تنوع: {escape(str(state.get('variant') or 'ندارد'))}\n"
                f"تعداد: {state['quantity']}\n"
                f"قیمت: {price:,} تومان\n"
                f"نام: {escape(state['buyer_name'])}\n"
                f"تلفن: {escape(state['phone'])}\n"
                f"آدرس: {escape(state['address'])}\n\n"
                "برای ثبت نهایی سفارش تأیید کنید."
            )

            await self.send(
                chat_id,
                confirm_text,
                reply_markup={
                    "inline_keyboard": [
                        [{
                            "text": "✅ تأیید و ثبت سفارش",
                            "callback_data": "confirm_order"
                        }],
                        [{
                            "text": "❌ لغو سفارش",
                            "callback_data": "cancel_order"
                        }]
                    ]
                }
            )
            return True

        return False

    async def confirm_order(self, chat_id, user_id):
        state = self.order_states.get(user_id)

        if not state:
            await self.send(chat_id, "سفارش فعالی پیدا نشد.")
            return

        if not self.database:
            await self.send(
                chat_id,
                "ذخیره‌سازی سفارش در دسترس نیست. لطفاً با پشتیبانی تماس بگیرید."
            )
            return

        try:
            # قیمت محصول دوباره از فروشگاه دریافت می‌شود.
            product = await self.api.product(state["product_id"])

            if not isinstance(product, dict):
                await self.send(chat_id, "محصول دیگر در دسترس نیست.")
                return

            try:
                price = int(product.get("price") or 0)
            except (TypeError, ValueError):
                price = 0

            if price <= 0:
                await self.send(
                    chat_id,
                    "قیمت محصول قابل تأیید نیست. لطفاً با پشتیبانی تماس بگیرید."
                )
                return

            order_id = self.database.save_order({
                "user_id": user_id,
                "product_id": state["product_id"],
                "product_name": product.get("name"),
                "variant": state.get("variant"),
                "quantity": state.get("quantity", 1),
                "unit_price": price,
                "total_price": price * state.get("quantity", 1),
                "buyer_name": state["buyer_name"],
                "phone": state["phone"],
                "address": state["address"],
                "status": "pending_payment",
                "payment_status": "unpaid"
            })

            admin_text = (
                "🛒 <b>سفارش جدید ارسا شاپ</b>\n\n"
                f"شماره سفارش: <code>{order_id}</code>\n"
                f"شناسه کاربر: <code>{user_id}</code>\n"
                f"محصول: {escape(str(product.get('name', '')))}\n"
                f"تنوع: {escape(str(state.get('variant') or 'ندارد'))}\n"
                f"تعداد: {state.get('quantity', 1)}\n"
                f"مبلغ: {price * state.get('quantity', 1):,} تومان\n"
                f"نام خریدار: {escape(state['buyer_name'])}\n"
                f"تلفن: {escape(state['phone'])}\n"
                f"آدرس: {escape(state['address'])}\n"
                "وضعیت: در انتظار پرداخت"
            )

            await self.send_admin(admin_text)

            self.order_states.pop(user_id, None)

            await self.send(
                chat_id,
                f"✅ سفارش شما با شماره <code>{order_id}</code> ثبت شد.\n\n"
                "وضعیت سفارش: در انتظار پرداخت\n"
                "برای تکمیل خرید، با پشتیبانی ارسا شاپ در ارتباط باشید.",
                reply_markup=self.main_keyboard()
            )

        except Exception:
            logger.exception("Order save failed")
            await self.send(
                chat_id,
                "ثبت سفارش با خطا مواجه شد. لطفاً دوباره تلاش کنید."
            )

    # -------------------------------------------------
    # پیگیری سفارش
    # -------------------------------------------------

    async def ask_order_number(self, chat_id, user_id):
        self.users[user_id] = {
            "state": "tracking"
        }

        await self.send(
            chat_id,
            "شماره سفارش خود را ارسال کنید.",
            reply_markup=self.back_keyboard()
        )

    async def track_order(self, chat_id, order_number):
        try:
            order = await self.api.order(order_number)

            if not order:
                await self.send(
                    chat_id,
                    "سفارشی با این شماره پیدا نشد."
                )
                return

            status = str(order.get("status", "نامشخص"))
            translated = STATUS_TRANSLATIONS.get(
                status,
                "در حال بررسی"
            )

            tracking_code = order.get("tracking_code")

            text = (
                "📦 <b>وضعیت سفارش</b>\n\n"
                f"شماره سفارش: {escape(str(order_number))}\n"
                f"وضعیت: {translated}\n"
            )

            keyboard = []

            if tracking_code:
                text += (
                    f"\nکد رهگیری: <code>{escape(str(tracking_code))}</code>"
                )
                keyboard.append([{
                    "text": "📮 رهگیری مرسوله",
                    "url": "https://tracking.post.ir/"
                }])
            else:
                keyboard.append([{
                    "text": "📩 درخواست کد رهگیری",
                    "callback_data": f"request_tracking:{order_number}"
                }])

            await self.send(
                chat_id,
                text,
                reply_markup={
                    "inline_keyboard": keyboard
                }
            )

        except Exception:
            logger.exception("Order tracking failed")
            await self.send(chat_id, SHOP_ERROR)

    async def request_tracking_code(self, chat_id, user_id, order_number):
        request_id = None

        if self.database:
            request_id = self.database.save_tracking_request(
                user_id,
                order_number
            )

        await self.send_admin(
            "📩 <b>درخواست کد رهگیری</b>\n\n"
            f"شماره سفارش: {escape(str(order_number))}\n"
            f"شناسه مشتری: <code>{user_id}</code>\n"
            f"شناسه درخواست: {request_id or 'نامشخص'}"
        )

        await self.send(
            chat_id,
            "درخواست کد رهگیری شما برای پشتیبانی ارسال شد."
        )

    # -------------------------------------------------
    # عکس غیرژورنالی
    # -------------------------------------------------

    async def ask_photo_request(self, chat_id, user_id):
        self.photo_requests[user_id] = True

        await self.send(
            chat_id,
            "لطفاً نام محصول یا لینک آن را ارسال کنید تا درخواست عکس غیرژورنالی برای پشتیبانی ثبت شود.",
            reply_markup=self.back_keyboard()
        )

    async def handle_photo_request(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        text = (message.get("text") or "").strip()

        if user_id not in self.photo_requests:
            return False

        self.photo_requests.pop(user_id, None)

        await self.send_admin(
            "📸 <b>درخواست عکس غیرژورنالی</b>\n\n"
            f"شناسه مشتری: <code>{user_id}</code>\n"
            f"درخواست: {escape(text)}"
        )

        await self.send(
            chat_id,
            "درخواست شما ثبت شد. همکاران ارسا شاپ پیگیری می‌کنند."
        )

        return True

    # -------------------------------------------------
    # پشتیبانی
    # -------------------------------------------------

    async def support(self, chat_id, user_id):
        self.tickets[user_id] = True

        await self.send(
            chat_id,
            "پیام خود را برای پشتیبانی ارسال کنید.",
            reply_markup=self.back_keyboard()
        )

    async def forward_to_support(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        text = message.get("text") or ""

        if user_id not in self.tickets:
            return False

        self.tickets.pop(user_id, None)

        ticket_id = None

        if self.database:
            ticket_id = self.database.save_ticket(
                user_id,
                text
            )

        await self.send_admin(
            "🎧 <b>پیام جدید پشتیبانی</b>\n\n"
            f"شناسه مشتری: <code>{user_id}</code>\n"
            f"شماره تیکت: {ticket_id or 'نامشخص'}\n\n"
            f"{escape(text)}"
        )

        await self.send(
            chat_id,
            "پیام شما برای پشتیبانی ارسال شد."
        )

        return True

    async def admin_reply(self, message):
        if self.user_id(message) != ADMIN_ID:
            return False

        text = message.get("text") or ""

        if not text.startswith("/reply"):
            return False

        parts = text.split(maxsplit=2)

        if len(parts) < 3:
            await self.send(
                self.chat_id(message),
                "فرمت پاسخ:\n/reply شناسه_کاربر متن_پاسخ"
            )
            return True

        target_id = parts[1]
        reply_text = parts[2]

        await self.send(
            int(target_id),
            "📩 <b>پاسخ پشتیبانی ارسا شاپ</b>\n\n"
            + escape(reply_text)
        )

        await self.send(
            self.chat_id(message),
            "پاسخ برای مشتری ارسال شد."
        )

        return True

    # -------------------------------------------------
    # پنل مدیریت مخفی
    # -------------------------------------------------

    async def admin_panel(self, chat_id, user_id):
        if user_id != ADMIN_ID:
            return

        await self.send(
            chat_id,
            "🔐 <b>پنل مدیریت ارسا شاپ</b>\n\n"
            "بخش موردنظر را انتخاب کنید:",
            reply_markup={
                "inline_keyboard": [
                    [{
                        "text": "📦 سفارش‌ها",
                        "callback_data": "admin_orders"
                    }],
                    [{
                        "text": "🎧 درخواست‌های پشتیبانی",
                        "callback_data": "admin_tickets"
                    }],
                    [{
                        "text": "📢 صف انتشار کانال",
                        "callback_data": "admin_queue"
                    }],
                    [{
                        "text": "📊 آمار کاربران",
                        "callback_data": "admin_users"
                    }]
                ]
            }
        )

    async def admin_orders(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        orders = self.database.get_all_orders(20)

        if not orders:
            await self.send(chat_id, "هنوز سفارشی ثبت نشده است.")
            return

        for order in orders:
            await self.send(
                chat_id,
                "📦 <b>سفارش</b>\n\n"
                f"شماره: {order['id']}\n"
                f"مشتری: {escape(str(order['buyer_name'] or ''))}\n"
                f"محصول: {escape(str(order['product_name'] or ''))}\n"
                f"مبلغ: {order['total_price']:,} تومان\n"
                f"وضعیت: {STATUS_TRANSLATIONS.get(order['status'], order['status'])}"
            )

    async def admin_tickets(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        tickets = self.database.get_open_tickets()

        if not tickets:
            await self.send(chat_id, "درخواست پشتیبانی بازی وجود ندارد.")
            return

        for ticket in tickets:
            await self.send(
                chat_id,
                "🎧 <b>درخواست پشتیبانی</b>\n\n"
                f"شماره: {ticket['id']}\n"
                f"کاربر: <code>{ticket['user_id']}</code>\n"
                f"پیام: {escape(str(ticket['message'] or ''))}\n\n"
                f"برای پاسخ:\n/reply {ticket['user_id']} متن پاسخ"
            )

    async def admin_queue(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        posts = self.database.get_pending_channel_posts()

        if not posts:
            await self.send(chat_id, "صف انتشار خالی است.")
            return

        for post in posts:
            await self.send(
                chat_id,
                f"📢 پست شماره {post['id']}\n"
                f"محصول: {post['product_id']}"
            )

    async def admin_users(self, chat_id, user_id):
        if user_id != ADMIN_ID:
            return

        await self.send(
            chat_id,
            "برای مشاهده آمار کامل کاربران، گزارش پایگاه داده باید در مرحله بعد تکمیل شود."
        )

    # -------------------------------------------------
    # همکاری و خرید عمده
    # -------------------------------------------------

    async def wholesale(self, chat_id):
        await self.send(
            chat_id,
            "🛒 <b>خرید عمده ارسا شاپ</b>\n\n"
            f"برای اطلاع از شرایط همکاری و قیمت عمده با شماره زیر تماس بگیرید:\n\n"
            f"☎️ <code>{WHOLESALE_PHONE}</code>"
        )

    async def consultation(self, chat_id):
        await self.send(
            chat_id,
            "☎️ <b>مشاوره و تماس با ارسا شاپ</b>\n\n"
            f"شماره تماس:\n<code>{WHOLESALE_PHONE}</code>"
        )

    async def partner_registration(self, chat_id, user_id):
        self.users[user_id] = {
            "state": "partner_name"
        }

        await self.send(
            chat_id,
            "🤝 <b>ثبت‌نام همکاران</b>\n\n"
            "نام و نام خانوادگی خود را ارسال کنید."
        )

    # -------------------------------------------------
    # پردازش دکمه‌های شیشه‌ای
    # -------------------------------------------------

    async def handle_callback(self, callback):
        callback_id = callback.get("id")
        data = callback.get("data") or ""

        message = callback.get("message", {})
        chat_id = message.get("chat", {}).get("id")

        user_id = str(
            callback.get("from", {}).get("id", "")
        )

        if not chat_id:
            return

        if data == "check_membership":
            joined = await self.is_member(user_id)

            if joined:
                if self.database:
                    self.database.set_membership(user_id, True)

                await self.answer_callback(
                    callback_id,
                    "عضویت تأیید شد."
                )

                await self.send(
                    chat_id,
                    WELCOME,
                    reply_markup=self.main_keyboard()
                )
            else:
                await self.answer_callback(
                    callback_id,
                    "هنوز عضویت شما تأیید نشده است."
                )
                await self.membership_required(chat_id)

            return

        if not await self.is_member(user_id):
            await self.answer_callback(
                callback_id,
                "ابتدا عضو کانال شوید."
            )
            await self.membership_required(chat_id)
            return

        await self.answer_callback(callback_id)

        if data.startswith("order:"):
            product_id = data.split(":", 1)[1]
            await self.begin_order(
                chat_id,
                user_id,
                product_id
            )
            return

        if data == "confirm_order":
            await self.confirm_order(chat_id, user_id)
            return

        if data == "cancel_order":
            self.order_states.pop(user_id, None)
            await self.send(
                chat_id,
                "ثبت سفارش لغو شد.",
                reply_markup=self.main_keyboard()
            )
            return

        if data.startswith("request_tracking:"):
            number = data.split(":", 1)[1]
            await self.request_tracking_code(
                chat_id,
                user_id,
                number
            )
            return

        if data == "admin_orders":
            await self.admin_orders(chat_id, user_id)
            return

        if data == "admin_tickets":
            await self.admin_tickets(chat_id, user_id)
            return

        if data == "admin_queue":
            await self.admin_queue(chat_id, user_id)
            return

        if data == "admin_users":
            await self.admin_users(chat_id, user_id)
            return

        if data == "back":
            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard()
            )

    # -------------------------------------------------
    # پردازش پیام‌های دریافتی
    # -------------------------------------------------

    async def handle(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        text = (message.get("text") or "").strip()

        if not user_id or not chat_id:
            return

        if text == "/myid":
            await self.send(
                chat_id,
                f"🆔 شناسه عددی شما:\n<code>{user_id}</code>"
            )
            return

        if text == "/start":
            await self.start(message)
            return

        if user_id == ADMIN_ID:
            if text == "/admin":
                await self.admin_panel(chat_id, user_id)
                return

            if await self.admin_reply(message):
                return

        if not await self.is_member(user_id):
            await self.membership_required(chat_id)
            return

        if self.database:
            self.database.save_user(
                user_id=user_id,
                first_name=self.first_name(message),
                username=message.get("from", {}).get("username")
            )
            self.database.set_membership(user_id, True)

        if await self.handle_order_text(message):
            return

        if await self.handle_photo_request(message):
            return

        if await self.forward_to_support(message):
            return

        user_state = self.users.get(user_id, {})

        if user_state.get("state") == "tracking":
            self.users.pop(user_id, None)

            order_number = parse_order_number(text)

            if not order_number:
                await self.send(
                    chat_id,
                    "شماره سفارش معتبر نیست."
                )
                return

            await self.track_order(chat_id, order_number)
            return

        if user_state.get("state") == "partner_name":
            user_state["name"] = text
            user_state["state"] = "partner_phone"

            await self.send(
                chat_id,
                "شماره تماس خود را ارسال کنید."
            )
            return

        if user_state.get("state") == "partner_phone":
            user_state["phone"] = text
            user_state["state"] = "partner_address"

            await self.send(
                chat_id,
                "آدرس خود را ارسال کنید. وارد کردن کد پستی الزامی نیست."
            )
            return

        if user_state.get("state") == "partner_address":
            if self.database:
                self.database.save_partner(
                    user_id,
                    {
                        "name": user_state.get("name"),
                        "phone": user_state.get("phone"),
                        "address": text
                    }
                )

            self.users.pop(user_id, None)

            await self.send_admin(
                "🤝 <b>درخواست همکاری جدید</b>\n\n"
                f"شناسه کاربر: <code>{user_id}</code>\n"
                f"نام: {escape(user_state.get('name', ''))}\n"
                f"تلفن: {escape(user_state.get('phone', ''))}\n"
                f"آدرس: {escape(text)}"
            )

            await self.send(
                chat_id,
                "درخواست همکاری شما ثبت شد."
            )
            return

        if text == "🛍 مشاهده محصولات":
            await self.show_products(chat_id)
            return

        if text in VIRTUAL_CATEGORIES:
            await self.virtual_products(chat_id, text)
            return

        if text == "🔍 جستجوی محصولات":
            self.search_states[user_id] = True
            await self.send(
                chat_id,
                "نام محصول موردنظر را ارسال کنید.",
                reply_markup=self.back_keyboard()
            )
            return

        if user_id in self.search_states:
            self.search_states.pop(user_id, None)
            await self.search(chat_id, text)
            return

        if text == "📦 پیگیری سفارش":
            await self.ask_order_number(chat_id, user_id)
            return

        if text == "📸 دریافت عکس غیرژورنالی":
            await self.ask_photo_request(chat_id, user_id)
            return

        if text == "🎧 پشتیبانی":
            await self.support(chat_id, user_id)
            return

        if text == "🛒 خرید عمده":
            await self.wholesale(chat_id)
            return

        if text == "☎️ مشاوره و تماس":
            await self.consultation(chat_id)
            return

        if text == "🤝 همکاری با ارسا شاپ":
            await self.partner_registration(chat_id, user_id)
            return

        if text == "🌐 ورود به سایت ارسا شاپ":
            await self.send(
                chat_id,
                "برای ورود به فروشگاه روی لینک زیر بزنید:\n"
                f"{SITE_URL}",
                reply_markup=SITE_BUTTON
            )
            return

        if text == "🔙 بازگشت به منوی اصلی":
            self.users.pop(user_id, None)
            self.search_states.pop(user_id, None)
            self.photo_requests.pop(user_id, None)
            self.order_states.pop(user_id, None)

            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard()
            )
            return

        await self.send(
            chat_id,
            "لطفاً یکی از گزینه‌های منو را انتخاب کنید.",
            reply_markup=self.main_keyboard()
        )
