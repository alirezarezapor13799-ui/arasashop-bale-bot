
import logging
import hashlib
import json
import re
import unicodedata
from html import escape

from shop.ui import SITE_URL, WELCOME, SHOP_ERROR, SITE_BUTTON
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

POST_TRACKING_URL = "https://tracking.post.ir/"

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
    "in_transit": "در حال ارسال به مشتری",
    "in-transit": "در حال ارسال به مشتری",
    "sent": "ارسال شده",
    "preparing": "در حال آماده‌سازی",
    "paid": "پرداخت شده",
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

        response = await self.client.post(
            "sendMessage",
            json=payload,
        )
        response.raise_for_status()
        return response.json()

    async def photo(
        self,
        chat_id,
        image_url,
        caption=None,
        reply_markup=None,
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
            json=payload,
        )
        response.raise_for_status()
        return response.json()

    async def answer_callback(self, callback_id, text=None):
        payload = {
            "callback_query_id": callback_id,
        }

        if text:
            payload["text"] = text

        try:
            await self.client.post(
                "answerCallbackQuery",
                json=payload,
            )
        except Exception:
            logger.exception("Callback answer failed")

    async def send_admin(self, text):
        try:
            return await self.send(int(ADMIN_ID), text)
        except Exception:
            logger.exception("Admin message failed")
            return None

    # -------------------------------------------------
    # ابزارهای استخراج اطلاعات سفارش
    # -------------------------------------------------

    @staticmethod
    def normalize_digits(value):
        value = str(value or "")

        persian = "۰۱۲۳۴۵۶۷۸۹"
        arabic = "٠١٢٣٤٥٦٧٨٩"

        for i, digit in enumerate(persian):
            value = value.replace(digit, str(i))

        for i, digit in enumerate(arabic):
            value = value.replace(digit, str(i))

        return value

    @staticmethod
    def normalize_key(value):
        value = str(value or "").strip().lower()

        replacements = {
            "ي": "ی",
            "ك": "ک",
            "‌": "",
            " ": "",
            "-": "_",
        }

        for old, new in replacements.items():
            value = value.replace(old, new)

        return value

    @classmethod
    def recursive_find(cls, data, keys, max_depth=7):
        """
        جستجوی یک فیلد در تمام بخش‌های تو در توی پاسخ API.
        """

        wanted = {
            cls.normalize_key(key)
            for key in keys
        }

        def walk(obj, depth):
            if depth > max_depth:
                return None

            if isinstance(obj, dict):
                for key, value in obj.items():
                    normalized = cls.normalize_key(key)

                    if normalized in wanted:
                        if value is not None:
                            if isinstance(value, (str, int, float)):
                                if str(value).strip():
                                    return value

                for value in obj.values():
                    if isinstance(value, (dict, list)):
                        result = walk(value, depth + 1)
                        if result is not None:
                            return result

            elif isinstance(obj, list):
                for item in obj:
                    result = walk(item, depth + 1)
                    if result is not None:
                        return result

            return None

        return walk(data, 0)

    @classmethod
    def get_tracking_code(cls, order):
        keys = (
            "tracking_code",
            "tracking_number",
            "post_tracking_code",
            "post_tracking_number",
            "parcel_tracking_code",
            "parcel_tracking_number",
            "shipment_tracking_code",
            "shipment_tracking_number",
            "consignment_number",
            "consignment_code",
            "barcode",
            "postal_code_tracking",
            "tracking",
            "rahgiri_code",
            "code_rahgiri",
        )

        value = cls.recursive_find(order, keys)

        if value is None:
            return None

        value = cls.normalize_digits(value)
        value = str(value).strip()

        if not value:
            return None

        return value

    @classmethod
    def get_tracking_url(cls, order):
        keys = (
            "tracking_url",
            "tracking_link",
            "post_tracking_url",
            "post_tracking_link",
            "shipment_tracking_url",
            "shipment_tracking_link",
            "tracking_page",
        )

        value = cls.recursive_find(order, keys)

        if value:
            value = str(value).strip()

            if value.startswith("https://") or value.startswith("http://"):
                return value

        return POST_TRACKING_URL

    @classmethod
    def get_shipping_status(cls, order):
        header = order.get("header") or {}

        raw_status = None
        status_display = None

        if isinstance(header, dict):
            raw_status = (
                header.get("status")
                or header.get("order_status")
            )

            status_display = (
                header.get("status_display")
                or header.get("order_status_display")
            )

        if not raw_status:
            raw_status = cls.recursive_find(
                order,
                (
                    "order_status",
                    "status",
                ),
            )

        if not status_display:
            status_display = cls.recursive_find(
                order,
                (
                    "status_display",
                    "order_status_display",
                ),
            )

        raw_status = str(raw_status or "").strip().lower()
        normalized_status = raw_status.replace(" ", "_")

        if normalized_status in STATUS_TRANSLATIONS:
            return STATUS_TRANSLATIONS[normalized_status]

        if status_display:
            return str(status_display).strip()

        if raw_status:
            return raw_status

        return "در حال بررسی"

    @classmethod
    def get_shipping_method(cls, order):
        return cls.recursive_find(
            order,
            (
                "courier_label",
                "method_name",
                "shipping_method",
                "shipping_method_name",
                "delivery_method",
                "carrier_name",
            ),
        )

    @classmethod
    def get_shipping_date(cls, order):
        return cls.recursive_find(
            order,
            (
                "shipping_date",
                "shipped_at",
                "dispatch_date",
                "dispatch_at",
                "sent_at",
            ),
        )

    # -------------------------------------------------
    # وضعیت مکالمه
    # -------------------------------------------------

    def set_state(self, user_id, state, data=None):
        user_id = str(user_id)
        data = data or {}

        self.users[user_id] = {
            "state": state,
            **data,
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
                **data,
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
                    {"text": "🔍 جستجوی محصولات"},
                ],
                [
                    {"text": "📦 پیگیری سفارش"},
                    {"text": "📸 دریافت عکس غیرژورنالی"},
                ],
                [
                    {"text": "🎧 پشتیبانی"},
                    {"text": "🛒 خرید عمده"},
                ],
                [
                    {"text": "🤝 همکاری با ارسا شاپ"},
                    {"text": "☎️ مشاوره و تماس"},
                ],
                [
                    {"text": "🌐 ورود به سایت ارسا شاپ"},
                ],
            ],
            "resize_keyboard": True,
        }

    def back_keyboard(self):
        return {
            "keyboard": [
                [{"text": "🔙 بازگشت به منوی اصلی"}],
            ],
            "resize_keyboard": True,
        }

    def membership_keyboard(self):
        return {
            "inline_keyboard": [
                [
                    {
                        "text": "📢 عضویت در کانال ارسا شاپ",
                        "url": CHANNEL_URL,
                    }
                ],
                [
                    {
                        "text": "✅ بررسی عضویت",
                        "callback_data": "check_membership",
                    }
                ],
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
                    "user_id": int(user_id),
                },
            )

            response.raise_for_status()
            result = response.json()

            if not result.get("ok"):
                return False

            member = result.get("result", {})

            return member.get("status") in (
                "creator",
                "administrator",
                "member",
            )

        except Exception:
            logger.exception("Membership check failed")
            return False

    async def membership_required(self, chat_id):
        await self.send(
            chat_id,
            "برای استفاده از امکانات ربات، ابتدا عضو کانال رسمی ارسا شاپ شوید.",
            reply_markup=self.membership_keyboard(),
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
                username=message.get("from", {}).get("username"),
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
            reply_markup=self.main_keyboard(),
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
                "resize_keyboard": True,
            },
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

                if str(category.get("id")) in [
                    str(x) for x in category_ids
                ]:
                    selected.append(product)

            if not selected:
                await self.send(
                    chat_id,
                    "در حال حاضر محصولی در این دسته وجود ندارد.",
                    reply_markup=self.back_keyboard(),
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
                    [
                        {
                            "text": "👁 مشاهده محصول",
                            "url": url,
                        }
                    ],
                    [
                        {
                            "text": "🛒 خرید محصول",
                            "url": url,
                        }
                    ],
                ]
            }

            caption = summary(product)
            image = main_image(product)

            if image:
                await self.photo(
                    chat_id,
                    image,
                    caption,
                    keyboard,
                )
            else:
                await self.send(
                    chat_id,
                    caption,
                    keyboard,
                )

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
                escape(
                    description_text(product)
                    or "توضیحی ثبت نشده است."
                ),
            ]

            variants = variant_lines(product)
            specs = spec_lines(product)

            if variants:
                parts.extend([
                    "",
                    "🎨 <b>تنوع محصول</b>",
                    escape(variants),
                ])

            if specs:
                parts.extend([
                    "",
                    "📋 <b>مشخصات محصول</b>",
                    escape(specs),
                ])

            url = product_url(product)

            keyboard = {
                "inline_keyboard": [
                    [
                        {
                            "text": "👁 مشاهده محصول",
                            "url": url,
                        }
                    ],
                    [
                        {
                            "text": "🛒 خرید محصول",
                            "url": url,
                        }
                    ],
                ]
            }

            image = main_image(product)
            content = "\n".join(parts)

            if image:
                await self.photo(
                    chat_id,
                    image,
                    content,
                    keyboard,
                )
            else:
                await self.send(
                    chat_id,
                    content,
                    keyboard,
                )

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
                    reply_markup=self.back_keyboard(),
                )
                return

            await self.send(
                chat_id,
                f"🔍 تعداد نتایج پیدا شده: {len(products)}",
            )

            for product in products[:15]:
                await self.show_product_card(chat_id, product)

        except Exception:
            logger.exception("Search failed")
            await self.send(chat_id, SHOP_ERROR)

    # -------------------------------------------------
    # اطلاعات مشتری
    # -------------------------------------------------

    @staticmethod
    def normalize_phone(phone):
        phone = str(phone or "").strip()

        persian_digits = "۰۱۲۳۴۵۶۷۸۹"
        arabic_digits = "٠١٢٣٤٥٦٧٨٩"

        for index, digit in enumerate(persian_digits):
            phone = phone.replace(digit, str(index))

        for index, digit in enumerate(arabic_digits):
            phone = phone.replace(digit, str(index))

        phone = re.sub(r"\D", "", phone)

        if phone.startswith("0098"):
            phone = phone[4:]
        elif phone.startswith("98"):
            phone = phone[2:]

        if phone.startswith("0"):
            phone = phone[1:]

        return phone

    @staticmethod
    def get_customer_phone(customer):
        if not isinstance(customer, dict):
            return None

        for key in (
            "phone",
            "mobile",
            "phone_number",
            "mobile_number",
            "telephone",
            "customer_phone",
            "billing_phone",
        ):
            value = customer.get(key)

            if value:
                return str(value)

        return None

    @staticmethod
    def get_customer_name(customer):
        if not isinstance(customer, dict):
            return "ثبت نشده"

        for key in (
            "full_name",
            "name",
            "customer_name",
        ):
            value = customer.get(key)

            if value:
                return str(value)

        first_name = customer.get("first_name") or ""
        last_name = customer.get("last_name") or ""

        full_name = f"{first_name} {last_name}".strip()

        return full_name or "ثبت نشده"

    @staticmethod
    def get_customer_address(customer):
        if not isinstance(customer, dict):
            return "ثبت نشده"

        for key in (
            "full_address",
            "address",
            "shipping_address",
            "customer_address",
        ):
            value = customer.get(key)

            if isinstance(value, dict):
                parts = []

                for field in (
                    "province",
                    "city",
                    "address",
                    "street",
                    "postal_code",
                ):
                    if value.get(field):
                        parts.append(str(value[field]))

                if parts:
                    return "، ".join(parts)

            elif value:
                return str(value)

        return "ثبت نشده"

    async def send_private_order_details(self, chat_id, customer):
        name = self.get_customer_name(customer)
        phone = self.get_customer_phone(customer) or "ثبت نشده"
        address = self.get_customer_address(customer)

        await self.send(
            chat_id,
            "🔒 <b>اطلاعات خصوصی سفارش</b>\n\n"
            f"👤 نام خریدار: {escape(str(name))}\n"
            f"📱 شماره تماس: {escape(str(phone))}\n"
            f"📍 آدرس: {escape(str(address))}",
        )

    # -------------------------------------------------
    # پیگیری سفارش
    # -------------------------------------------------

    async def ask_order_number(self, chat_id, user_id):
        self.set_state(user_id, "tracking")

        await self.send(
            chat_id,
            "📦 لطفاً شماره سفارش خود را ارسال کنید.\n\n"
            "وضعیت سفارش و اطلاعات رهگیری برای شما نمایش داده می‌شود.",
            reply_markup=self.back_keyboard(),
        )

    async def track_order(self, chat_id, order_number, user_id):
        try:
            order = await self.api.get_order(order_number)

            if not isinstance(order, dict):
                raise RuntimeError("اطلاعات سفارش معتبر نیست.")

            header = order.get("header") or {}
            shipping = order.get("shipping") or {}
            payment = order.get("payment") or {}
            customer = order.get("customer") or {}

            if not isinstance(header, dict):
                header = {}

            if not isinstance(shipping, dict):
                shipping = {}

            if not isinstance(payment, dict):
                payment = {}

            if not isinstance(customer, dict):
                customer = {}

            actual_number = (
                header.get("order_id")
                or header.get("id")
                or order_number
            )

            # وضعیت سفارش
            status = self.get_shipping_status(order)

            # وضعیت پرداخت
            payment_status = (
                payment.get("payment_status_display")
                or payment.get("payment_status")
                or header.get("payment_status_display")
                or header.get("payment_status")
                or "ثبت نشده"
            )

            # کد رهگیری با جستجو در تمام بخش‌های پاسخ
            tracking_code = self.get_tracking_code(order)

            # لینک پیگیری
            tracking_url = self.get_tracking_url(order)

            # اطلاعات روش ارسال
            shipping_method = self.get_shipping_method(order)
            shipping_date = self.get_shipping_date(order)

            lines = [
                "📦 <b>اطلاعات سفارش ارسا شاپ</b>",
                "",
                f"🔢 شماره سفارش: <code>{escape(str(actual_number))}</code>",
                f"📋 وضعیت سفارش: <b>{escape(str(status))}</b>",
                f"💳 وضعیت پرداخت: {escape(str(payment_status))}",
            ]

            if shipping_method:
                lines.append(
                    f"🚚 روش ارسال: {escape(str(shipping_method))}"
                )

            if shipping_date:
                lines.append(
                    f"📅 تاریخ ارسال: {escape(str(shipping_date))}"
                )

            keyboard = None

            if tracking_code:
                lines.extend([
                    "",
                    "📮 <b>کد رهگیری مرسوله:</b>",
                    f"<code>{escape(str(tracking_code))}</code>",
                    "",
                    "برای پیگیری مرسوله روی دکمه زیر بزنید.",
                ])

                keyboard = {
                    "inline_keyboard": [
                        [
                            {
                                "text": "🚚 پیگیری مرسوله",
                                "url": tracking_url,
                            }
                        ]
                    ]
                }

            else:
                lines.extend([
                    "",
                    "📮 کد رهگیری هنوز برای این سفارش در اطلاعات دریافتی سایت ثبت نشده است.",
                ])

                keyboard = {
                    "inline_keyboard": [
                        [
                            {
                                "text": "📩 درخواست بررسی کد رهگیری",
                                "callback_data": f"request_tracking:{order_number}",
                            }
                        ]
                    ]
                }

            await self.send(
                chat_id,
                "\n".join(lines),
                reply_markup=keyboard,
            )

            if str(user_id) == ADMIN_ID:
                await self.send_private_order_details(
                    chat_id,
                    customer,
                )

                self.clear_state(user_id)
                return

            customer_phone = self.get_customer_phone(customer)

            if customer_phone:
                self.set_state(
                    user_id,
                    "tracking_verify_phone",
                    {
                        "order_number": str(order_number),
                    },
                )

                await self.send(
                    chat_id,
                    "🔐 <b>تأیید مالکیت سفارش</b>\n\n"
                    "برای مشاهده نام و آدرس ثبت‌شده در سفارش، شماره موبایلی را "
                    "که هنگام خرید در سایت وارد کرده‌اید ارسال کنید.",
                    reply_markup=self.back_keyboard(),
                )

            else:
                self.clear_state(user_id)

                await self.send(
                    chat_id,
                    "برای نمایش اطلاعات خصوصی سفارش، شماره موبایل ثبت‌شده "
                    "در اطلاعات این سفارش قابل دریافت نیست.",
                )

        except Exception:
            logger.exception(
                "Order tracking failed: %s",
                order_number,
            )

            self.clear_state(user_id)

            await self.send(
                chat_id,
                "⚠️ دریافت اطلاعات سفارش از سایت با مشکل مواجه شد.\n"
                "لطفاً شماره سفارش را بررسی کنید یا بعداً دوباره تلاش کنید.",
                reply_markup=self.main_keyboard(),
            )

    async def verify_order_phone(
        self,
        chat_id,
        user_id,
        entered_phone,
        order_number,
    ):
        try:
            order = await self.api.get_order(order_number)

            if not isinstance(order, dict):
                raise RuntimeError("اطلاعات سفارش معتبر نیست.")

            customer = order.get("customer") or {}

            if not isinstance(customer, dict):
                customer = {}

            saved_phone = self.get_customer_phone(customer)

            actual_phone = self.normalize_phone(saved_phone)
            entered_phone = self.normalize_phone(entered_phone)

            if (
                not actual_phone
                or not entered_phone
                or actual_phone != entered_phone
            ):
                await self.send(
                    chat_id,
                    "❌ شماره موبایل با شماره ثبت‌شده در سفارش مطابقت ندارد.\n"
                    "لطفاً شماره صحیح را وارد کنید.",
                    reply_markup=self.back_keyboard(),
                )
                return

            await self.send_private_order_details(
                chat_id,
                customer,
            )

            self.clear_state(user_id)

            await self.send(
                chat_id,
                "✅ مالکیت سفارش تأیید شد.",
                reply_markup=self.main_keyboard(),
            )

        except Exception:
            logger.exception("Order phone verification failed")

            self.clear_state(user_id)

            await self.send(
                chat_id,
                "⚠️ تأیید سفارش با خطا مواجه شد. لطفاً دوباره تلاش کنید.",
                reply_markup=self.main_keyboard(),
            )

    async def request_tracking_code(
        self,
        chat_id,
        user_id,
        order_number,
    ):
        try:
            request_id = None

            if self.database:
                request_id = self.database.save_tracking_request(
                    user_id,
                    order_number,
                )

            await self.send_admin(
                "📩 <b>درخواست بررسی سفارش</b>\n\n"
                f"شماره سفارش: {escape(str(order_number))}\n"
                f"شناسه مشتری: <code>{escape(str(user_id))}</code>\n"
                f"شناسه درخواست: {escape(str(request_id or 'نامشخص'))}\n\n"
                "لطفاً سفارش را بررسی کنید."
            )

            self.clear_state(user_id)

            await self.send(
                chat_id,
                "✅ درخواست بررسی سفارش شما برای پشتیبانی ارسا شاپ ارسال شد.",
                reply_markup=self.main_keyboard(),
            )

        except Exception:
            logger.exception("Tracking request failed")

            await self.send(
                chat_id,
                "ثبت درخواست با خطا مواجه شد. لطفاً دوباره تلاش کنید.",
            )

    # -------------------------------------------------
    # درخواست عکس
    # -------------------------------------------------

    async def ask_photo_request(self, chat_id, user_id):
        self.set_state(user_id, "photo_request")

        await self.send(
            chat_id,
            "📸 لطفاً نام محصول یا لینک آن را ارسال کنید تا درخواست عکس غیرژورنالی ثبت شود.",
            reply_markup=self.back_keyboard(),
        )

    async def handle_photo_request(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        content = (message.get("text") or "").strip()

        if self.get_state(user_id).get("state") != "photo_request":
            return False

        if not content:
            await self.send(
                chat_id,
                "لطفاً نام محصول یا لینک آن را ارسال کنید.",
            )
            return True

        try:
            ticket_id = (
                self.database.save_ticket(user_id, content)
                if self.database
                else None
            )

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
                reply_markup=self.main_keyboard(),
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
            reply_markup=self.back_keyboard(),
        )

    async def forward_to_support(self, message):
        user_id = self.user_id(message)
        chat_id = self.chat_id(message)
        content = (message.get("text") or "").strip()

        if self.get_state(user_id).get("state") != "support":
            return False

        if not content:
            await self.send(
                chat_id,
                "لطفاً پیام خود را به‌صورت متن ارسال کنید.",
            )
            return True

        try:
            ticket_id = (
                self.database.save_ticket(user_id, content)
                if self.database
                else None
            )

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
                reply_markup=self.main_keyboard(),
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
                "فرمت پاسخ:\n/reply شناسه_کاربر متن_پاسخ",
            )
            return True

        target_id = parts[1]
        reply_text = parts[2]

        try:
            await self.send(
                int(target_id),
                "📩 <b>پاسخ پشتیبانی ارسا شاپ</b>\n\n"
                + escape(reply_text),
            )

            await self.send(
                self.chat_id(message),
                "✅ پاسخ برای مشتری ارسال شد.",
            )

        except Exception:
            logger.exception("Admin reply failed")

            await self.send(
                self.chat_id(message),
                "ارسال پاسخ انجام نشد.",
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
                            "text": "📦 سفارش‌های ثبت‌شده",
                            "callback_data": "admin_orders",
                        }
                    ],
                    [
                        {
                            "text": "🎧 درخواست‌های پشتیبانی",
                            "callback_data": "admin_tickets",
                        }
                    ],
                    [
                        {
                            "text": "📢 صف انتشار کانال",
                            "callback_data": "admin_queue",
                        }
                    ],
                    [
                        {
                            "text": "📊 آمار کاربران",
                            "callback_data": "admin_users",
                        }
                    ],
                    [
                        {
                            "text": "🔎 بررسی محصولات جدید",
                            "callback_data": "scan_products",
                        }
                    ],
                ]
            },
        )

    async def admin_orders(self, chat_id, user_id):
        if user_id != ADMIN_ID or not self.database:
            return

        try:
            orders = self.database.get_all_orders()

            if not orders:
                await self.send(
                    chat_id,
                    "سفارشی برای نمایش وجود ندارد.",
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
                    "در حال بررسی",
                )

                order_number = (
                    order.get("order_number")
                    or order.get("id")
                )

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
                    f"وضعیت: {translated}",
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
                await self.send(
                    chat_id,
                    "درخواست پشتیبانی بازی وجود ندارد.",
                )
                return

            for ticket in tickets:
                await self.send(
                    chat_id,
                    "🎧 <b>درخواست پشتیبانی</b>\n\n"
                    f"شماره: {escape(str(ticket.get('id', '')))}\n"
                    f"کاربر: <code>{escape(str(ticket.get('user_id', '')))}</code>\n"
                    f"پیام: {escape(str(ticket.get('message') or ''))}\n\n"
                    f"/reply {ticket.get('user_id', '')} متن پاسخ",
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
                    "inline_keyboard": [
                        [
                            {
                                "text": "✅ تأیید انتشار",
                                "callback_data": f"approve_post:{item_id}",
                            },
                            {
                                "text": "❌ رد کردن",
                                "callback_data": f"reject_post:{item_id}",
                            },
                        ]
                    ]
                }

                caption = content.get("caption") or "پیش‌نویس محصول"
                image = content.get("image")

                text = (
                    f"📢 <b>پیش‌نویس انتشار</b>\n"
                    f"شماره: {escape(str(item_id))}\n\n"
                    f"{caption}"
                )

                if image:
                    await self.photo(
                        chat_id,
                        image,
                        text,
                        keyboard,
                    )
                else:
                    await self.send(
                        chat_id,
                        text,
                        keyboard,
                    )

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
                f"تعداد کاربران ثبت‌شده: <b>{count}</b>",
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
            default=str,
        )

        return hashlib.sha256(
            raw.encode("utf-8")
        ).hexdigest()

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
                lines.append(
                    f"💰 قیمت: <b>{int(price):,} تومان</b>"
                )
            except (TypeError, ValueError):
                lines.append(
                    f"💰 قیمت: {escape(str(price))}"
                )

        if compare_price:
            try:
                lines.append(
                    f"🏷 قیمت قبلی: {int(compare_price):,} تومان"
                )
            except (TypeError, ValueError):
                pass

        description = description_text(product)

        if description:
            clean_description = " ".join(
                str(description).split()
            )

            if len(clean_description) > 350:
                clean_description = (
                    clean_description[:347] + "..."
                )

            lines.extend([
                "",
                escape(clean_description),
            ])

        lines.extend([
            "",
            "برای مشاهده مشخصات و ثبت خرید:",
            (
                f'<a href="{escape(url, quote=True)}">'
                "مشاهده محصول در سایت ارسا شاپ</a>"
            ),
            "",
            "🌐 @arasa_shop",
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

                name = (
                    product.get("name")
                    or product.get("title")
                )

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
                    fingerprint,
                )

                if not item_id:
                    continue

                created += 1

                if notify_admin:
                    keyboard = {
                        "inline_keyboard": [
                            [
                                {
                                    "text": "✅ تأیید و انتشار",
                                    "callback_data": f"approve_post:{item_id}",
                                },
                                {
                                    "text": "❌ رد کردن",
                                    "callback_data": f"reject_post:{item_id}",
                                },
                            ]
                        ]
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
                                keyboard,
                            )
                        else:
                            await self.send(
                                int(ADMIN_ID),
                                preview,
                                keyboard,
                            )

                    except Exception:
                        logger.exception(
                            "Sending product preview failed: %s",
                            product_id,
                        )

            logger.info(
                "Channel scan completed. New drafts: %s",
                created,
            )

            return created

        except Exception:
            logger.exception("Product channel scan failed")
            return 0

    async def publish_channel_item(self, item_id):
        if not self.database:
            return False

        item = self.database.get_channel_item(item_id)

        if not item or item.get("status") != "approved":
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
                    caption,
                )
            else:
                result = await self.send(
                    CHANNEL_USERNAME,
                    caption,
                )

            if not result or not result.get("ok"):
                self.database.set_channel_item_error(
                    item_id,
                    "پاسخ موفق از API بله دریافت نشد.",
                )
                return False

            message = result.get("result") or {}
            message_id = message.get("message_id")

            updated = self.database.mark_channel_item_published(
                item_id,
                message_id,
            )

            if not updated:
                logger.error(
                    "Could not update published queue item %s",
                    item_id,
                )
                return False

            self.database.mark_published(
                item.get("product_id")
            )

            return True

        except Exception as exc:
            logger.exception("Channel publishing failed")

            self.database.set_channel_item_error(
                item_id,
                str(exc),
            )

            return False

    async def review_channel_item(self, callback, approve):
        user_id = str(
            callback.get("from", {}).get("id", "")
        )

        callback_id = callback.get("id")
        message = callback.get("message", {})
        chat_id = message.get("chat", {}).get("id")
        data = callback.get("data") or ""

        if user_id != ADMIN_ID:
            await self.answer_callback(
                callback_id,
                "دسترسی غیرمجاز",
            )
            return

        try:
            item_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await self.answer_callback(
                callback_id,
                "شناسه پیش‌نویس نامعتبر است.",
            )
            return

        if not self.database:
            await self.answer_callback(
                callback_id,
                "دیتابیس در دسترس نیست.",
            )
            return

        if approve:
            changed = self.database.approve_channel_item(item_id)

            if not changed:
                await self.answer_callback(
                    callback_id,
                    "این پیش‌نویس قبلاً بررسی شده است.",
                )
                return

            await self.answer_callback(
                callback_id,
                "در حال انتشار...",
            )

            success = await self.publish_channel_item(item_id)

            if success:
                await self.send(
                    chat_id,
                    f"✅ پیش‌نویس شماره {item_id} با موفقیت در کانال منتشر شد.",
                )
            else:
                await self.send(
                    chat_id,
                    f"⚠️ انتشار پیش‌نویس {item_id} انجام نشد. خطا در صف ثبت شده است.",
                )

        else:
            changed = self.database.reject_channel_item(item_id)

            if changed:
                await self.answer_callback(
                    callback_id,
                    "پیش‌نویس رد شد.",
                )

                await self.send(
                    chat_id,
                    f"❌ پیش‌نویس شماره {item_id} رد شد و منتشر نخواهد شد.",
                )
            else:
                await self.answer_callback(
                    callback_id,
                    "این پیش‌نویس قبلاً بررسی شده است.",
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
            reply_markup=self.back_keyboard(),
        )

    async def consultation(self, chat_id):
        await self.send(
            chat_id,
            "☎️ <b>مشاوره و تماس با ارسا شاپ</b>\n\n"
            f"شماره تماس:\n"
            f"<a href='tel:{WHOLESALE_PHONE}'>{WHOLESALE_PHONE}</a>",
            reply_markup=self.back_keyboard(),
        )

    # -------------------------------------------------
    # ثبت‌نام همکاران
    # -------------------------------------------------

    async def partner_registration(self, chat_id, user_id):
        self.set_state(user_id, "partner_name")

        await self.send(
            chat_id,
            "🤝 <b>ثبت‌نام همکاران</b>\n\n"
            "نام و نام خانوادگی خود را ارسال کنید.",
            reply_markup=self.back_keyboard(),
        )

    # -------------------------------------------------
    # callback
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
                    try:
                        self.database.set_membership(
                            user_id,
                            True,
                        )
                    except Exception:
                        logger.exception("Membership update failed")

                await self.answer_callback(
                    callback_id,
                    "عضویت تأیید شد.",
                )

                await self.send(
                    chat_id,
                    WELCOME,
                    reply_markup=self.main_keyboard(),
                )

            else:
                await self.answer_callback(
                    callback_id,
                    "هنوز عضویت شما تأیید نشده است.",
                )

                await self.membership_required(chat_id)

            return

        if user_id == ADMIN_ID and data == "scan_products":
            await self.answer_callback(
                callback_id,
                "بررسی محصولات شروع شد.",
            )

            count = await self.scan_products_for_channel()

            await self.send(
                chat_id,
                "🔎 بررسی محصولات تمام شد.\n"
                f"تعداد پیش‌نویس‌های جدید: {count}",
            )

            return

        if data.startswith("approve_post:"):
            await self.review_channel_item(
                callback,
                True,
            )
            return

        if data.startswith("reject_post:"):
            await self.review_channel_item(
                callback,
                False,
            )
            return

        if data in ADMIN_CALLBACKS:
            if user_id != ADMIN_ID:
                await self.answer_callback(
                    callback_id,
                    "دسترسی غیرمجاز",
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

        if not await self.is_member(user_id):
            await self.answer_callback(
                callback_id,
                "ابتدا عضو کانال شوید.",
            )

            await self.membership_required(chat_id)
            return

        await self.answer_callback(callback_id)

        if data.startswith("request_tracking:"):
            number = data.split(":", 1)[1]

            await self.request_tracking_code(
                chat_id,
                user_id,
                number,
            )
            return

        if data == "back":
            self.clear_state(user_id)

            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard(),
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
                f"🆔 شناسه عددی شما:\n<code>{user_id}</code>",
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
                self.database.set_membership(
                    user_id,
                    True,
                )
            except Exception:
                logger.exception("Membership update failed")

        if content == "🔙 بازگشت به منوی اصلی":
            self.clear_state(user_id)

            await self.send(
                chat_id,
                "به منوی اصلی برگشتید.",
                reply_markup=self.main_keyboard(),
            )
            return

        state = self.get_state(user_id)
        current_state = state.get("state")

        if current_state == "tracking_verify_phone":
            order_number = state.get("order_number")

            if not order_number:
                self.clear_state(user_id)

                await self.send(
                    chat_id,
                    "درخواست تأیید سفارش منقضی شده است.",
                    reply_markup=self.main_keyboard(),
                )
                return

            await self.verify_order_phone(
                chat_id,
                user_id,
                content,
                order_number,
            )
            return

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
                    reply_markup=self.back_keyboard(),
                )
                return

            await self.track_order(
                chat_id,
                order_number,
                user_id,
            )
            return

        if current_state == "partner_name":
            self.set_state(
                user_id,
                "partner_phone",
                {"name": content},
            )

            await self.send(
                chat_id,
                "شماره تماس خود را ارسال کنید.",
            )
            return

        if current_state == "partner_phone":
            self.set_state(
                user_id,
                "partner_address",
                {
                    "name": state.get("name", ""),
                    "phone": content,
                },
            )

            await self.send(
                chat_id,
                "آدرس خود را ارسال کنید.\n"
                "وارد کردن کد پستی الزامی نیست.",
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
                        content,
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
                    reply_markup=self.main_keyboard(),
                )

            except Exception:
                logger.exception("Partner registration failed")

                await self.send(
                    chat_id,
                    "ثبت درخواست همکاری با خطا مواجه شد.",
                )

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
                reply_markup=self.back_keyboard(),
            )
            return

        if content == "📦 پیگیری سفارش":
            await self.ask_order_number(
                chat_id,
                user_id,
            )
            return

        if content == "📸 دریافت عکس غیرژورنالی":
            await self.ask_photo_request(
                chat_id,
                user_id,
            )
            return

        if content == "🎧 پشتیبانی":
            await self.support(
                chat_id,
                user_id,
            )
            return

        normalized = (
            content
            .replace(" ", "")
            .replace("‌", "")
        )

        if normalized in (
            "🛒خریدعمده",
            "📦خریدعمده",
            "خریدعمده",
        ):
            self.clear_state(user_id)
            await self.wholesale(chat_id)
            return

        if content == "☎️ مشاوره و تماس":
            self.clear_state(user_id)
            await self.consultation(chat_id)
            return

        if content == "🤝 همکاری با ارسا شاپ":
            await self.partner_registration(
                chat_id,
                user_id,
            )
            return

        if content == "🌐 ورود به سایت ارسا شاپ":
            self.clear_state(user_id)

            await self.send(
                chat_id,
                f"برای ورود به فروشگاه روی لینک زیر بزنید:\n{SITE_URL}",
                reply_markup=SITE_BUTTON,
            )
            return

        await self.send(
            chat_id,
            "لطفاً یکی از گزینه‌های منو را انتخاب کنید.",
            reply_markup=self.main_keyboard(),
        )
