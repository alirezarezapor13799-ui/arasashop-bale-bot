SITE_URL = "https://arasashop.ir"

WELCOME = """
سلام 👋
به فروشگاه ارسا شاپ خوش آمدید 🌹

برای مشاهده محصولات و خدمات، یکی از گزینه‌های زیر را انتخاب کنید.
"""

SHOP_ERROR = """
متأسفانه ارتباط با فروشگاه برقرار نشد.
لطفاً کمی بعد دوباره تلاش کنید.
"""

MAIN_MENU = {
    "keyboard": [
        [{"text": "🛍 مشاهده محصولات"}],
        [{"text": "🔍 جستجوی محصولات"}],
        [{"text": "📦 پیگیری سفارش"}],
        [{"text": "📸 دریافت عکس غیرژورنالی"}],
        [{"text": "🎧 پشتیبانی"}]
    ],
    "resize_keyboard": True
}

SITE_BUTTON = {
    "inline_keyboard": [
        [{
            "text": "🌐 ورود به سایت ارسا شاپ",
            "url": SITE_URL
        }]
    ]
}

BACK_MENU = {
    "keyboard": [
        [{"text": "🔙 بازگشت به منوی اصلی"}]
    ],
    "resize_keyboard": True
}

BACK_BUTTON = {
    "inline_keyboard": [
        [{
            "text": "🔙 بازگشت",
            "callback_data": "back"
        }]
    ]
}
