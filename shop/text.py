
import re


def normalize_digits(value):
    """تبدیل اعداد فارسی و عربی به انگلیسی."""
    value = str(value or "")

    persian = "۰۱۲۳۴۵۶۷۸۹"
    arabic = "٠١٢٣٤٥٦٧٨٩"

    translation = {}

    for i in range(10):
        translation[ord(persian[i])] = str(i)
        translation[ord(arabic[i])] = str(i)

    return value.translate(translation)


def parse_order_number(value):
    """
    استخراج شماره سفارش از متن فارسی یا انگلیسی.
    """
    if not value:
        return None

    value = normalize_digits(value).strip()

    match = re.search(r"\d+", value)

    if not match:
        return None

    return match.group(0)


def price_fa(value):
    """
    نمایش قیمت به تومان.
    """
    if value is None or value == "":
        return "استعلام قیمت"

    try:
        number = int(float(normalize_digits(value)))
        return f"{number:,} تومان"

    except (ValueError, TypeError, OverflowError):
        return str(value)


def clean_text(value):
    """
    پاک‌سازی متن ورودی کاربر.
    """
    if value is None:
        return ""

    return str(value).strip()
