from pathlib import Path
import aiohttp
from homeassistant.helpers.aiohttp_client import async_get_clientsession

class Api:
    def __init__(self, session, token):
        self.session = session
        self.headers = {"Authorization": "Bearer " + token}

    @classmethod
    async def create(cls, hass):
        path = Path(hass.config.path(".futurehome_system_token"))
        token = await hass.async_add_executor_job(path.read_text)
        return cls(async_get_clientsession(hass), token.strip())

    async def request(self, method, path):
        async with self.session.request(method, "http://127.0.0.1:8769" + path,
                                        headers=self.headers, timeout=aiohttp.ClientTimeout(total=15)) as response:
            data = await response.json()
            if response.status >= 400:
                raise ValueError(data.get("error", "Bridge request failed"))
            return data
