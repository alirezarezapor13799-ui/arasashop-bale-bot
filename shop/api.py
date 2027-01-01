
import os
import json
import logging
import asyncio
import re
import unicodedata

from urllib.request import Request, urlopen
from urllib.parse import urlencode
from urllib.error import HTTPError, URLError


logger = logging.getLogger(__name__)


class ShopAPI:
    BASE_URL = "https://arasashop.ir/api/v4/"

    def __init__(self, token=None, timeout=30):
        self.token = token or os.getenv("MIXIN_API_TOKEN")
        self.timeout = timeout

        if not self.token:
            raise RuntimeError(
                "متغیر MIXIN_API_TOKEN تنظیم نشده است."
            )

        self.headers = {
            "Authorization": f"Api-Key {self.token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "ArasaShop-BaleBot/1.0",
        }

    # -------------------------------------------------
    # نرمال‌سازی متن
    # -------------------------------------------------

    @staticmethod
    def normalize_text(value):
        value = str(value or "").strip().lower()

        replacements = {
            "ي": "ی",
            "ك": "ک",
            "ۀ": "ه",
            "ة": "ه",
            "ؤ": "و",
            "أ": "ا",
            "إ": "ا",
            "آ": "ا",
            "‌": " ",
            "\u200c": " ",
            "\u200f": "",
            "\ufeff": "",
        }

        for old, new in replacements.items():
            value = value.replace(old, new)

        value = unicodedata.normalize("NFKC", value)
        value = re.sub(r"[^\w\s]", " ", value)
        value = re.sub(r"\s+", " ", value)

        return value.strip()

    # -------------------------------------------------
    # درخواست HTTP
    # -------------------------------------------------

    def _request_sync(self, endpoint, params=None):
        endpoint = str(endpoint).lstrip("/")
        url = self.BASE_URL + endpoint

        if params:
            query = urlencode(params, doseq=True)
            url = f"{url}?{query}"

        request = Request(
            url,
            headers=self.headers,
            method="GET",
        )

        try:
            with urlopen(
                request,
                timeout=self.timeout
            ) as response:

                raw_data = response.read().decode("utf-8")
                result = json.loads(raw_data)

            if isinstance(result, dict):
                if result.get("status") == "error":
                    raise RuntimeError(
                        result.get(
                            "message",
                            "خطای API فروشگاه"
                        )
                    )

            return result

        except HTTPError as exc:
            error_body = exc.read().decode(
                "utf-8",
                errors="replace",
            )

            logger.error(
                "Shop API HTTP error %s: %s",
                exc.code,
                error_body,
            )

            raise RuntimeError(
                f"خطای ارتباط با فروشگاه: HTTP {exc.code}"
            ) from exc

        except URLError as exc:
            logger.error(
                "Shop API connection error: %s",
                exc,
            )

            raise RuntimeError(
                "ارتباط با سایت ارسا شاپ برقرار نشد."
            ) from exc

        except json.JSONDecodeError as exc:
            logger.error(
                "Invalid JSON response from Shop API"
            )

            raise RuntimeError(
                "پاسخ سایت قابل خواندن نیست."
            ) from exc

    async def _request(self, endpoint, params=None):
        return await asyncio.to_thread(
            self._request_sync,
            endpoint,
            params,
        )

    # -------------------------------------------------
    # استخراج اطلاعات API
    # -------------------------------------------------

    @staticmethod
    def _extract_data(result):
        if isinstance(result, dict):
            data = result.get("data", result)

            if isinstance(data, dict):
                for key in (
                    "results",
                    "products",
                    "items",
                    "orders",
                ):
                    if isinstance(data.get(key), list):
                        return data[key]

            return data

        return result

    # -------------------------------------------------
    # محصولات
    # -------------------------------------------------

    async def get_products(self, params=None):
        result = await self._request(
            "products/",
            params=params,
        )

        data = self._extract_data(result)

        if isinstance(data, list):
            return data

        if isinstance(data, dict):
            return [data]

        return []

    async def get_all_products(self):
        return await self.get_products()

    async def all_products(self):
        return await self.get_products()

    async def get_product(self, product_id):
        if not product_id:
            raise ValueError(
                "شناسه محصول معتبر نیست."
            )

        result = await self._request(
            f"products/{product_id}/"
        )

        data = self._extract_data(result)

        if isinstance(data, dict):
            return data

        if isinstance(data, list) and data:
            return data[0]

        return None

    async def get_product_by_id(self, product_id):
        return await self.get_product(product_id)

    async def product(self, product_id):
        return await self.get_product(product_id)

    # -------------------------------------------------
    # جستجوی محصولات
    # -------------------------------------------------

    @classmethod
    def _product_search_text(cls, item):
        if not isinstance(item, dict):
            return ""

        fields = (
            "name",
            "title",
            "description",
            "short_description",
            "slug",
            "sku",
        )

        values = []

        for field in fields:
            value = item.get(field)

            if isinstance(value, (str, int, float)):
                values.append(str(value))

        return cls.normalize_text(
            " ".join(values)
        )

    @classmethod
    def _search_score(cls, query, product_text):
        query = cls.normalize_text(query)

        if not query or not product_text:
            return 0

        if query == product_text:
            return 100

        if query in product_text:
            return 90

        query_words = set(query.split())
        product_words = set(product_text.split())

        if not query_words:
            return 0

        matched = query_words.intersection(
            product_words
        )

        ratio = len(matched) / len(query_words)

        if ratio == 1:
            return 80

        if ratio >= 0.6:
            return int(60 * ratio)

        return 0

    async def search_products(self, query, limit=20):
        query = self.normalize_text(query)

        if not query:
            return []

        products = await self.get_products()
        ranked = []

        for item in products:
            if not isinstance(item, dict):
                continue

            searchable_text = self._product_search_text(
                item
            )

            score = self._search_score(
                query,
                searchable_text,
            )

            if score > 0:
                ranked.append((score, item))

        ranked.sort(
            key=lambda result: result[0],
            reverse=True,
        )

        return [
            item
            for score, item in ranked[:limit]
        ]

    async def search(self, query):
        return await self.search_products(query)

    # -------------------------------------------------
    # دریافت سفارش
    # -------------------------------------------------

    async def get_order(self, order_number):
        if not order_number:
            raise ValueError(
                "شماره سفارش وارد نشده است."
            )

        order_number = str(order_number).strip()

        if not order_number.isdigit():
            raise ValueError(
                "شماره سفارش باید عددی باشد."
            )

        result = await self._request(
            f"orders/{order_number}/"
        )

        if not isinstance(result, dict):
            raise RuntimeError(
                "ساختار پاسخ سفارش معتبر نیست."
            )

        if result.get("status") == "error":
            raise RuntimeError(
                result.get(
                    "message",
                    "سفارش پیدا نشد."
                )
            )

        data = result.get("data", result)

        if not isinstance(data, dict):
            raise RuntimeError(
                "اطلاعات سفارش دریافت نشد."
            )

        # ثبت ساختار بخش ارسال برای بررسی کد رهگیری
        # اطلاعات شخصی مشتری عمداً در لاگ ثبت نمی‌شود.
        shipping = data.get("shipping")

        logger.warning(
            "ORDER %s SHIPPING DATA: %s",
            order_number,
            json.dumps(
                shipping,
                ensure_ascii=False,
                default=str,
            )
        )

        return data

    async def order(self, order_number):
        return await self.get_order(order_number)

    async def get_order_by_id(self, order_number):
        return await self.get_order(order_number)

    # -------------------------------------------------
    # بررسی اتصال API
    # -------------------------------------------------

    async def test_connection(self):
        try:
            products = await self.get_products()

            logger.info(
                "Arasa Shop API connected. Products: %s",
                len(products),
            )

            return True

        except Exception:
            logger.exception(
                "Arasa Shop API connection failed"
            )

            return False

    # -------------------------------------------------
    # بستن اتصال
    # -------------------------------------------------

    async def close(self):
        return None
