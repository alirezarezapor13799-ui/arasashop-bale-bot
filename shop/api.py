
import httpx
import asyncio
import logging

BASE_URL = "https://arasashop.ir/api/v4/"
logger = logging.getLogger(__name__)

class ShopAPI:
    def __init__(self, token):
        self.client = httpx.AsyncClient(
            base_url=BASE_URL,
            headers={"Authorization": f"Api-Key {token}"},
            timeout=20
        )

    async def get(self, endpoint, params=None):
        response = await self.client.get(endpoint, params=params)
        response.raise_for_status()
        return response.json()

    async def categories(self):
        data = await self.get("categories/")
        return data.get("results", data) if isinstance(data, dict) else data

    async def category_products(self, category_id):
        data = await self.get(
            "products/",
            {"category": category_id}
        )
        return data.get("results", data) if isinstance(data, dict) else data

    async def search(self, query):
        data = await self.get("products/", {"search": query})
        return data.get("results", data) if isinstance(data, dict) else data

    async def product(self, product_id):
        return await self.get(f"products/{product_id}/")

    async def order(self, number):
        data = await self.get("orders/", {"id": number})
        results = data.get("results", []) if isinstance(data, dict) else data
        for item in results:
            if str(item.get("id")) == str(number):
                return item
        return None

    async def close(self):
        await self.client.aclose()
