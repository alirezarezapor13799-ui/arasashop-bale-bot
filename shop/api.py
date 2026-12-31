
import os
import json
import logging
import asyncio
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
            raise RuntimeError("متغیر MIXIN_API_TOKEN تنظیم نشده است.")

        self.headers = {
            "Authorization": f"Api-Key {self.token}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "User-Agent": "ArasaShop-BaleBot/1.0",
        }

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
            with urlopen(request, timeout=self.timeout) as response:
                raw_data = response.read().decode("utf-8")
                result = json.loads(raw_data)

            if isinstance(result, dict):
                if result.get("status") == "error":
                    raise RuntimeError(
                        result.get("message", "خطای API فروشگاه")
                    )

            return result

        except HTTPError as exc:
            error_body = exc.read().decode(
                "utf-8", errors="replace"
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
            logger.error("Shop API connection error: %s", exc)
            raise RuntimeError(
                "ارتباط با سایت ارسا شاپ برقرار نشد."
            ) from exc

        except json.JSONDecodeError as exc:
            logger.error("Invalid JSON response from Shop API")
            raise RuntimeError(
                "پاسخ سایت قابل خواندن نیست."
            ) from exc

    async def _request(self, endpoint, params=None):
        return await asyncio.to_thread(
            self._request_sync,
            endpoint,
            params,
        )

    @staticmethod
    def _extract_data(result):
        if isinstance(result, dict):
            data = result.get("data", result)

            if isinstance(data, dict):
                for key in ("results", "products", "items"):
                    if isinstance(data.get(key), list):
                        return data[key]

            return data

        return result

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
            raise ValueError("شناسه محصول معتبر نیست.")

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

    async def search_products(self, query):
        query = str(query or "").strip().lower()

        if not query:
            return []

        products = await self.get_products()
        matches = []

        for item in products:
            if not isinstance(item, dict):
                continue

            name = str(
                item.get("name")
                or item.get("title")
                or ""
            ).lower()

            description = str(
                item.get("description") or ""
            ).lower()

            if query in name or query in description:
                matches.append(item)

        return matches

    async def search(self, query):
        return await self.search_products(query)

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

    async def close(self):
        # این کلاس از اتصال دائمی استفاده نمی‌کند.
        return None
