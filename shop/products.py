
import re
from html import unescape, escape
from urllib.parse import quote

SITE_URL = "https://arasashop.ir"


def product_url(product):
    product_id = product.get("id")
    slug = product.get("slug") or ""

    if not product_id:
        return SITE_URL

    return (
        f"{SITE_URL}/product/{product_id}/"
        f"{quote(str(slug), safe='')}/"
    )


def is_available(product):
    stock_type = product.get("stock_type") or {}

    if isinstance(stock_type, dict):
        stock_type = stock_type.get("value", "")

    stock_type = str(stock_type).strip().lower()

    # موجودی نامحدود همیشه موجود محسوب می‌شود
    if stock_type in ("unlimited", "نامحدود"):
        return True

    available = product.get("available")

    if isinstance(available, bool):
        return available

    if isinstance(available, str):
        value = available.strip().lower()

        if value in ("true", "1", "yes", "available"):
            return True

        if value in ("false", "0", "no", "unavailable"):
            return False

    if available is not None:
        try:
            return int(available) > 0
        except (ValueError, TypeError):
            pass

    stock = product.get(
        "stock_number",
        product.get("stock", product.get("quantity"))
    )

    if stock is not None:
        try:
            return int(stock) > 0
        except (ValueError, TypeError):
            return bool(stock)

    return True


def price_lines(product):
    try:
        price = int(product.get("price") or 0)
        old_price = int(product.get("compare_at_price") or 0)
    except (ValueError, TypeError):
        return "قیمت: نامشخص"

    if price <= 0:
        return "قیمت: نامشخص"

    if old_price > price:
        return (
            f"💰 قیمت فروش: {price:,} تومان\n"
            f"قیمت قبلی: {old_price:,} تومان"
        )

    return f"💰 قیمت: {price:,} تومان"


def summary(product):
    name = product.get("name") or product.get("title") or "محصول"
    name = escape(str(name))

    status = "موجود" if is_available(product) else "ناموجود"

    return (
        f"🛍 <b>{name}</b>\n"
        f"{price_lines(product)}\n"
        f"وضعیت: {status}"
    )


def main_image(product):
    default_image = product.get("default_image")

    if isinstance(default_image, dict):
        image = default_image.get("image")

        if image:
            return image

    images = product.get("images") or []

    if isinstance(images, list):
        for item in images:
            if isinstance(item, dict) and item.get("default"):
                image = item.get("image") or item.get("url")

                if image:
                    return image

        for item in images:
            if isinstance(item, dict):
                image = (
                    item.get("image")
                    or item.get("url")
                    or item.get("image_url")
                )

                if image:
                    return image

            elif isinstance(item, str) and item:
                return item

    return (
        product.get("image")
        or product.get("image_url")
        or product.get("thumbnail")
    )


def other_images(product):
    images = product.get("images") or []
    main = main_image(product)
    result = []

    if not isinstance(images, list):
        return result

    for item in images:
        if isinstance(item, dict):
            url = (
                item.get("image")
                or item.get("url")
                or item.get("image_url")
            )
        else:
            url = item if isinstance(item, str) else None

        if url and url != main and url not in result:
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
            part for part in (_text(item) for item in value) if part
        )

    return str(value).strip()


def _get_stock(item):
    for key in (
        "stock",
        "stock_number",
        "quantity",
        "available_quantity",
        "inventory"
    ):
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
