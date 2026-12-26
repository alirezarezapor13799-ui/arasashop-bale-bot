
import re


def parse_order_number(value):
    if not value:
        return None

    value = str(value).strip()

    # تبدیل اعداد فارسی و عربی به انگلیسی
    persian = "۰۱۲۳۴۵۶۷۸۹"
    arabic = "٠١٢٣٤٥٦٧٨٩"

    for i in range(10):
        value = value.replace(persian[i], str(i))
        value = value.replace(arabic[i], str(i))

    # استخراج شماره سفارش
    match = re.search(r"\d+", value)

    if not match:
        return None

    return match.group(0)


def price_fa(value):
    if value is None:
        return "استعلام قیمت"

    try:
        number = int(float(value))
        return f"{number:,} تومان"
    except (ValueError, TypeError):
        return str(value)
