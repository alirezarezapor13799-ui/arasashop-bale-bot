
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
        try:
            response = await self.client.get(
                endpoint,
                params=params
            )
            response.raise_for_status()
            return response.json()
        except httpx.HTTPStatusError as e:
            logger.error(
                "API HTTP error %s: %s",
                e.response.status_code,
                e.response.text[:500]
            )
            raise
        except Exception:
            logger.exception("API request failed")
            raise

    def extract_data(self, response):
        if isinstance(response, dict):
            if "data" in response:
                return response["data"]
            if "results" in response:
                return response["results"]
        return response

    async def categories(self):
        data = await self.get("categories/")
        return self.extract_data(data)

    async def category_products(self, category_id):
        data = await self.get(
            "products/",
            {"category": category_id}
        )
        return self.extract_data(data)

    async def search(self, query):
        data = await self.get(
            "products/",
            {"search": query}
        )
        return self.extract_data(data)

    async def product(self, product_id):
        data = await self.get(f"products/{product_id}/")
        return self.extract_data(data)

    async def order(self, number):
        data = await self.get(
            "orders/",
            {"id": number}
        )
        results = self.extract_data(data)

        if isinstance(results, dict):
            results = results.get("results", [])

        if not isinstance(results, list):
            return None

        for item in results:
            if str(item.get("id")) == str(number):
                return item

        return None

    async def close(self):
        await self.client.aclose()
