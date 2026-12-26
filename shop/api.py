
import logging
import httpx

BASE_URL = "https://arasashop.ir/api/v4/"
logger = logging.getLogger(__name__)


class ShopAPI:

    def __init__(self, token):
        self.client = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={
                "Authorization": f"Api-Key {token}",
                "Accept": "application/json",
                "Content-Type": "application/json",
            },
            timeout=30.0,
        )

    async def request(self, method, endpoint, params=None):
        try:
            response = await self.client.request(
                method,
                endpoint.lstrip("/"),
                params=params,
            )
            response.raise_for_status()
            return response.json()

        except httpx.HTTPStatusError as exc:
            logger.error(
                "API HTTP error %s: %s",
                exc.response.status_code,
                endpoint,
            )
            raise

        except Exception:
            logger.exception("API request failed: %s", endpoint)
            raise

    def extract_list(self, result):
        if isinstance(result, list):
            return result

        if isinstance(result, dict):
            for key in ("data", "results", "items"):
                value = result.get(key)

                if isinstance(value, list):
                    return value

                if isinstance(value, dict):
                    nested = self.extract_list(value)
                    if nested:
                        return nested

        return []

    def extract_object(self, result):
        if isinstance(result, dict):
            for key in ("data", "result", "product", "order"):
                value = result.get(key)

                if isinstance(value, dict):
                    return value

        return result

    async def all_products(self):
        products = []
        page = 1

        while True:
            result = await self.request(
                "GET",
                "products/",
                params={"page": page},
            )

            items = self.extract_list(result)
            products.extend(items)

            pagination = (
                result.get("pagination", {})
                if isinstance(result, dict)
                else {}
            )

            if not pagination and isinstance(result, dict):
                data = result.get("data", {})
                if isinstance(data, dict):
                    pagination = data.get("pagination", {})

            if pagination:
                has_next = pagination.get("has_next")

                if has_next is False:
                    break

                total_pages = pagination.get("total_pages")

                if total_pages and page >= int(total_pages):
                    break

                if has_next is None and not items:
                    break

            elif not items:
                break

            page += 1

            if page > 100:
                break

        return products

    async def categories(self):
        result = await self.request("GET", "categories/")
        return self.extract_list(result)

    async def category_products(self, category_id):
        products = await self.all_products()

        return [
            product
            for product in products
            if isinstance(product.get("main_category"), dict)
            and str(product["main_category"].get("id"))
            == str(category_id)
        ]

    async def search(self, query):
        products = await self.all_products()
        query = str(query).strip().lower()

        return [
            product
            for product in products
            if query in str(product.get("name", "")).lower()
        ]

    async def product(self, product_id):
        result = await self.request(
            "GET",
            f"products/{product_id}/",
        )

        return self.extract_object(result)

    async def order(self, order_number):
        result = await self.request(
            "GET",
            "orders/",
            params={"id": order_number},
        )

        data = self.extract_list(result)

        if isinstance(result, dict):
            order = self.extract_object(result)

            if isinstance(order, dict) and order.get("id") is not None:
                if str(order.get("id")) == str(order_number):
                    data = [order]

        order = next(
            (
                item for item in data
                if str(item.get("id")) == str(order_number)
            ),
            None,
        )

        if not isinstance(order, dict):
            return None

        tracking_fields = (
            "tracking_code",
            "tracking_number",
            "post_tracking_code",
            "shipment_tracking_code",
            "shipping_tracking_code",
            "tracking",
        )

        for field in tracking_fields:
            if order.get(field):
                order["tracking_code"] = order[field]
                break

        return order

    async def close(self):
        await self.client.aclose()
