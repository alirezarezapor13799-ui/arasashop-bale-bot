
import re
from html import unescape
from urllib.parse import quote

SITE_URL = "https://arasashop.ir"


def product_url(product):
    product_id = product.get("id")
    slug = product.get("slug") or ""
    return f"{SITE_URL}/product/{product_id}/{quote(str(slug))}/"


def is_available(product):
    return bool(product.get("is_available", product.get("stock", 0)))


def price_lines(product):
    price = product.get("price", 0)
    sale_price = product.get("sale_price")

    try:
        price = int(price or 0)
        sale_price = int(sale_price) if sale_price else None
    except (ValueError, TypeError):
        return "قیمت: نامشخص"

    if sale_price and sale_price != price:
        return (
            f"قیمت: {sale_price:,} تومان\n"
            f"قیمت قبلی: {price:,} تومان"
        )

    return f"قیمت: {price:,} تومان"


def summary(product):
    name = product.get("name", "محصول")
    return (
        f"🛍 <b>{name}</b>\n"
        f"{price_lines(product)}\n"
        f"وضعیت: {'موجود' if is_available(product) else 'ناموجود'}"
    )


def main_image(product):
    images = product.get("images") or []

    if images and isinstance(images[0], dict):
        return images[0].get("image") or images[0].get("url")

    return product.get("image") or product.get("image_url")


def other_images(product):
    images = product.get("images") or []
    result = []

    for item in images[1:]:
        if isinstance(item, dict):
            url = item.get("image") or item.get("url")
        else:
            url = item

        if url:
            result.append(url)

    return result


def description_text(product):
    value = product.get("description") or ""
    value = re.sub(r"<[^>]+>", " ", str(value))
    return unescape(value).strip()


def variant_lines(product):
    variants = product.get("variants") or []
    lines = []

    for item in variants:
        if isinstance(item, dict):
            name = item.get("name") or item.get("title") or ""
            color = item.get("color") or ""
            size = item.get("size") or ""
            stock = item.get("stock", "")

            parts = [str(x) for x in (name, color, size) if x]

            if parts:
                line = " - ".join(parts)
                if stock != "":
                    line += f" | موجودی: {stock}"
                lines.append(line)

    return "\n".join(lines)


def spec_lines(product):
    specs = product.get("attributes") or product.get("specifications") or []
    lines = []

    if isinstance(specs, dict):
        for key, value in specs.items():
            lines.append(f"{key}: {value}")

    elif isinstance(specs, list):
        for item in specs:
            if isinstance(item, dict):
                key = item.get("name") or item.get("title")
                value = item.get("value")

                if key and value:
                    lines.append(f"{key}: {value}")

    return "\n".join(lines)
