import re
from datetime import datetime
from zoneinfo import ZoneInfo


def normalize(value):
    value = str(value or "")
    return value.replace("ي", "ی").replace("ك", "ک").strip()


def to_fa(value):
    return str(value).translate(
        str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
    )


def price_fa(value):
    try:
        return to_fa(f"{int(value):,}") + " تومان"
    except (ValueError, TypeError):
        return "نامشخص"


def parse_order_number(value):
    value = normalize(value)
    value = value.translate(
        str.maketrans("۰۱۲۳۴۵۶۷۸۹", "0123456789")
    )
    if re.fullmatch(r"[1-9][0-9]{0,11}", value):
        return value
    return None


def now_fa():
    return datetime.now(
        ZoneInfo("Asia/Tehran")
    ).strftime("%Y/%m/%d %H:%M")
