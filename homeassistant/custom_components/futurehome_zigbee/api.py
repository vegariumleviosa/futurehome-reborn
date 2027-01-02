from pathlib import Path

import aiohttp

from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .const import TOKEN_FILE, URL


class Api:
    def __init__(self, hass, token):
        self.session = async_get_clientsession(hass)
        self.headers = {"Authorization": f"Bearer {token}"}

    @classmethod
    async def create(cls, hass):
        path = Path(hass.config.path(TOKEN_FILE))
        token = (await hass.async_add_executor_job(path.read_text)).strip()
        if len(token) < 32:
            raise ValueError("Invalid management token")
        return cls(hass, token)

    async def status(self):
        async with self.session.get(f"{URL}/status", headers=self.headers,
                                    timeout=aiohttp.ClientTimeout(total=5)) as resp:
            resp.raise_for_status()
            data = await resp.json()
        if data.get("api_version") != 2 or not isinstance(data.get("devices"), dict):
            raise ValueError("Incompatible Zigbee bridge")
        return data

    async def pair(self, action):
        async with self.session.post(f"{URL}/pair/{action}", headers=self.headers,
                                     timeout=aiohttp.ClientTimeout(total=5)) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def lock_action(self, action):
        import asyncio
        async with self.session.post(f"{URL}/danalock/{action}", headers=self.headers,
                                     timeout=aiohttp.ClientTimeout(total=5)) as resp:
            resp.raise_for_status()
            receipt = await resp.json()
        job_id = receipt.get("id")
        if not job_id:
            raise ValueError("Lock request rejected")
        # Never resend the motor request, even if the response or verification times out.
        async with asyncio.timeout(35):
            while True:
                data = await self.status()
                job = (data.get("danalock") or {}).get("command") or {}
                if job.get("id") == job_id:
                    if job.get("status") == "confirmed":
                        return
                    if job.get("status") == "failed":
                        raise ValueError(job.get("error", "Lock action not confirmed"))
                elif job:
                    raise ValueError("Lock command superseded; check the physical lock")
                await asyncio.sleep(1)
