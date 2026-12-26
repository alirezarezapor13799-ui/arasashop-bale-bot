
import re
from html import unescape
from urllib.parse import quote

SITE_URL = "https://arasashop.ir"


def product_url(product):
    product_id = product.get("id")
    slug = product.get("slug") or ""
    return f"{SITE_URL}/product/{product_id}/{quote(str(slug))}/"


def is_available(product):
    value = product.get("is_available")

    if value is not None:
        return bool(value)

    stock = product.get("stock", product.get("quantity"))

    if stock is not None:
        try:
            return int(stock) > 0
        except (ValueError, TypeError):
            return bool(stock)

    return True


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
            f"قیمت فروش: {sale_price:,} تومان\n"
            f"قیمت قبلی: {price:,} تومان"
        )

    if price > 0:
        return f"قیمت: {price:,} تومان"

    return "قیمت: نامشخص"


def summary(product):
    name = product.get("name") or product.get("title") or "محصول"

    return (
        f"🛍 <b>{name}</b>\n"
        f"{price_lines(product)}\n"
        f"وضعیت: {'موجود' if is_available(product) else 'ناموجود'}"
    )


def main_image(product):
    images = product.get("images") or []

    if isinstance(images, list) and images:
        first = images[0]

        if isinstance(first, dict):
            return (
                first.get("image")
                or first.get("url")
                or first.get("image_url")
            )

        if isinstance(first, str):
            return first

    return (
        product.get("image")
        or product.get("image_url")
        or product.get("thumbnail")
    )


def other_images(product):
    images = product.get("images") or []
    result = []

    if not isinstance(images, list):
        return result

    for item in images[1:]:
        if isinstance(item, dict):
            url = (
                item.get("image")
                or item.get("url")
                or item.get("image_url")
            )
        else:
            url = item

        if url and url not in result:
            result.append(url)

    return result


def description_text(product):
    value = product.get("description") or ""

    value = re.sub(
        r"<(script|style).*?>.*?</\1>",
        " ",
        str(value),
        flags=re.IGNORECASE | re.DOTALL
    )

    value = re.sub(r"<[^>]+>", " ", value)
    value = unescape(value)

    return re.sub(r"\s+", " ", value).strip()


def _as_list(value):
    """تبدیل ساختارهای مختلف API به فهرست."""
    if isinstance(value, list):
        return value

    if isinstance(value, dict):
        for key in ("results", "data", "items", "values"):
            nested = value.get(key)

            if isinstance(nested, list):
                return nested

        return [value]

    return []


def _text(value):
    """استخراج نام از مقدار متنی یا شیء."""
    if value is None:
        return ""

    if isinstance(value, dict):
        for key in (
            "name",
            "title",
            "label",
            "value",
            "color_name",
            "size_name"
        ):
            if value.get(key) is not None:
                return _text(value[key])

        return ""

    if isinstance(value, list):
        return ", ".join(
            part for part in (_text(x) for x in value) if part
        )

    return str(value).strip()


def _get_stock(item):
    for key in ("stock", "quantity", "available_quantity", "inventory"):
        value = item.get(key)

        if value is not None and not isinstance(value, dict):
            return value

    return None


def _variant_line(item):
    if not isinstance(item, dict):
        return ""

    name = _text(item.get("name") or item.get("title"))
    color = _text(
        item.get("color")
        or item.get("color_name")
        or item.get("colour")
    )
    size = _text(
        item.get("size")
        or item.get("size_name")
    )

    # بعضی APIها رنگ و سایز را داخل attributes می‌گذارند.
    attributes = item.get("attributes") or item.get("options") or []

    for attribute in _as_list(attributes):
        if not isinstance(attribute, dict):
            continue

        key = _text(
            attribute.get("name")
            or attribute.get("title")
            or attribute.get("attribute")
        ).lower()

        value = _text(
            attribute.get("value")
            or attribute.get("option")
        )

        if not value:
            continue

        if any(word in key for word in ("رنگ", "color", "colour")):
            color = color or value

        if any(word in key for word in ("سایز", "اندازه", "size")):
            size = size or value

    parts = []

    if name:
        parts.append(name)

    if color:
        parts.append("رنگ: " + color)

    if size:
        parts.append("سایز: " + size)

    stock = _get_stock(item)

    if stock is not None:
        parts.append("موجودی: " + str(stock))

    return " | ".join(parts)


def variant_lines(product):
    """
    استخراج تنوع محصولات از کلیدهای رایج API.
    اطلاعات موجود را نمایش می‌دهد و ساختار ناشناخته را حدس نمی‌زند.
    """
    variants = None

    for key in (
        "variants",
        "variations",
        "product_variants",
        "variant_list"
    ):
        if product.get(key):
            variants = product[key]
            break

    if variants is None:
        return ""

    lines = []

    for item in _as_list(variants):
        line = _variant_line(item)

        if line and line not in lines:
            lines.append(line)

    return "\n".join(lines)


def spec_lines(product):
    specs = (
        product.get("attributes")
        or product.get("specifications")
        or product.get("properties")
        or []
    )

    lines = []

    if isinstance(specs, dict):
        for key, value in specs.items():
            value_text = _text(value)

            if key and value_text:
                lines.append(f"{key}: {value_text}")

    else:
        for item in _as_list(specs):
            if not isinstance(item, dict):
                continue

            key = (
                item.get("name")
                or item.get("title")
                or item.get("label")
            )

            value = (
                item.get("value")
                or item.get("display_value")
            )

            if key and value is not None:
                value_text = _text(value)

                if value_text:
                    lines.append(f"{key}: {value_text}")

    return "\n".join(dict.fromkeys(lines))
