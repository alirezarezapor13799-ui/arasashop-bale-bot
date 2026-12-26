
import httpx
import logging

BASE_URL = "https://arasashop.ir/api/v4/"
logger = logging.getLogger(__name__)


class ShopAPI:
    def __init__(self, token):
        self.client = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": f"Api-Key {token}"},
            timeout=30
        )

    async def get(self, endpoint, params=None):
        response = await self.client.get(endpoint, params=params)
        response.raise_for_status()
        return response.json()

    def extract_data(self, response):
        if isinstance(response, dict):
            return response.get("data", response.get("results", response))
        return response

    async def categories(self):
        return self.extract_data(await self.get("categories/"))

    async def all_products(self):
        all_items = []
        page = 1
        total_pages = 1

        while page <= total_pages:
            response = await self.get(
                "products/",
                {"page": page}
            )

            items = self.extract_data(response)
            if isinstance(items, list):
                all_items.extend(items)

            if isinstance(response, dict):
                pagination = response.get("pagination", {})
                total_pages = int(pagination.get("total_pages", 1) or 1)

            page += 1

        return all_items

    async def category_products(self, category_id):
        items = await self.all_products()
        return [
            item for item in items
            if str((item.get("main_category") or {}).get("id"))
            == str(category_id)
        ]

    async def search(self, query):
        return self.extract_data(
            await self.get("products/", {"search": query})
        )

    async def product(self, product_id):
        return self.extract_data(
            await self.get(f"products/{product_id}/")
        )

    async def order(self, number):
        data = self.extract_data(
            await self.get("orders/", {"id": number})
        )

        if isinstance(data, dict):
            data = data.get("results", [])

        if not isinstance(data, list):
            return None

        for item in data:
            if str(item.get("id")) == str(number):
                return item

        return None

    async def close(self):
        await self.client.aclose()
