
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

SUPPORT_CHAT_ID = os.getenv("SUPPORT_CHAT_ID")
POST_TRACKING_URL = "https://tracking.post.ir/"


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


STATUS_TRANSLATIONS = {
    "pending": "در انتظار پرداخت",
    "processing": "در حال آماده‌سازی",
    "completed": "تکمیل شده",
    "cancelled": "لغو شده",
    "canceled": "لغو شده",
    "refunded": "مبلغ بازپرداخت شده",
    "failed": "پرداخت ناموفق",
    "on-hold": "در انتظار بررسی",
    "on_hold": "در انتظار بررسی",
    "shipping": "در حال ارسال به مشتری",
    "shipped": "ارسال شده",
    "delivered": "تحویل داده شده",
}


class BaleShopBot:

    def __init__(self, client, api):
        self.client = client
        self.api = api
        self.users = {}

        self.tickets = {}
        self.tracking_requests = {}
        self.next_tracking_request_id = 1

    # -------------------------
    # ارسال پیام
    # -------------------------

    async def send(
        self,
        chat_id,
        text,
        reply_markup=None,
        parse_mode="HTML",
    ):
        payload = {
            "chat_id": chat_id,
            "text": str(text),
            "parse_mode": parse_mode,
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
        photo_url,
        caption=None,
        reply_markup=None,
    ):
        payload = {
            "chat_id": chat_id,
            "photo": photo_url,
        }

        if caption:
            payload["caption"] = str(caption)[:1000]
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
            "callback_query_id": callback_id
        }

        if text:
            payload["text"] = text

        response = await self.client.post(
            "answerCallbackQuery",
            json=payload,
        )

        response.raise_for_status()

    def inline_keyboard(self, rows):
        return {
            "inline_keyboard": rows
        }

    # -------------------------
    # دکمه‌های برگشت
    # -------------------------

    def back_to_home(self):
        return self.inline_keyboard([
            [{
                "text": "🔙 بازگشت به منوی اصلی",
                "callback_data": "home",
            }]
        ])

    def back_to_categories(self):
        return self.inline_keyboard([
            [{
                "text": "🔙 بازگشت به دسته‌بندی‌ها",
                "callback_data": "categories",
            }],
            [{
                "text": "🏠 منوی اصلی",
                "callback_data": "home",
            }]
        ])

    # -------------------------
    # شروع ربات
    # -------------------------

    async def start(self, chat_id):
        self.users.setdefault(chat_id, {})

        await self.send(
            chat_id,
            WELCOME,
            MAIN_MENU,
        )

        await self.send(
            chat_id,
            "🌐 برای ورود مستقیم به فروشگاه ارسا شاپ:",
            SITE_BUTTON,
        )

    # -------------------------
    # دسته‌بندی محصولات
    # -------------------------

    async def categories(self, chat_id):
        rows = []

        for index, name in enumerate(VIRTUAL_CATEGORIES):
            rows.append([
                {
                    "text": name,
                    "callback_data": f"virtual:{index}",
                }
            ])

        rows.append([
            {
                "text": "🔙 بازگشت به منوی اصلی",
                "callback_data": "home",
            }
        ])

        await self.send(
            chat_id,
            "🛍 <b>دسته‌بندی محصولات ارسا شاپ</b>\n\n"
            "دسته موردنظرتان را انتخاب کنید:",
            self.inline_keyboard(rows),
        )

    # -------------------------
    # نمایش محصولات
    # -------------------------

    async def show_products(
        self,
        chat_id,
        products,
        empty_text="محصولی پیدا نشد.",
    ):
        if not products:
            await self.send(
                chat_id,
                empty_text,
                self.back_to_categories(),
            )
            return

        for product in products[:30]:

            text = summary(product)
            image_url = main_image(product)

            markup = self.inline_keyboard([
                [
                    {
                        "text": "🔍 مشاهده جزئیات",
                        "callback_data": f"product:{product.get('id')}",
                    }
                ],
                [
                    {
                        "text": "🌐 مشاهده در سایت",
                        "url": product_url(product),
                    }
                ],
                [
                    {
                        "text": "🔙 بازگشت به دسته‌بندی‌ها",
                        "callback_data": "categories",
                    }
                ],
                [
                    {
                        "text": "🏠 منوی اصلی",
                        "callback_data": "home",
                    }
                ],
            ])

            try:
                if image_url:
                    await self.photo(
                        chat_id,
                        image_url,
                        text,
                        markup,
                    )
                else:
                    await self.send(
                        chat_id,
                        text,
                        markup,
                    )

            except Exception:
                logger.exception("Product display failed")

                await self.send(
                    chat_id,
                    text,
                    markup,
                )

    async def virtual_products(self, chat_id, category_name):
        category_ids = VIRTUAL_CATEGORIES.get(category_name)

        if not category_ids:
            await self.send(
                chat_id,
                SHOP_ERROR,
                self.back_to_categories(),
            )
            return

        try:
            all_products = []

            for category_id in category_ids:
                products = await self.api.category_products(
                    category_id
                )
                all_products.extend(products)

            unique_products = {}

            for product in all_products:
                if (
                    isinstance(product, dict)
                    and product.get("id") is not None
                ):
                    unique_products[str(product["id"])] = product

            await self.show_products(
                chat_id,
                list(unique_products.values()),
            )

        except Exception:
            logger.exception("Virtual category failed")

            await self.send(
                chat_id,
                SHOP_ERROR,
                self.back_to_categories(),
            )

    # -------------------------
    # جزئیات محصول
    # -------------------------

    async def product_detail(self, chat_id, product_id):
        try:
            product = await self.api.product(product_id)

            if not isinstance(product, dict):
                await self.send(
                    chat_id,
                    "محصول موردنظر پیدا نشد.",
                    self.back_to_categories(),
                )
                return

            text = summary(product)

            description = description_text(product)
            variants = variant_lines(product)
            specs = spec_lines(product)

            if description:
                text += (
                    "\n\n📝 <b>توضیحات:</b>\n"
                    + description[:2500]
                )

            if variants:
                text += (
                    "\n\n🎨 <b>رنگ و سایزبندی:</b>\n"
                    + variants[:1500]
                )

            if specs:
                text += (
                    "\n\n📋 <b>مشخصات:</b>\n"
                    + specs[:1500]
                )

            text += (
                "\n\n🔗 <a href='"
                + escape(product_url(product), quote=True)
                + "'>مشاهده محصول در سایت</a>"
            )

            markup = self.back_to_categories()
            image_url = main_image(product)

            if image_url:
                await self.photo(
                    chat_id,
                    image_url,
                    text,
                    markup,
                )
            else:
                await self.send(
                    chat_id,
                    text,
                    markup,
                )

        except Exception:
            logger.exception("Product detail failed")

            await self.send(
                chat_id,
                SHOP_ERROR,
                self.back_to_categories(),
            )

    # -------------------------
    # جستجوی محصولات
    # -------------------------

    async def search(self, chat_id, query):
        try:
            products = await self.api.search(query)

            await self.show_products(
                chat_id,
                products,
                "محصولی با این نام پیدا نشد.",
            )

        except Exception:
            logger.exception("Search failed")

            await self.send(
                chat_id,
                SHOP_ERROR,
                self.back_to_categories(),
            )

    # -------------------------
    # پیگیری سفارش
    # -------------------------

    async def ask_order_number(self, chat_id):
        self.users.setdefault(chat_id, {})
        self.users[chat_id]["state"] = "order"

        await self.send(
            chat_id,
            "📦 لطفاً شماره سفارش خود را ارسال کنید:",
            BACK_MENU,
        )

    async def track_order(self, chat_id, order_number):
        try:
            order = await self.api.order(order_number)

            if not order:
                await self.send(
                    chat_id,
                    "❌ سفارش موردنظر پیدا نشد.\n"
                    "لطفاً شماره سفارش را بررسی کنید.",
                    self.back_to_home(),
                )
                return

            raw_status = (
                order.get("status")
                or order.get("order_status")
                or ""
            )

            status = STATUS_TRANSLATIONS.get(
                str(raw_status).lower(),
                "در حال بررسی",
            )

            tracking_code = (
                order.get("tracking_code")
                or order.get("post_tracking_code")
                or order.get("tracking_number")
            )

            message = (
                f"📦 <b>اطلاعات سفارش "
                f"{escape(str(order_number))}</b>\n\n"
                f"وضعیت سفارش: <b>{status}</b>\n"
            )

            rows = []

            if tracking_code:
                safe_code = escape(str(tracking_code))

                message += (
                    "\n📮 کد رهگیری مرسوله:\n"
                    f"<code>{safe_code}</code>\n\n"
                    "برای پیگیری مرسوله از دکمه زیر استفاده کنید."
                )

                rows.append([
                    {
                        "text": "📮 رهگیری در سایت پست",
                        "url": POST_TRACKING_URL,
                    }
                ])

            else:
                message += (
                    "\n📮 هنوز کد رهگیری پستی برای این سفارش "
                    "ثبت نشده است.\n"
                    "در صورت تمایل، درخواست دریافت کد را "
                    "برای پشتیبانی بفرستید."
                )

                request_id = str(
                    self.next_tracking_request_id
                )
                self.next_tracking_request_id += 1

                self.tracking_requests[request_id] = {
                    "chat_id": chat_id,
                    "order_number": str(order_number),
                }

                rows.append([
                    {
                        "text": "📨 درخواست کد رهگیری",
                        "callback_data": f"rt:{request_id}",
                    }
                ])

            rows.append([
                {
                    "text": "🏠 بازگشت به منوی اصلی",
                    "callback_data": "home",
                }
            ])

            await self.send(
                chat_id,
                message,
                self.inline_keyboard(rows),
            )

        except Exception:
            logger.exception("Order tracking failed")

            await self.send(
                chat_id,
                "در دریافت اطلاعات سفارش مشکلی پیش آمد.\n"
                "لطفاً کمی بعد دوباره تلاش کنید.",
                self.back_to_home(),
            )

    # -------------------------
    # درخواست کد رهگیری
    # -------------------------

    async def request_tracking_code(
        self,
        chat_id,
        request_id,
    ):
        request_data = self.tracking_requests.get(
            str(request_id)
        )

        if (
            not request_data
            or request_data["chat_id"] != chat_id
        ):
            await self.send(
                chat_id,
                "این درخواست معتبر نیست. لطفاً دوباره سفارش خود را پیگیری کنید.",
                self.back_to_home(),
            )
            return

        if not SUPPORT_CHAT_ID:
            await self.send(
                chat_id,
                "⚠️ در حال حاضر امکان ارسال درخواست به پشتیبانی وجود ندارد.",
                self.back_to_home(),
            )
            return

        order_number = request_data["order_number"]

        try:
            result = await self.send(
                SUPPORT_CHAT_ID,
                "📨 <b>درخواست کد رهگیری مرسوله</b>\n\n"
                f"📦 شماره سفارش: "
                f"<code>{escape(order_number)}</code>\n"
                f"🆔 شناسه مشتری: "
                f"<code>{chat_id}</code>\n\n"
                "لطفاً پس از دریافت کد، با پاسخ به همین پیام، "
                "کد رهگیری را ارسال کنید.",
            )

            support_result = result.get("result", {})
            support_message_id = support_result.get(
                "message_id"
            )

            if not support_message_id:
                raise RuntimeError(
                    "شناسه پیام پشتیبانی دریافت نشد."
                )

            self.tickets[str(support_message_id)] = {
                "chat_id": chat_id,
                "type": "tracking",
                "order_number": order_number,
            }

            self.tracking_requests.pop(
                str(request_id),
                None,
            )

            await self.send(
                chat_id,
                "✅ درخواست کد رهگیری شما برای پشتیبانی ارسال شد.\n"
                "پس از ثبت کد، آن را همین‌جا دریافت می‌کنید.",
                MAIN_MENU,
            )

        except Exception:
            logger.exception(
                "Tracking request forwarding failed"
            )

            await self.send(
                chat_id,
                "در ارسال درخواست مشکلی پیش آمد. لطفاً کمی بعد تلاش کنید.",
                self.back_to_home(),
            )

    # -------------------------
    # درخواست عکس غیرژورنالی
    # -------------------------

    async def ask_photo_request(self, chat_id):
        self.users.setdefault(chat_id, {})
        self.users[chat_id]["state"] = "photo_request"

        await self.send(
            chat_id,
            "📸 <b>درخواست عکس غیرژورنالی محصول</b>\n\n"
            "لطفاً نام محصول یا لینک آن را ارسال کنید.\n\n"
            "درخواست شما برای پشتیبانی ارسا شاپ ارسال می‌شود.",
            BACK_MENU,
        )

    # -------------------------
    # پشتیبانی
    # -------------------------

    async def support(self, chat_id):
        self.users.setdefault(chat_id, {})
        self.users[chat_id]["state"] = "support"

        await self.send(
            chat_id,
            "🎧 پیام خود را ارسال کنید تا به پشتیبانی ارسا شاپ منتقل شود.",
            BACK_MENU,
        )

    async def forward_to_support(
        self,
        message,
        chat_id,
        kind,
    ):
        if not SUPPORT_CHAT_ID:
            await self.send(
                chat_id,
                "⚠️ بخش پشتیبانی هنوز تنظیم نشده است.",
                self.back_to_home(),
            )
            return

        user = message.get("from", {})
        name = user.get("first_name", "مشتری")
        username = user.get("username", "")

        header = (
            "📩 <b>پیام جدید ارسا شاپ</b>\n\n"
            f"👤 نام: {escape(str(name))}\n"
            f"🆔 شناسه مشتری: <code>{chat_id}</code>\n"
        )

        if username:
            header += (
                f"نام کاربری: @{escape(str(username))}\n"
            )

        if kind == "photo_request":
            header += "\n📸 <b>درخواست عکس غیرژورنالی</b>\n"

        elif kind == "support":
            header += "\n🎧 <b>پیام پشتیبانی</b>\n"

        if message.get("text"):
            header += "\n" + escape(message["text"])

        try:
            result = await self.send(
                SUPPORT_CHAT_ID,
                header,
            )

            support_message_id = (
                result.get("result", {}).get("message_id")
            )

            if support_message_id:
                self.tickets[str(support_message_id)] = {
                    "chat_id": chat_id,
                    "type": kind,
                }

            if message.get("photo"):
                file_id = message["photo"][-1]["file_id"]

                response = await self.client.post(
                    "sendPhoto",
                    json={
                        "chat_id": SUPPORT_CHAT_ID,
                        "photo": file_id,
                        "caption": "📎 تصویر ارسالی مشتری",
                    },
                )

                response.raise_for_status()

            await self.send(
                chat_id,
                "✅ درخواست شما برای پشتیبانی ارسا شاپ ارسال شد.\n"
                "پس از بررسی، پاسخ برای شما ارسال می‌شود.",
                MAIN_MENU,
            )

        except Exception:
            logger.exception(
                "Support forwarding failed"
            )

            await self.send(
                chat_id,
                "در ارسال پیام مشکلی پیش آمد. لطفاً دوباره تلاش کنید.",
                self.back_to_home(),
            )

    # -------------------------
    # پاسخ مدیر به مشتری
    # -------------------------

    async def admin_reply(self, message):
        reply = message.get("reply_to_message") or {}
        replied_id = str(reply.get("message_id"))

        ticket = self.tickets.get(replied_id)

        if not ticket:
            return False

        customer_id = ticket["chat_id"]
        text = message.get("text", "").strip()

        try:
            if ticket["type"] == "tracking":

                if not text:
                    await self.send(
                        SUPPORT_CHAT_ID,
                        "برای ارسال کد رهگیری، لطفاً کد را به‌صورت پیام متنی بفرستید.",
                    )
                    return True

                order_number = ticket["order_number"]

                await self.send(
                    customer_id,
                    "📮 <b>کد رهگیری مرسوله شما</b>\n\n"
                    f"شماره سفارش: "
                    f"<code>{escape(order_number)}</code>\n"
                    f"کد رهگیری: <code>{escape(text)}</code>\n\n"
                    "برای پیگیری مرسوله روی دکمه زیر بزنید.",
                    self.inline_keyboard([
                        [{
                            "text": "📮 رهگیری در سایت پست",
                            "url": POST_TRACKING_URL,
                        }],
                        [{
                            "text": "🏠 منوی اصلی",
                            "callback_data": "home",
                        }]
                    ]),
                )

                self.tickets.pop(replied_id, None)
                return True

            if text:
                await self.send(
                    customer_id,
                    "🎧 <b>پاسخ پشتیبانی ارسا شاپ:</b>\n\n"
                    + escape(text),
                    MAIN_MENU,
                )

            elif message.get("photo"):
                photo_id = message["photo"][-1]["file_id"]

                response = await self.client.post(
                    "sendPhoto",
                    json={
                        "chat_id": customer_id,
                        "photo": photo_id,
                        "caption": "📸 تصویر ارسالی از پشتیبانی ارسا شاپ",
                    },
                )

                response.raise_for_status()

            elif message.get("document"):
                document_id = message["document"]["file_id"]

                response = await self.client.post(
                    "sendDocument",
                    json={
                        "chat_id": customer_id,
                        "document": document_id,
                    },
                )

                response.raise_for_status()

            else:
                return False

            self.tickets.pop(replied_id, None)
            return True

        except Exception:
            logger.exception("Admin reply failed")
            return False

    # -------------------------
    # مدیریت دکمه‌های شیشه‌ای
    # -------------------------

    async def handle_callback(self, callback):
        callback_id = callback.get("id")
        data = callback.get("data", "")

        message = callback.get("message", {})
        chat_id = message.get("chat", {}).get("id")

        if not chat_id:
            return

        try:
            await self.answer_callback(callback_id)
        except Exception:
            logger.exception("Callback answer failed")

        if data == "home":
            await self.start(chat_id)

        elif data == "categories":
            await self.categories(chat_id)

        elif data.startswith("virtual:"):
            try:
                index = int(data.split(":", 1)[1])

                category_name = list(
                    VIRTUAL_CATEGORIES.keys()
                )[index]

                await self.virtual_products(
                    chat_id,
                    category_name,
                )

            except (ValueError, IndexError):
                await self.send(
                    chat_id,
                    "دسته‌بندی پیدا نشد.",
                    self.back_to_categories(),
                )

        elif data.startswith("product:"):
            product_id = data.split(":", 1)[1]

            await self.product_detail(
                chat_id,
                product_id,
            )

        elif data.startswith("rt:"):
            request_id = data.split(":", 1)[1]

            await self.request_tracking_code(
                chat_id,
                request_id,
            )

    # -------------------------
    # دریافت پیام‌های مشتری
    # -------------------------

    async def handle(self, message):
        chat = message.get("chat", {})
        chat_id = chat.get("id")

        if not chat_id:
            return

        text = message.get("text", "").strip()

        # دستور دریافت شناسه عددی بله
        if text == "/myid":
            await self.send(
                chat_id,
                "🆔 <b>شناسه عددی حساب بله شما:</b>\n\n"
                f"<code>{escape(str(chat_id))}</code>\n\n"
                "این شناسه را برای تنظیم پنل مدیریت نگه دارید.",
            )
            return

        # پیام‌های مدیر در پشتیبانی
        if (
            SUPPORT_CHAT_ID
            and str(chat_id) == str(SUPPORT_CHAT_ID)
        ):
            if await self.admin_reply(message):
                return

        # شروع مجدد و بازگشت به منوی اصلی
        if text == "/start" or text in (
            "🔙 منوی اصلی",
            "🔙 بازگشت به منوی اصلی",
        ):
            await self.start(chat_id)
            return

        user_data = self.users.get(chat_id, {})
        state = user_data.get("state")

        # دریافت پیام پشتیبانی یا درخواست عکس
        if state in ("photo_request", "support"):
            if not text and not message.get("photo"):
                return

            await self.forward_to_support(
                message,
                chat_id,
                state,
            )

            self.users[chat_id] = {}
            return

        if not text:
            return

        if text == "🛍 مشاهده محصولات":
            await self.categories(chat_id)

        elif text == "🔍 جستجوی محصولات":
            self.users.setdefault(chat_id, {})
            self.users[chat_id]["state"] = "search"

            await self.send(
                chat_id,
                "🔍 نام محصول موردنظر را وارد کنید:",
                BACK_MENU,
            )

        elif text == "📦 پیگیری سفارش":
            await self.ask_order_number(chat_id)

        elif text == "📸 دریافت عکس غیرژورنالی":
            await self.ask_photo_request(chat_id)

        elif text == "🎧 پشتیبانی":
            await self.support(chat_id)

        elif text == "🌐 ورود به سایت ارسا شاپ":
            await self.send(
                chat_id,
                "🌐 برای ورود به فروشگاه ارسا شاپ:",
                SITE_BUTTON,
            )

        elif state == "order":
            order_number = parse_order_number(text)

            if not order_number:
                await self.send(
                    chat_id,
                    "شماره سفارش معتبر نیست. لطفاً دوباره وارد کنید.",
                    BACK_MENU,
                )
                return

            self.users[chat_id] = {}

            await self.track_order(
                chat_id,
                order_number,
            )

        elif state == "search":
            self.users[chat_id] = {}

            await self.search(
                chat_id,
                text,
            )

        elif text.startswith("/"):
            await self.start(chat_id)

        else:
            await self.send(
                chat_id,
                "لطفاً یکی از گزینه‌های منو را انتخاب کنید.",
                MAIN_MENU,
            )
