
import logging
import json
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
                params=params
            )
            response.raise_for_status()
            return response.json()

        except httpx.HTTPStatusError as exc:
            logger.error(
                "API HTTP error %s: %s",
                exc.response.status_code,
                endpoint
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

    def _pagination(self, result):
        if not isinstance(result, dict):
            return {}

        pagination = result.get("pagination") or result.get("meta")

        if isinstance(pagination, dict):
            return pagination

        data = result.get("data")

        if isinstance(data, dict):
            pagination = (
                data.get("pagination")
                or data.get("meta")
            )

            if isinstance(pagination, dict):
                return pagination

        return {}

    async def all_products(self):
        products = []
        seen_ids = set()

        for page in range(1, 101):
            result = await self.request(
                "GET",
                "products/",
                params={"page": page}
            )

            items = self.extract_list(result)

            if not items:
                break

            new_items = []

            for item in items:
                if not isinstance(item, dict):
                    continue

                product_id = item.get("id")

                if product_id is not None:
                    key = str(product_id)
                else:
                    key = json.dumps(
                        item,
                        ensure_ascii=False,
                        sort_keys=True,
                        default=str
                    )

                if key in seen_ids:
                    continue

                seen_ids.add(key)
                new_items.append(item)

            if not new_items:
                break

            products.extend(new_items)

            pagination = self._pagination(result)

            has_next = pagination.get("has_next")
            total_pages = pagination.get("total_pages")

            if has_next is False:
                break

            if total_pages is not None:
                try:
                    if page >= int(total_pages):
                        break
                except (ValueError, TypeError):
                    pass

            if has_next is None and total_pages is None:
                if len(items) < 20:
                    break

        return products

    async def categories(self):
        result = await self.request("GET", "categories/")
        return self.extract_list(result)

    async def category_products(self, category_id):
        products = await self.all_products()
        selected = []

        for product in products:
            if not isinstance(product, dict):
                continue

            main_category = product.get("main_category") or {}

            if isinstance(main_category, dict):
                product_category_id = main_category.get("id")
            else:
                product_category_id = main_category

            if str(product_category_id) == str(category_id):
                selected.append(product)

        return selected

    async def search(self, query):
        query = str(query or "").strip().lower()

        if not query:
            return []

        products = await self.all_products()

        results = []

        for product in products:
            if not isinstance(product, dict):
                continue

            name = str(
                product.get("name")
                or product.get("title")
                or ""
            ).lower()

            if query in name:
                results.append(product)

        return results

    async def product(self, product_id):
        result = await self.request(
            "GET",
            f"products/{product_id}/"
        )

        return self.extract_object(result)

    async def order(self, order_number):
        result = await self.request(
            "GET",
            "orders/",
            params={"id": order_number}
        )

        orders = self.extract_list(result)

        if isinstance(result, dict):
            order = self.extract_object(result)

            if (
                isinstance(order, dict)
                and str(order.get("id")) == str(order_number)
            ):
                orders = [order]

        order = next(
            (
                item for item in orders
                if isinstance(item, dict)
                and str(item.get("id")) == str(order_number)
            ),
            None
        )

        if not order:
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
