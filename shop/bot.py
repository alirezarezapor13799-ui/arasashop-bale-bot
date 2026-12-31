
import logging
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

        # وضعیت‌های موقت مکالمه کاربران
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
            await self.send(int(ADMIN_ID), text)
        except Exception:
            logger.exception("Admin message failed")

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
                [
                    {"text": "🔙 بازگشت به منوی اصلی"}
                ]
            ],
            "resize_keyboard": True
        }

    def membership_keyboard(self):
        return {
            "inline_keyboard": [
                [
                    {
                        "text": "📢 عضویت در کانال ارسا شاپ",
                        "url": CHANNEL_URL
                    }
                ],
                [
                    {
                        "text": "✅ بررسی عضویت",
                        "callback_data": "check_membership"
                    }
                ]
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
    # ثبت کاربر و شروع ربات
    # -------------------------------------------------

    def save_user(self, message):
        if not self.database:
            return

        user_id = self.user_id(message)

        try:
            self.database.save_user(
                user_id=user_id,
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

        keyboard.append([
            {"text": "🔙 بازگشت به منوی اصلی"}
        ])

        await self.send(
            chat_id,
            "🛍 <b>دسته‌بندی محصولات ارسا شاپ</b>\n\n"
            "دسته موردنظر را انتخاب کنید:",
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
            await self.send(
                chat_id,
                "دسته‌بندی پیدا نشد."
            )
            return

        try:
            products = await self.api.all_products()
            selected = []

            for product in products:
                if not isinstance(product, dict):
                    continue

                category = product.get("main_category") or {}

                if not isinstance(category, dict):
                    continue

                category_id = category.get("id")

                if str(category_id) in [
                    str(item) for item in category_ids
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
                await self.show_product_card(
                    chat_id,
                    product
                )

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
                    [
                        {
                            "text": "👁 مشاهده محصول",
                            "url": url
                        }
                    ],
                    [
                        {
                            "text": "🛒 خرید محصول",
                            "url": url
                        }
                    ]
                ]
            }

            caption = summary(product)
            image = main_image(product)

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
                    keyboard
                )

        except Exception:
            logger.exception("Product card failed")

            try:
                await self.send(
                    chat_id,
                    summary(product)
                )
            except Exception:
                logger.exception("Product fallback failed")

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
                escape(
                    description_text(product)
                    or "توضیحی ثبت نشده است."
                )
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
                    "📋 <b>مشخصات محصول</b>",
                    escape(specs)
                ])

            url = product_url(product)

            keyboard = {
                "inline_keyboard": [
                    [
                        {
                            "text": "👁 مشاهده محصول",
                            "url": url
                        }
                    ],
                    [
                        {
                            "text": "🛒 خرید محصول",
                            "url": url
                        }
                    ]
                ]
            }

            image = main_image(product)
            content = "\n".join(parts)

            if image:
                await self.photo(
                    chat_id,
                    image,
                    content,
                    keyboard
                )
            else:
                await self.send(
                    chat_id,
                    content,
                    keyboard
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
                await self.show_product_card(
                    chat_id,
                    product
                )

        except Exception:
            logger.exception("Search failed")
            await self.send(chat_id, SHOP_ERROR)

    # -------------------------------------------------
    # پیگیری سفارش
    # -------------------------------------------------

    async def ask_order_number(self, chat_id, user_id):
        self.users[user_id] = {
            "state": "tracking"
        }

        await self.send(
            chat_id,
            "📦 لطفاً شماره سفارش خود را ارسال کنید.\n\n"
            "درخواست بررسی سفارش برای پشتیبانی ارسا شاپ ارسال می‌شود.",
            reply_markup=self.back_keyboard()
        )

    async def track_order(self, chat_id, order_number, user_id):
        # مسیر API سفارش‌ها هنوز تأیید نشده است.
        # بنابراین وضعیت سفارش حدس زده نمی‌شود.
        await self.request_tracking_code(
            chat_id,
            user_id,
            order_number
        )

    async def request_tracking_code(
        self,
        chat_id,
        user_id,
        order_number
    ):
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
                "لطفاً سفارش را در سایت بررسی کنید و کد رهگیری را به مشتری اعلام کنید."
            )

            await self.send(
                chat_id,
                "✅ درخواست بررسی سفارش شما برای پشتیبانی ارسا شاپ ارسال شد.\n\n"
                "پس از بررسی، نتیجه و اطلاعات رهگیری به شما اعلام می‌شود.",
                reply_markup=self.main_keyboard()
            )

        except Exception:
            logger.exception("Tracking request failed")

            await self.send(
                chat_id,
                "ثبت درخواست با خطا مواجه شد. لطفاً دوباره تلاش کنید."
            )

    # -------------------------------------------------
    # درخواست عکس غیرژورنالی
    # -------------------------------------------------

    async def ask_photo_request(self, chat_id, user_id):
        self.photo_requests[user_id] = True

        await self.send(
            chat_id,
            "📸 لطفاً نام محصول یا لینک آن را ارسال کنید تا درخواست عکس غیرژورنالی برای پشتیبانی ثبت شود.",
            reply_markup=self.back_keyboard()
        )

    async def handle_photo_request(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        content = (message.get("text") or "").strip()

        if user_id not in self.photo_requests:
            return False

        if not content:
            await self.send(
                chat_id,
                "لطفاً نام محصول یا لینک آن را به‌صورت متن ارسال کنید."
            )
            return True

        self.photo_requests.pop(user_id, None)

        ticket_id = None

        try:
            if self.database:
                ticket_id = self.database.save_ticket(
                    user_id,
                    content
                )

            await self.send_admin(
                "📸 <b>درخواست عکس غیرژورنالی</b>\n\n"
                f"شناسه مشتری: <code>{escape(user_id)}</code>\n"
                f"شماره درخواست: {escape(str(ticket_id or 'نامشخص'))}\n"
                f"درخواست: {escape(content)}"
            )

            await self.send(
                chat_id,
                "درخواست شما ثبت شد. همکاران ارسا شاپ پیگیری می‌کنند.",
                reply_markup=self.main_keyboard()
            )

        except Exception:
            logger.exception("Photo request failed")

            await self.send(
                chat_id,
                "ثبت درخواست با خطا مواجه شد. لطفاً دوباره تلاش کنید."
            )

        return True

    # -------------------------------------------------
    # پشتیبانی
    # -------------------------------------------------

    async def support(self, chat_id, user_id):
        self.tickets[user_id] = True

        await self.send(
            chat_id,
            "🎧 پیام خود را برای پشتیبانی ارسال کنید.",
            reply_markup=self.back_keyboard()
        )

    async def forward_to_support(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        content = (message.get("text") or "").strip()

        if user_id not in self.tickets:
            return False

        if not content:
            await self.send(
                chat_id,
                "لطفاً پیام پشتیبانی را به‌صورت متن ارسال کنید."
            )
            return True

        self.tickets.pop(user_id, None)

        ticket_id = None

        try:
            if self.database:
                ticket_id = self.database.save_ticket(
                    user_id,
                    content
                )

            await self.send_admin(
                "🎧 <b>پیام جدید پشتیبانی</b>\n\n"
                f"شناسه مشتری: <code>{escape(user_id)}</code>\n"
                f"شماره تیکت: {escape(str(ticket_id or 'نامشخص'))}\n\n"
                f"{escape(content)}\n\n"
                f"برای پاسخ:\n/reply {user_id} متن پاسخ"
            )

            await self.send(
                chat_id,
                "پیام شما برای پشتیبانی ارسال شد.",
                reply_markup=self.main_keyboard()
            )

        except Exception:
            logger.exception("Support forwarding failed")

            await self.send(
                chat_id,
                "ارسال پیام با خطا مواجه شد. لطفاً دوباره تلاش کنید."
            )

        return True

    # -------------------------------------------------
    # پاسخ ادمین به مشتری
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
                "📩 <b>پاسخ پشتیبانی ارسا شاپ</b>\n\n"
                + escape(reply_text)
            )

            await self.send(
                self.chat_id(message),
                "✅ پاسخ برای مشتری ارسال شد."
            )

        except Exception:
            logger.exception("Admin reply failed")

            await self.send(
                self.chat_id(message),
                "ارسال پاسخ انجام نشد. شناسه کاربر را بررسی کنید."
            )

        return True

    # -------------------------------------------------
    # پنل مدیریت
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
                    [
                        {
                            "text": "📦 سفارش‌های ثبت‌شده در ربات",
                            "callback_data": "admin_orders"
                        }
                    ],
                    [
                        {
                            "text": "🎧 درخواست‌های پشتیبانی",
                            "callback_data": "admin_tickets"
                        }
                    ],
                    [
                        {
                            "text": "📢 صف انتشار کانال",
                            "callback_data": "admin_queue"
                        }
                    ],
                    [
                        {
                            "text": "📊 آمار کاربران",
                            "callback_data": "admin_users"
                        }
                    ]
                ]
            }
        )

    async def admin_orders(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            orders = self.database.get_all_orders()

            if not orders:
                await self.send(
                    chat_id,
                    "سفارشی برای نمایش وجود ندارد."
                )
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

                status = str(
                    order.get("status") or "pending"
                ).lower()

                translated = STATUS_TRANSLATIONS.get(
                    status,
                    "در حال بررسی"
                )

                order_number = (
                    order.get("order_number")
                    or order.get("id")
                )

                product_name = (
                    details.get("product_name")
                    or details.get("product")
                    or "در اطلاعات سفارش ثبت نشده"
                )

                await self.send(
                    chat_id,
                    "📦 <b>سفارش ثبت‌شده در ربات</b>\n\n"
                    f"شماره: {escape(str(order_number))}\n"
                    f"شناسه مشتری: <code>{escape(str(order.get('user_id', '')))}</code>\n"
                    f"محصول: {escape(str(product_name))}\n"
                    f"مبلغ: {amount_text}\n"
                    f"وضعیت: {translated}"
                )

        except Exception:
            logger.exception("Admin orders failed")

            await self.send(
                chat_id,
                "خطا در دریافت سفارش‌ها از دیتابیس."
            )

    async def admin_tickets(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            tickets = self.database.get_open_tickets()

            if not tickets:
                await self.send(
                    chat_id,
                    "درخواست پشتیبانی بازی وجود ندارد."
                )
                return

            for ticket in tickets:
                await self.send(
                    chat_id,
                    "🎧 <b>درخواست پشتیبانی</b>\n\n"
                    f"شماره: {escape(str(ticket.get('id', '')))}\n"
                    f"کاربر: <code>{escape(str(ticket.get('user_id', '')))}</code>\n"
                    f"پیام: {escape(str(ticket.get('message') or ''))}\n\n"
                    f"برای پاسخ:\n"
                    f"/reply {ticket.get('user_id', '')} متن پاسخ"
                )

        except Exception:
            logger.exception("Admin tickets failed")

            await self.send(
                chat_id,
                "خطا در دریافت درخواست‌های پشتیبانی."
            )

    async def admin_queue(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            posts = self.database.get_channel_queue()

            if not posts:
                await self.send(
                    chat_id,
                    "صف انتشار خالی است."
                )
                return

            for post in posts:
                await self.send(
                    chat_id,
                    "📢 <b>آیتم صف انتشار کانال</b>\n\n"
                    f"شماره: {escape(str(post.get('id', '')))}\n"
                    f"محصول: {escape(str(post.get('product_id', 'نامشخص')))}"
                )

        except Exception:
            logger.exception("Admin queue failed")

            await self.send(
                chat_id,
                "خطا در دریافت صف انتشار کانال."
            )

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

            await self.send(
                chat_id,
                "خطا در دریافت آمار کاربران."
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
        self.users[user_id] = {
            "state": "partner_name"
        }

        await self.send(
            chat_id,
            "🤝 <b>ثبت‌نام همکاران</b>\n\n"
            "نام و نام خانوادگی خود را ارسال کنید.",
            reply_markup=self.back_keyboard()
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

        # بررسی عضویت
        if data == "check_membership":
            joined = await self.is_member(user_id)

            if joined:
                if self.database:
                    try:
                        self.database.set_membership(
                            user_id,
                            True
                        )
                    except Exception:
                        logger.exception(
                            "Membership database update failed"
                        )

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

        # دسترسی مستقل ادمین به پنل مدیریت
        if data in ADMIN_CALLBACKS:
            if user_id != ADMIN_ID:
                await self.answer_callback(
                    callback_id,
                    "دسترسی غیرمجاز"
                )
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

        # سایر دکمه‌ها نیازمند عضویت هستند
        if not await self.is_member(user_id):
            await self.answer_callback(
                callback_id,
                "ابتدا عضو کانال شوید."
            )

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
            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard()
            )

    # -------------------------------------------------
    # پردازش پیام‌های کاربران
    # -------------------------------------------------

    async def handle(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)

        content = (
            message.get("text") or ""
        ).strip()

        if not user_id or not chat_id:
            return

        # دریافت شناسه کاربر
        if content == "/myid":
            await self.send(
                chat_id,
                f"🆔 شناسه عددی شما:\n<code>{user_id}</code>"
            )
            return

        # شروع ربات
        if content == "/start":
            await self.start(message)
            return

        # دستورات ادمین
        if user_id == ADMIN_ID:
            if content == "/admin":
                await self.admin_panel(
                    chat_id,
                    user_id
                )
                return

            if await self.admin_reply(message):
                return

        # عضویت اجباری
        if not await self.is_member(user_id):
            await self.membership_required(chat_id)
            return

        self.save_user(message)

        if self.database:
            try:
                self.database.set_membership(
                    user_id,
                    True
                )
            except Exception:
                logger.exception(
                    "Membership update failed"
                )

        # بازگشت به منوی اصلی
        if content == "🔙 بازگشت به منوی اصلی":
            self.users.pop(user_id, None)
            self.search_states.pop(user_id, None)
            self.photo_requests.pop(user_id, None)
            self.tickets.pop(user_id, None)

            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard()
            )
            return

        # درخواست عکس غیرژورنالی
        if await self.handle_photo_request(message):
            return

        # پیام پشتیبانی
        if await self.forward_to_support(message):
            return

        user_state = self.users.get(user_id, {})

        # پیگیری سفارش
        if user_state.get("state") == "tracking":
            self.users.pop(user_id, None)

            order_number = parse_order_number(content)

            if not order_number:
                await self.send(
                    chat_id,
                    "شماره سفارش معتبر نیست. لطفاً دوباره تلاش کنید.",
                    reply_markup=self.main_keyboard()
                )
                return

            await self.track_order(
                chat_id,
                order_number,
                user_id
            )
            return

        # ثبت‌نام همکاران: نام
        if user_state.get("state") == "partner_name":
            user_state["name"] = content
            user_state["state"] = "partner_phone"

            await self.send(
                chat_id,
                "شماره تماس خود را ارسال کنید."
            )
            return

        # ثبت‌نام همکاران: تلفن
        if user_state.get("state") == "partner_phone":
            user_state["phone"] = content
            user_state["state"] = "partner_address"

            await self.send(
                chat_id,
                "آدرس خود را ارسال کنید.\n"
                "وارد کردن کد پستی الزامی نیست."
            )
            return

        # ثبت‌نام همکاران: آدرس
        if user_state.get("state") == "partner_address":
            full_name = user_state.get("name", "")
            phone = user_state.get("phone", "")

            try:
                if self.database:
                    self.database.save_partner(
                        user_id,
                        full_name,
                        phone,
                        content
                    )

                self.users.pop(user_id, None)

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
                logger.exception(
                    "Partner registration failed"
                )

                await self.send(
                    chat_id,
                    "ثبت درخواست همکاری با خطا مواجه شد. لطفاً دوباره تلاش کنید."
                )

            return

        # مشاهده محصولات
        if content == "🛍 مشاهده محصولات":
            await self.show_products(chat_id)
            return

        # انتخاب دسته‌بندی
        if content in VIRTUAL_CATEGORIES:
            await self.virtual_products(
                chat_id,
                content
            )
            return

        # شروع جستجو
        if content == "🔍 جستجوی محصولات":
            self.search_states[user_id] = True

            await self.send(
                chat_id,
                "نام محصول موردنظر را ارسال کنید.",
                reply_markup=self.back_keyboard()
            )
            return

        # دریافت عبارت جستجو
        if user_id in self.search_states:
            self.search_states.pop(user_id, None)

            await self.search(
                chat_id,
                content
            )
            return

        # شروع پیگیری سفارش
        if content == "📦 پیگیری سفارش":
            await self.ask_order_number(
                chat_id,
                user_id
            )
            return

        # درخواست عکس غیرژورنالی
        if content == "📸 دریافت عکس غیرژورنالی":
            await self.ask_photo_request(
                chat_id,
                user_id
            )
            return

        # پشتیبانی
        if content == "🎧 پشتیبانی":
            await self.support(
                chat_id,
                user_id
            )
            return

        # خرید عمده
        normalized = (
            content
            .replace(" ", "")
            .replace("‌", "")
        )

        if normalized in (
            "🛒خریدعمده",
            "📦خریدعمده",
            "خریدعمده"
        ):
            await self.wholesale(chat_id)
            return

        # مشاوره و تماس
        if content == "☎️ مشاوره و تماس":
            await self.consultation(chat_id)
            return

        # همکاری با ارسا شاپ
        if content == "🤝 همکاری با ارسا شاپ":
            await self.partner_registration(
                chat_id,
                user_id
            )
            return

        # ورود به سایت
        if content == "🌐 ورود به سایت ارسا شاپ":
            await self.send(
                chat_id,
                f"برای ورود به فروشگاه روی لینک زیر بزنید:\n{SITE_URL}",
                reply_markup=SITE_BUTTON
            )
            return

        # پیام پیش‌فرض
        await self.send(
            chat_id,
            "لطفاً یکی از گزینه‌های منو را انتخاب کنید.",
            reply_markup=self.main_keyboard()
        )
