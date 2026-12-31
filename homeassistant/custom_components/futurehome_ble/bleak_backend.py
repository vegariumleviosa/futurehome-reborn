import asyncio
import json
import logging
from pathlib import Path

from bleak.backends.client import BaseBleakClient
from bleak.backends.service import (
    BleakGATTService,
    BleakGATTServiceCollection
)
from bleak.backends.characteristic import BleakGATTCharacteristic
from bleak.exc import BleakError

LOG = logging.getLogger(__name__)

PROPERTY_MAP = {
    0x01: "broadcast",
    0x02: "read",
    0x04: "write-without-response",
    0x08: "write",
    0x10: "notify",
    0x20: "indicate",
    0x40: "authenticated-signed-writes",
    0x80: "extended-properties"
}


class FuturehomeBleakClient(BaseBleakClient):

    def __init__(self, address_or_ble_device, **kwargs):
        super().__init__(address_or_ble_device, **kwargs)

        self._name = (
            getattr(address_or_ble_device, "name", None)
            or self.address
        )

        self._reader = None
        self._writer = None
        self._reader_task = None

        self._pending = {}
        self._notifications = {}

        self._counter = 0
        self._rpc_lock = asyncio.Lock()

        self._connected = False
        self._closing = False
        self._mtu = 23

        self._service_filter = kwargs.get("services")

    @property
    def name(self):
        return self._name

    @property
    def is_connected(self):
        return self._connected

    @property
    def mtu_size(self):
        return self._mtu

    def _mark_disconnected(self):
        was_connected = self._connected
        self._connected = False
        self._notifications.clear()

        if (
            was_connected
            and not self._closing
            and self._disconnected_callback
        ):
            self._disconnected_callback()

    async def _read_loop(self):
        try:
            while True:
                line = await self._reader.readline()

                if not line:
                    break

                packet = json.loads(line)
                event = packet.get("event")

                if event == "notification":
                    callback = self._notifications.get(
                        packet["handle"]
                    )

                    if callback:
                        try:
                            callback(
                                bytearray.fromhex(packet["value"])
                            )
                        except Exception:
                            LOG.exception("Notification callback failed")

                elif event == "disconnected":
                    self._mark_disconnected()

                else:
                    future = self._pending.get(packet.get("id"))

                    if future and not future.done():
                        future.set_result(packet)

        except asyncio.CancelledError:
            raise

        except Exception:
            LOG.exception("Futurehome RPC reader failed")

        finally:
            for future in self._pending.values():
                if not future.done():
                    future.set_exception(
                        BleakError("Futurehome RPC disconnected")
                    )

            self._mark_disconnected()

    async def _rpc(self, op, timeout=30, **kwargs):
        async with self._rpc_lock:

            if self._writer is None or self._writer.is_closing():
                raise BleakError("Futurehome RPC is not connected")

            self._counter += 1
            request_id = self._counter

            future = asyncio.get_running_loop().create_future()
            self._pending[request_id] = future

            packet = {
                "id": request_id,
                "op": op,
                **kwargs
            }

            try:
                self._writer.write(
                    (json.dumps(packet) + "\n").encode()
                )

                await self._writer.drain()

                response = await asyncio.wait_for(
                    future, timeout=timeout
                )

                if not response.get("ok"):
                    raise BleakError(
                        response.get("error", "Futurehome RPC error")
                    )

                return response.get("result")

            except (TimeoutError, asyncio.CancelledError):
                self._writer.close()
                raise

            finally:
                self._pending.pop(request_id, None)

    async def connect(self, pair=False, **kwargs):

        if pair:
            raise BleakError("Pairing is not implemented")

        if self._connected:
            return

        self._closing = False

        token = await asyncio.to_thread(
            Path("/config/.futurehome_ble_token").read_text
        )

        try:
            self._reader, self._writer = await asyncio.open_connection(
                "127.0.0.1", 8767,
                limit=1048576
            )

            self._reader_task = asyncio.create_task(
                self._read_loop()
            )

            await self._rpc(
                "auth",
                token=token.strip()
            )

            result = await self._rpc(
                "connect",
                address=self.address,
                timeout=60
            )

            self._connected = result["connected"]
            self._mtu = result.get("mtu", 23)

            filters = (
                [str(value).lower() for value in self._service_filter]
                if self._service_filter else None
            )

            remote_services = await self._rpc(
                "discover",
                filter=filters,
                timeout=180
            )

            self.services = BleakGATTServiceCollection()

            for remote in remote_services:

                raw_handle = remote["handle"]
                service_handle = raw_handle >> 16 or raw_handle

                service = BleakGATTService(
                    remote,
                    service_handle,
                    remote["uuid"]
                )

                self.services.add_service(service)

                for remote_char in remote["characteristics"]:

                    properties = [
                        name for bit, name in PROPERTY_MAP.items()
                        if remote_char["properties"] & bit
                    ]

                    characteristic = BleakGATTCharacteristic(
                        remote_char,
                        remote_char["handle"],
                        remote_char["uuid"],
                        properties,
                        lambda: max(20, self._mtu - 3),
                        service
                    )

                    self.services.add_characteristic(characteristic)

            status = await self._rpc("status")
            self._mtu = status.get("mtu", 23)

            if not self._connected:
                raise BleakError("Disconnected during discovery")

        except BaseException:
            await self.disconnect()
            raise

    async def disconnect(self):
        self._closing = True

        if self._connected:
            try:
                await self._rpc("disconnect")
            except Exception:
                LOG.warning("RPC disconnect failed")

        self._connected = False
        self._notifications.clear()

        if self._writer is not None:
            self._writer.close()

            try:
                await self._writer.wait_closed()
            except Exception:
                pass

        if self._reader_task is not None:
            self._reader_task.cancel()

            try:
                await self._reader_task
            except asyncio.CancelledError:
                pass

        self._reader = None
        self._writer = None
        self._reader_task = None

    async def read_gatt_char(self, characteristic,
                             use_cached=False, **kwargs):
        value = await self._rpc(
            "read",
            handle=characteristic.handle
        )

        return bytearray.fromhex(value)

    async def write_gatt_char(self, characteristic, data, response):
        if not response:
            raise BleakError(
                "Write without response is not implemented"
            )

        await self._rpc(
            "write",
            handle=characteristic.handle,
            value=bytes(data).hex()
        )

    async def start_notify(self, characteristic, callback, **kwargs):
        if "notify" not in characteristic.properties:
            raise BleakError("Only notifications are implemented")

        self._notifications[characteristic.handle] = callback

        try:
            await self._rpc(
                "notify",
                handle=characteristic.handle,
                enable=True
            )
        except Exception:
            self._notifications.pop(characteristic.handle, None)
            raise

    async def stop_notify(self, characteristic):
        try:
            await self._rpc(
                "notify",
                handle=characteristic.handle,
                enable=False
            )
        finally:
            self._notifications.pop(characteristic.handle, None)

    async def read_gatt_descriptor(self, descriptor,
                                   use_cached=False, **kwargs):
        raise BleakError("Descriptor reading not implemented")

    async def write_gatt_descriptor(self, descriptor, data):
        raise BleakError("Descriptor writing not implemented")

    async def pair(self, *args, **kwargs):
        raise BleakError("Pairing not implemented")

    async def unpair(self):
        raise BleakError("Unpairing not implemented")
