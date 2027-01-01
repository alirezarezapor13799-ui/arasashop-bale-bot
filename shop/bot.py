
import logging
import hashlib
import json
from html import escape

from shop.ui import (
    SITE_URL,
    WELCOME,
    SHOP_ERROR,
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

ADMIN_CALLBACKS = {
    "admin_orders",
    "admin_tickets",
    "admin_queue",
    "admin_users",
}


class BaleShopBot:

    def __init__(self, client, api, database=None):
        self.client = client
        self.api = api
        self.database = database

        self.users = {}
        self.tickets = {}
        self.photo_requests = {}
        self.search_states = {}

    # -------------------------------------------------
    # ابزارهای عمومی
    # -------------------------------------------------

    @staticmethod
    def user_id(message):
        return str(message.get("from", {}).get("id", ""))

    @staticmethod
    def chat_id(message):
        return message.get("chat", {}).get("id")

    @staticmethod
    def first_name(message):
        return message.get("from", {}).get("first_name") or "کاربر"

    async def send(self, chat_id, text, reply_markup=None):
        payload = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": "HTML",
        }

        if reply_markup:
            payload["reply_markup"] = reply_markup

        response = await self.client.post("sendMessage", json=payload)
        response.raise_for_status()
        return response.json()

    async def photo(self, chat_id, image_url, caption=None, reply_markup=None):
        payload = {
            "chat_id": chat_id,
            "photo": image_url,
        }

        if caption:
            payload["caption"] = caption
            payload["parse_mode"] = "HTML"

        if reply_markup:
            payload["reply_markup"] = reply_markup

        response = await self.client.post("sendPhoto", json=payload)
        response.raise_for_status()
        return response.json()

    async def answer_callback(self, callback_id, text=None):
        payload = {"callback_query_id": callback_id}

        if text:
            payload["text"] = text

        try:
            await self.client.post("answerCallbackQuery", json=payload)
        except Exception:
            logger.exception("Callback answer failed")

    async def send_admin(self, text):
        try:
            return await self.send(int(ADMIN_ID), text)
        except Exception:
            logger.exception("Admin message failed")
            return None

    # -------------------------------------------------
    # وضعیت مکالمه
    # -------------------------------------------------

    def set_state(self, user_id, state, data=None):
        user_id = str(user_id)
        data = data or {}

        self.users[user_id] = {
            "state": state,
            **data
        }

        self.tickets.pop(user_id, None)
        self.photo_requests.pop(user_id, None)
        self.search_states.pop(user_id, None)

        if self.database:
            try:
                self.database.set_state(user_id, state, data)
            except Exception:
                logger.exception("Saving conversation state failed")

    def get_state(self, user_id):
        user_id = str(user_id)

        if user_id in self.users:
            return self.users[user_id]

        if not self.database:
            return {}

        try:
            saved = self.database.get_state(user_id)

            if not saved:
                return {}

            data = saved.get("data") or {}

            if not isinstance(data, dict):
                data = {}

            result = {
                "state": saved.get("state"),
                **data
            }

            self.users[user_id] = result
            return result

        except Exception:
            logger.exception("Loading conversation state failed")
            return {}

    def clear_state(self, user_id):
        user_id = str(user_id)

        self.users.pop(user_id, None)
        self.tickets.pop(user_id, None)
        self.photo_requests.pop(user_id, None)
        self.search_states.pop(user_id, None)

        if self.database:
            try:
                self.database.clear_state(user_id)
            except Exception:
                logger.exception("Clearing conversation state failed")

    # -------------------------------------------------
    # منوها
    # -------------------------------------------------

    def main_keyboard(self):
        return {
            "keyboard": [
                [
                    {"text": "🛍 مشاهده محصولات"},
                    {"text": "🔍 جستجوی محصولات"}
                ],
                [
                    {"text": "📦 پیگیری سفارش"},
                    {"text": "📸 دریافت عکس غیرژورنالی"}
                ],
                [
                    {"text": "🎧 پشتیبانی"},
                    {"text": "🛒 خرید عمده"}
                ],
                [
                    {"text": "🤝 همکاری با ارسا شاپ"},
                    {"text": "☎️ مشاوره و تماس"}
                ],
                [
                    {"text": "🌐 ورود به سایت ارسا شاپ"}
                ],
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
    # عضویت اجباری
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

            return member.get("status") in (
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
    # کاربر
    # -------------------------------------------------

    def save_user(self, message):
        if not self.database:
            return

        try:
            self.database.save_user(
                user_id=self.user_id(message),
                first_name=self.first_name(message),
                username=message.get("from", {}).get("username")
            )
        except Exception:
            logger.exception("Saving user failed")

    async def start(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)

        if not user_id or not chat_id:
            return

        self.save_user(message)

        if not await self.is_member(user_id):
            await self.membership_required(chat_id)
            return

        if self.database:
            try:
                self.database.set_membership(user_id, True)
            except Exception:
                logger.exception("Saving membership failed")

        await self.send(
            chat_id,
            WELCOME,
            reply_markup=self.main_keyboard()
        )

    # -------------------------------------------------
    # محصولات
    # -------------------------------------------------

    async def categories(self, chat_id):
        keyboard = [
            [{"text": name}]
            for name in VIRTUAL_CATEGORIES
        ]

        keyboard.append([{"text": "🔙 بازگشت به منوی اصلی"}])

        await self.send(
            chat_id,
            "🛍 <b>دسته‌بندی محصولات ارسا شاپ</b>\n\nدسته موردنظر را انتخاب کنید:",
            reply_markup={
                "keyboard": keyboard,
                "resize_keyboard": True
            }
        )

    async def show_products(self, chat_id):
        await self.categories(chat_id)

    async def virtual_products(self, chat_id, category_name):
        category_ids = VIRTUAL_CATEGORIES.get(category_name)

        if not category_ids:
            await self.send(chat_id, "دسته‌بندی پیدا نشد.")
            return

        try:
            products = await self.api.all_products()

            if isinstance(products, dict):
                products = products.get("data", [])

            selected = []

            for product in products or []:
                if not isinstance(product, dict):
                    continue

                category = product.get("main_category") or {}

                if not isinstance(category, dict):
                    continue

                if str(category.get("id")) in [str(x) for x in category_ids]:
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
            await self.send(chat_id, SHOP_ERROR)

    async def show_product_card(self, chat_id, product):
        if not product.get("id"):
            return

        try:
            url = product_url(product)
            keyboard = {
                "inline_keyboard": [
                    [{"text": "👁 مشاهده محصول", "url": url}],
                    [{"text": "🛒 خرید محصول", "url": url}]
                ]
            }

            caption = summary(product)
            image = main_image(product)

            if image:
                await self.photo(chat_id, image, caption, keyboard)
            else:
                await self.send(chat_id, caption, keyboard)

        except Exception:
            logger.exception("Product card failed")
            try:
                await self.send(chat_id, summary(product))
            except Exception:
                logger.exception("Product fallback failed")

    async def product_detail(self, chat_id, product_id):
        try:
            product = await self.api.product(product_id)

            if not isinstance(product, dict):
                await self.send(chat_id, "محصول پیدا نشد.")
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
                parts.extend(["", "🎨 <b>تنوع محصول</b>", escape(variants)])

            if specs:
                parts.extend(["", "📋 <b>مشخصات محصول</b>", escape(specs)])

            url = product_url(product)

            keyboard = {
                "inline_keyboard": [
                    [{"text": "👁 مشاهده محصول", "url": url}],
                    [{"text": "🛒 خرید محصول", "url": url}]
                ]
            }

            image = main_image(product)
            content = "\n".join(parts)

            if image:
                await self.photo(chat_id, image, content, keyboard)
            else:
                await self.send(chat_id, content, keyboard)

        except Exception:
            logger.exception("Product detail failed")
            await self.send(chat_id, SHOP_ERROR)

    # -------------------------------------------------
    # جستجو
    # -------------------------------------------------

    async def search(self, chat_id, query):
        try:
            products = await self.api.search(query)

            if isinstance(products, dict):
                products = products.get("data", [])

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
    # پیگیری سفارش
    # -------------------------------------------------

    async def ask_order_number(self, chat_id, user_id):
        self.set_state(user_id, "tracking")

        await self.send(
            chat_id,
            "📦 لطفاً شماره سفارش خود را ارسال کنید.\n\n"
            "پس از دریافت اطلاعات سفارش، وضعیت و کد رهگیری برای شما نمایش داده می‌شود.",
            reply_markup=self.back_keyboard()
        )

    @staticmethod
    def find_order_value(obj, keys):
        """
        جستجوی مقدار در ساختارهای تو در توی پاسخ API.
        """

        if isinstance(obj, dict):
            for key in keys:
                value = obj.get(key)

                if value not in (None, ""):
                    return value

            for value in obj.values():
                found = BaleShopBot.find_order_value(value, keys)

                if found not in (None, ""):
                    return found

        elif isinstance(obj, list):
            for item in obj:
                found = BaleShopBot.find_order_value(item, keys)

                if found not in (None, ""):
                    return found

        return None

    @staticmethod
    def normalize_order_status(status):
        if isinstance(status, dict):
            status = (
                status.get("value")
                or status.get("name")
                or status.get("title")
                or status.get("label")
            )

        if status is None:
            return ""

        return (
            str(status)
            .strip()
            .lower()
            .replace(" ", "_")
            .replace("-", "_")
        )

    async def track_order(self, chat_id, order_number, user_id):
        """
        دریافت وضعیت و کد رهگیری سفارش از API فروشگاه.
        در صورت نبود اطلاعات، درخواست بررسی برای ادمین ارسال می‌شود.
        """

        try:
            # دریافت سفارش از API
            order = await self.api.order(order_number)

            if not isinstance(order, dict):
                logger.warning(
                    "Unexpected order response type: %s",
                    type(order).__name__
                )

                await self.request_tracking_code(
                    chat_id,
                    user_id,
                    order_number
                )
                return

            # استخراج داده اصلی پاسخ
            data = order.get("data", order)

            if isinstance(data, list):
                data = data[0] if data else {}

            if not isinstance(data, dict):
                data = order

            # استخراج وضعیت سفارش
            status = self.find_order_value(
                data,
                [
                    "status_display",
                    "status_name",
                    "order_status",
                    "shipping_status",
                    "delivery_status",
                    "status",
                ]
            )

            # استخراج کد رهگیری
            tracking_code = self.find_order_value(
                data,
                [
                    "tracking_code",
                    "tracking_number",
                    "post_tracking_code",
                    "postal_tracking_code",
                    "parcel_tracking_number",
                    "consignment_number",
                    "shipment_code",
                    "shipping_code",
                    "post_code",
                    "barcode",
                ]
            )

            # استخراج نام حامل یا شرکت ارسال‌کننده، در صورت وجود
            carrier = self.find_order_value(
                data,
                [
                    "shipping_company",
                    "carrier_name",
                    "delivery_company",
                    "post_company",
                ]
            )

            # ترجمه وضعیت
            normalized_status = self.normalize_order_status(status)

            translated_status = STATUS_TRANSLATIONS.get(
                normalized_status,
                str(status).strip() if status else "در حال بررسی"
            )

            # ساخت پیام مشتری
            order_text = (
                "📦 <b>اطلاعات سفارش شما</b>\n\n"
                f"🔢 شماره سفارش: <code>{escape(str(order_number))}</code>\n"
                f"📋 وضعیت سفارش: <b>{escape(translated_status)}</b>\n"
            )

            if carrier:
                order_text += (
                    f"🚚 شرکت ارسال‌کننده: {escape(str(carrier))}\n"
                )

            if tracking_code:
                tracking_code = str(tracking_code).strip()

                order_text += (
                    "\n📮 <b>کد رهگیری مرسوله:</b>\n"
                    f"<code>{escape(tracking_code)}</code>\n\n"
                    "برای پیگیری مرسوله روی دکمه زیر بزنید."
                )

                keyboard = {
                    "inline_keyboard": [
                        [{
                            "text": "🚚 پیگیری مرسوله پستی",
                            "url": "https://tracking.post.ir/"
                        }],
                        [{
                            "text": "🔙 بازگشت به منوی اصلی",
                            "callback_data": "back"
                        }]
                    ]
                }

                self.clear_state(user_id)

                await self.send(
                    chat_id,
                    order_text,
                    reply_markup=keyboard
                )

                return

            # سفارش پیدا شده اما کد رهگیری هنوز ثبت نشده
            order_text += (
                "\n📮 کد رهگیری هنوز برای این سفارش ثبت نشده است.\n\n"
                "درخواست بررسی برای پشتیبانی ارسال می‌شود."
            )

            await self.send(chat_id, order_text)

            await self.request_tracking_code(
                chat_id,
                user_id,
                order_number
            )

        except Exception:
            logger.exception(
                "Order tracking failed: %s",
                order_number
            )

            await self.request_tracking_code(
                chat_id,
                user_id,
                order_number
            )

    async def request_tracking_code(self, chat_id, user_id, order_number):
        request_id = None

        try:
            if self.database:
                request_id = self.database.save_tracking_request(
                    user_id,
                    order_number
                )

            await self.send_admin(
                "📩 <b>درخواست بررسی سفارش</b>\n\n"
                f"شماره سفارش: {escape(str(order_number))}\n"
                f"شناسه مشتری: <code>{escape(str(user_id))}</code>\n"
                f"شناسه درخواست: {escape(str(request_id or 'نامشخص'))}\n\n"
                "لطفاً سفارش را بررسی و نتیجه را به مشتری اعلام کنید."
            )

            self.clear_state(user_id)

            await self.send(
                chat_id,
                "✅ درخواست بررسی سفارش شما برای پشتیبانی ارسا شاپ ارسال شد.",
                reply_markup=self.main_keyboard()
            )

        except Exception:
            logger.exception("Tracking request failed")
            await self.send(
                chat_id,
                "ثبت درخواست با خطا مواجه شد. لطفاً دوباره تلاش کنید."
            )

    # -------------------------------------------------
    # درخواست عکس
    # -------------------------------------------------

    async def ask_photo_request(self, chat_id, user_id):
        self.set_state(user_id, "photo_request")

        await self.send(
            chat_id,
            "📸 لطفاً نام محصول یا لینک آن را ارسال کنید تا درخواست عکس غیرژورنالی ثبت شود.",
            reply_markup=self.back_keyboard()
        )

    async def handle_photo_request(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        content = (message.get("text") or "").strip()

        if self.get_state(user_id).get("state") != "photo_request":
            return False

        if not content:
            await self.send(chat_id, "لطفاً نام محصول یا لینک آن را ارسال کنید.")
            return True

        try:
            ticket_id = None

            if self.database:
                ticket_id = self.database.save_ticket(user_id, content)

            await self.send_admin(
                "📸 <b>درخواست عکس غیرژورنالی</b>\n\n"
                f"شناسه مشتری: <code>{escape(user_id)}</code>\n"
                f"شماره درخواست: {escape(str(ticket_id or 'نامشخص'))}\n"
                f"درخواست: {escape(content)}"
            )

            self.clear_state(user_id)

            await self.send(
                chat_id,
                "درخواست شما ثبت شد. همکاران ارسا شاپ پیگیری می‌کنند.",
                reply_markup=self.main_keyboard()
            )

        except Exception:
            logger.exception("Photo request failed")
            await self.send(chat_id, "ثبت درخواست با خطا مواجه شد.")

        return True

    # -------------------------------------------------
    # پشتیبانی
    # -------------------------------------------------

    async def support(self, chat_id, user_id):
        self.set_state(user_id, "support")

        await self.send(
            chat_id,
            "🎧 پیام خود را برای پشتیبانی ارسال کنید.",
            reply_markup=self.back_keyboard()
        )

    async def forward_to_support(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        content = (message.get("text") or "").strip()

        if self.get_state(user_id).get("state") != "support":
            return False

        if not content:
            await self.send(chat_id, "لطفاً پیام خود را به‌صورت متن ارسال کنید.")
            return True

        try:
            ticket_id = None

            if self.database:
                ticket_id = self.database.save_ticket(user_id, content)

            await self.send_admin(
                "🎧 <b>پیام جدید پشتیبانی</b>\n\n"
                f"شناسه مشتری: <code>{escape(user_id)}</code>\n"
                f"شماره تیکت: {escape(str(ticket_id or 'نامشخص'))}\n\n"
                f"{escape(content)}\n\n"
                f"/reply {user_id} متن پاسخ"
            )

            self.clear_state(user_id)

            await self.send(
                chat_id,
                "پیام شما برای پشتیبانی ارسال شد.",
                reply_markup=self.main_keyboard()
            )

        except Exception:
            logger.exception("Support forwarding failed")
            await self.send(chat_id, "ارسال پیام با خطا مواجه شد.")

        return True

    # -------------------------------------------------
    # پاسخ ادمین
    # -------------------------------------------------

    async def admin_reply(self, message):
        if self.user_id(message) != ADMIN_ID:
            return False

        content = message.get("text") or ""

        if not content.startswith("/reply"):
            return False

        parts = content.split(maxsplit=2)

        if len(parts) < 3:
            await self.send(
                self.chat_id(message),
                "فرمت پاسخ:\n/reply شناسه_کاربر متن_پاسخ"
            )
            return True

        target_id = parts[1]
        reply_text = parts[2]

        try:
            await self.send(
                int(target_id),
                "📩 <b>پاسخ پشتیبانی ارسا شاپ</b>\n\n" + escape(reply_text)
            )

            await self.send(self.chat_id(message), "✅ پاسخ برای مشتری ارسال شد.")

        except Exception:
            logger.exception("Admin reply failed")
            await self.send(self.chat_id(message), "ارسال پاسخ انجام نشد.")

        return True

    # -------------------------------------------------
    # پنل مدیریت
    # -------------------------------------------------

    async def admin_panel(self, chat_id, user_id):
        if user_id != ADMIN_ID:
            return

        await self.send(
            chat_id,
            "🔐 <b>پنل مدیریت ارسا شاپ</b>\n\nبخش موردنظر را انتخاب کنید:",
            reply_markup={
                "inline_keyboard": [
                    [{"text": "📦 سفارش‌های ثبت‌شده", "callback_data": "admin_orders"}],
                    [{"text": "🎧 درخواست‌های پشتیبانی", "callback_data": "admin_tickets"}],
                    [{"text": "📢 صف انتشار کانال", "callback_data": "admin_queue"}],
                    [{"text": "📊 آمار کاربران", "callback_data": "admin_users"}],
                    [{"text": "🔎 بررسی محصولات جدید", "callback_data": "scan_products"}]
                ]
            }
        )

    async def admin_orders(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            orders = self.database.get_all_orders()

            if not orders:
                await self.send(chat_id, "سفارشی برای نمایش وجود ندارد.")
                return

            for order in orders[:20]:
                details = order.get("details") or {}

                if not isinstance(details, dict):
                    details = {}

                amount = order.get("amount") or 0

                try:
                    amount_text = f"{int(amount):,} تومان"
                except (TypeError, ValueError):
                    amount_text = "ثبت نشده"

                status = str(order.get("status") or "pending").lower()
                translated = STATUS_TRANSLATIONS.get(status, "در حال بررسی")

                order_number = order.get("order_number") or order.get("id")
                product_name = (
                    details.get("product_name")
                    or details.get("product")
                    or "ثبت نشده"
                )

                await self.send(
                    chat_id,
                    "📦 <b>سفارش ثبت‌شده</b>\n\n"
                    f"شماره: {escape(str(order_number))}\n"
                    f"شناسه مشتری: <code>{escape(str(order.get('user_id', '')))}</code>\n"
                    f"محصول: {escape(str(product_name))}\n"
                    f"مبلغ: {amount_text}\n"
                    f"وضعیت: {translated}"
                )

        except Exception:
            logger.exception("Admin orders failed")
            await self.send(chat_id, "خطا در دریافت سفارش‌ها.")

    async def admin_tickets(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            tickets = self.database.get_open_tickets()

            if not tickets:
                await self.send(chat_id, "درخواست پشتیبانی بازی وجود ندارد.")
                return

            for ticket in tickets:
                await self.send(
                    chat_id,
                    "🎧 <b>درخواست پشتیبانی</b>\n\n"
                    f"شماره: {escape(str(ticket.get('id', '')))}\n"
                    f"کاربر: <code>{escape(str(ticket.get('user_id', '')))}</code>\n"
                    f"پیام: {escape(str(ticket.get('message') or ''))}\n\n"
                    f"/reply {ticket.get('user_id', '')} متن پاسخ"
                )

        except Exception:
            logger.exception("Admin tickets failed")
            await self.send(chat_id, "خطا در دریافت درخواست‌ها.")

    async def admin_queue(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            posts = self.database.get_channel_queue()

            if not posts:
                await self.send(chat_id, "صف انتشار خالی است.")
                return

            for post in posts:
                content = post.get("content") or {}

                if not isinstance(content, dict):
                    content = {}

                item_id = post.get("id")

                keyboard = {
                    "inline_keyboard": [[
                        {
                            "text": "✅ تأیید انتشار",
                            "callback_data": f"approve_post:{item_id}"
                        },
                        {
                            "text": "❌ رد کردن",
                            "callback_data": f"reject_post:{item_id}"
                        }
                    ]]
                }

                caption = content.get("caption") or "پیش‌نویس محصول"
                image = content.get("image")

                text = (
                    "📢 <b>پیش‌نویس انتشار</b>\n"
                    f"شماره: {escape(str(item_id))}\n\n"
                    f"{caption}"
                )

                if image:
                    await self.photo(chat_id, image, text, keyboard)
                else:
                    await self.send(chat_id, text, keyboard)

        except Exception:
            logger.exception("Admin queue failed")
            await self.send(chat_id, "خطا در دریافت صف انتشار.")

    async def admin_users(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            count = self.database.get_user_count()

            await self.send(
                chat_id,
                "📊 <b>آمار کاربران ارسا شاپ</b>\n\n"
                f"تعداد کاربران ثبت‌شده: <b>{count}</b>"
            )

        except Exception:
            logger.exception("Admin users failed")
            await self.send(chat_id, "خطا در دریافت آمار کاربران.")

    # -------------------------------------------------
    # دستیار انتشار محصولات
    # -------------------------------------------------

    @staticmethod
    def product_fingerprint(product):
        raw = json.dumps(
            product,
            ensure_ascii=False,
            sort_keys=True,
            default=str
        )

        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def make_channel_caption(self, product):
        name = (
            product.get("name")
            or product.get("title")
            or "محصول جدید ارسا شاپ"
        )

        url = product_url(product)

        price = product.get("price")
        compare_price = product.get("compare_at_price")

        lines = [
            "✨ <b>محصول جدید ارسا شاپ</b>",
            "",
            f"🛍 <b>{escape(str(name))}</b>",
        ]

        if price:
            try:
                lines.append(f"💰 قیمت: <b>{int(price):,} تومان</b>")
            except (TypeError, ValueError):
                lines.append(f"💰 قیمت: {escape(str(price))}")

        if compare_price:
            try:
                lines.append(f"🏷 قیمت قبلی: {int(compare_price):,} تومان")
            except (TypeError, ValueError):
                pass

        description = description_text(product)

        if description:
            clean_description = " ".join(str(description).split())

            if len(clean_description) > 350:
                clean_description = clean_description[:347] + "..."

            lines.extend(["", escape(clean_description)])

        lines.extend([
            "",
            "برای مشاهده مشخصات و ثبت خرید:",
            f'<a href="{escape(url, quote=True)}">مشاهده محصول در سایت ارسا شاپ</a>',
            "",
            "🌐 @arasa_shop"
        ])

        return "\n".join(lines)

    async def scan_products_for_channel(self, notify_admin=True):
        if not self.database:
            logger.error("Channel scanner requires database.")
            return 0

        try:
            products = await self.api.all_products()

            if isinstance(products, dict):
                products = products.get("data", [])

            if not isinstance(products, list):
                logger.error("Unexpected products response.")
                return 0

            created = 0

            for product in products:
                if not isinstance(product, dict):
                    continue

                product_id = product.get("id")

                if not product_id:
                    continue

                if self.database.has_published(str(product_id)):
                    continue

                name = product.get("name") or product.get("title")

                if not name:
                    continue

                caption = self.make_channel_caption(product)
                image = main_image(product)

                content = {
                    "caption": caption,
                    "image": image,
                    "url": product_url(product),
                    "name": str(name),
                }

                fingerprint = self.product_fingerprint(product)

                item_id = self.database.add_channel_item(
                    str(product_id),
                    content,
                    fingerprint
                )

                if not item_id:
                    continue

                created += 1

                if notify_admin:
                    keyboard = {
                        "inline_keyboard": [[
                            {
                                "text": "✅ تأیید و انتشار",
                                "callback_data": f"approve_post:{item_id}"
                            },
                            {
                                "text": "❌ رد کردن",
                                "callback_data": f"reject_post:{item_id}"
                            }
                        ]]
                    }

                    preview = (
                        "🤖 <b>دستیار ارسا شاپ</b>\n"
                        "پیش‌نویس محصول جدید آماده بررسی است.\n\n"
                        f"شناسه پیش‌نویس: <code>{item_id}</code>\n\n"
                        f"{caption}"
                    )

                    try:
                        if image:
                            await self.photo(
                                int(ADMIN_ID),
                                image,
                                preview,
                                keyboard
                            )
                        else:
                            await self.send(
                                int(ADMIN_ID),
                                preview,
                                keyboard
                            )

                    except Exception:
                        logger.exception(
                            "Sending product preview failed: %s",
                            product_id
                        )

            logger.info("Channel scan completed. New drafts: %s", created)

            return created

        except Exception:
            logger.exception("Product channel scan failed")
            return 0

    async def publish_channel_item(self, item_id):
        if not self.database:
            return False

        item = self.database.get_channel_item(item_id)

        if not item:
            return False

        if item.get("status") != "approved":
            return False

        content = item.get("content") or {}

        if not isinstance(content, dict):
            return False

        caption = content.get("caption") or "محصول جدید ارسا شاپ"
        image = content.get("image")

        try:
            if image:
                result = await self.photo(
                    CHANNEL_USERNAME,
                    image,
                    caption
                )
            else:
                result = await self.send(
                    CHANNEL_USERNAME,
                    caption
                )

            if not result or not result.get("ok"):
                self.database.set_channel_item_error(
                    item_id,
                    "پاسخ موفق از API بله دریافت نشد."
                )
                return False

            message = result.get("result") or {}
            message_id = message.get("message_id")

            updated = self.database.mark_channel_item_published(
                item_id,
                message_id
            )

            if not updated:
                logger.error("Could not update published queue item %s", item_id)
                return False

            self.database.mark_published(item.get("product_id"))

            return True

        except Exception as exc:
            logger.exception("Channel publishing failed")
            self.database.set_channel_item_error(item_id, str(exc))
            return False

    async def review_channel_item(self, callback, approve):
        user_id = str(callback.get("from", {}).get("id", ""))
        callback_id = callback.get("id")
        message = callback.get("message", {})
        chat_id = message.get("chat", {}).get("id")
        data = callback.get("data") or ""

        if user_id != ADMIN_ID:
            await self.answer_callback(callback_id, "دسترسی غیرمجاز")
            return

        try:
            item_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await self.answer_callback(callback_id, "شناسه پیش‌نویس نامعتبر است.")
            return

        if not self.database:
            await self.answer_callback(callback_id, "دیتابیس در دسترس نیست.")
            return

        if approve:
            changed = self.database.approve_channel_item(item_id)

            if not changed:
                await self.answer_callback(
                    callback_id,
                    "این پیش‌نویس قبلاً بررسی شده است."
                )
                return

            await self.answer_callback(callback_id, "در حال انتشار...")

            success = await self.publish_channel_item(item_id)

            if success:
                await self.send(
                    chat_id,
                    f"✅ پیش‌نویس شماره {item_id} با موفقیت در کانال منتشر شد."
                )
            else:
                await self.send(
                    chat_id,
                    f"⚠️ انتشار پیش‌نویس {item_id} انجام نشد. خطا در صف ثبت شده است."
                )

        else:
            changed = self.database.reject_channel_item(item_id)

            if changed:
                await self.answer_callback(callback_id, "پیش‌نویس رد شد.")

                await self.send(
                    chat_id,
                    f"❌ پیش‌نویس شماره {item_id} رد شد و منتشر نخواهد شد."
                )
            else:
                await self.answer_callback(
                    callback_id,
                    "این پیش‌نویس قبلاً بررسی شده است."
                )

    # -------------------------------------------------
    # خرید عمده و مشاوره
    # -------------------------------------------------

    async def wholesale(self, chat_id):
        await self.send(
            chat_id,
            "🛒 <b>خرید عمده ارسا شاپ</b>\n\n"
            "برای اطلاع از شرایط همکاری و قیمت عمده با واحد فروش تماس بگیرید:\n\n"
            f"☎️ <a href='tel:{WHOLESALE_PHONE}'>{WHOLESALE_PHONE}</a>",
            reply_markup=self.back_keyboard()
        )

    async def consultation(self, chat_id):
        await self.send(
            chat_id,
            "☎️ <b>مشاوره و تماس با ارسا شاپ</b>\n\n"
            f"شماره تماس:\n"
            f"<a href='tel:{WHOLESALE_PHONE}'>{WHOLESALE_PHONE}</a>",
            reply_markup=self.back_keyboard()
        )

    # -------------------------------------------------
    # ثبت‌نام همکاران
    # -------------------------------------------------

    async def partner_registration(self, chat_id, user_id):
        self.set_state(user_id, "partner_name")

        await self.send(
            chat_id,
            "🤝 <b>ثبت‌نام همکاران</b>\n\nنام و نام خانوادگی خود را ارسال کنید.",
            reply_markup=self.back_keyboard()
        )

    # -------------------------------------------------
    # callback
    # -------------------------------------------------

    async def handle_callback(self, callback):
        callback_id = callback.get("id")
        data = callback.get("data") or ""

        message = callback.get("message", {})
        chat_id = message.get("chat", {}).get("id")
        user_id = str(callback.get("from", {}).get("id", ""))

        if not chat_id:
            return

        if data == "check_membership":
            joined = await self.is_member(user_id)

            if joined:
                if self.database:
                    try:
                        self.database.set_membership(user_id, True)
                    except Exception:
                        logger.exception("Membership update failed")

                await self.answer_callback(callback_id, "عضویت تأیید شد.")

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

        if user_id == ADMIN_ID and data == "scan_products":
            await self.answer_callback(callback_id, "بررسی محصولات شروع شد.")

            count = await self.scan_products_for_channel()

            await self.send(
                chat_id,
                f"🔎 بررسی محصولات تمام شد.\n"
                f"تعداد پیش‌نویس‌های جدید: {count}"
            )

            return

        if data.startswith("approve_post:"):
            await self.review_channel_item(callback, True)
            return

        if data.startswith("reject_post:"):
            await self.review_channel_item(callback, False)
            return

        if data in ADMIN_CALLBACKS:
            if user_id != ADMIN_ID:
                await self.answer_callback(callback_id, "دسترسی غیرمجاز")
                return

            await self.answer_callback(callback_id)

            if data == "admin_orders":
                await self.admin_orders(chat_id, user_id)
            elif data == "admin_tickets":
                await self.admin_tickets(chat_id, user_id)
            elif data == "admin_queue":
                await self.admin_queue(chat_id, user_id)
            elif data == "admin_users":
                await self.admin_users(chat_id, user_id)

            return

        if not await self.is_member(user_id):
            await self.answer_callback(callback_id, "ابتدا عضو کانال شوید.")
            await self.membership_required(chat_id)
            return

        await self.answer_callback(callback_id)

        if data.startswith("request_tracking:"):
            number = data.split(":", 1)[1]

            await self.request_tracking_code(
                chat_id,
                user_id,
                number
            )

            return

        if data == "back":
            self.clear_state(user_id)

            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard()
            )

    # -------------------------------------------------
    # پردازش پیام کاربران
    # -------------------------------------------------

    async def handle(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        content = (message.get("text") or "").strip()

        if not user_id or not chat_id:
            return

        if content == "/myid":
            await self.send(
                chat_id,
                f"🆔 شناسه عددی شما:\n<code>{user_id}</code>"
            )
            return

        if content == "/start":
            self.clear_state(user_id)
            await self.start(message)
            return

        if user_id == ADMIN_ID:
            if content == "/admin":
                await self.admin_panel(chat_id, user_id)
                return

            if await self.admin_reply(message):
                return

        if not await self.is_member(user_id):
            await self.membership_required(chat_id)
            return

        self.save_user(message)

        if self.database:
            try:
                self.database.set_membership(user_id, True)
            except Exception:
                logger.exception("Membership update failed")

        if content == "🔙 بازگشت به منوی اصلی":
            self.clear_state(user_id)

            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard()
            )

            return

        state = self.get_state(user_id)
        current_state = state.get("state")

        if current_state == "photo_request":
            await self.handle_photo_request(message)
            return

        if current_state == "support":
            await self.forward_to_support(message)
            return

        if current_state == "tracking":
            order_number = parse_order_number(content)

            if not order_number:
                await self.send(
                    chat_id,
                    "شماره سفارش معتبر نیست. لطفاً دوباره تلاش کنید.",
                    reply_markup=self.back_keyboard()
                )
                return

            await self.track_order(
                chat_id,
                order_number,
                user_id
            )

            return

        if current_state == "partner_name":
            self.set_state(
                user_id,
                "partner_phone",
                {"name": content}
            )

            await self.send(chat_id, "شماره تماس خود را ارسال کنید.")
            return

        if current_state == "partner_phone":
            self.set_state(
                user_id,
                "partner_address",
                {
                    "name": state.get("name", ""),
                    "phone": content
                }
            )

            await self.send(
                chat_id,
                "آدرس خود را ارسال کنید.\nوارد کردن کد پستی الزامی نیست."
            )

            return

        if current_state == "partner_address":
            full_name = state.get("name", "")
            phone = state.get("phone", "")

            try:
                if self.database:
                    self.database.save_partner(
                        user_id,
                        full_name,
                        phone,
                        content
                    )

                self.clear_state(user_id)

                await self.send_admin(
                    "🤝 <b>درخواست همکاری جدید</b>\n\n"
                    f"شناسه کاربر: <code>{escape(user_id)}</code>\n"
                    f"نام: {escape(full_name)}\n"
                    f"تلفن: {escape(phone)}\n"
                    f"آدرس: {escape(content)}"
                )

                await self.send(
                    chat_id,
                    "✅ درخواست همکاری شما ثبت شد.",
                    reply_markup=self.main_keyboard()
                )

            except Exception:
                logger.exception("Partner registration failed")
                await self.send(chat_id, "ثبت درخواست همکاری با خطا مواجه شد.")

            return

        if current_state == "search":
            self.clear_state(user_id)
            await self.search(chat_id, content)
            return

        if content == "🛍 مشاهده محصولات":
            self.clear_state(user_id)
            await self.show_products(chat_id)
            return

        if content in VIRTUAL_CATEGORIES:
            self.clear_state(user_id)
            await self.virtual_products(chat_id, content)
            return

        if content == "🔍 جستجوی محصولات":
            self.set_state(user_id, "search")

            await self.send(
                chat_id,
                "نام محصول موردنظر را ارسال کنید.",
                reply_markup=self.back_keyboard()
            )

            return

        if content == "📦 پیگیری سفارش":
            await self.ask_order_number(chat_id, user_id)
            return

        if content == "📸 دریافت عکس غیرژورنالی":
            await self.ask_photo_request(chat_id, user_id)
            return

        if content == "🎧 پشتیبانی":
            await self.support(chat_id, user_id)
            return

        normalized = content.replace(" ", "").replace("‌", "")

        if normalized in ("🛒خریدعمده", "📦خریدعمده", "خریدعمده"):
            self.clear_state(user_id)
            await self.wholesale(chat_id)
            return

        if content == "☎️ مشاوره و تماس":
            self.clear_state(user_id)
            await self.consultation(chat_id)
            return

        if content == "🤝 همکاری با ارسا شاپ":
            await self.partner_registration(chat_id, user_id)
            return

        if content == "🌐 ورود به سایت ارسا شاپ":
            self.clear_state(user_id)

            await self.send(
                chat_id,
                f"برای ورود به فروشگاه روی لینک زیر بزنید:\n{SITE_URL}",
                reply_markup=SITE_BUTTON
            )

            return

        await self.send(
            chat_id,
            "لطفاً یکی از گزینه‌های منو را انتخاب کنید.",
            reply_markup=self.main_keyboard()
        )
