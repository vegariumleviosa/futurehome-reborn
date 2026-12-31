import asyncio
import hmac
import json
import os
import signal
import socket
import time
import uuid
import logging
from pathlib import Path

from bgapi import BGAPI, BGAPIError

logging.basicConfig(level=logging.INFO)
LOG = logging.getLogger("futurehome-ble-v2")


def mac(raw):
    return ":".join(f"{x:02X}" for x in raw[::-1])


def format_uuid(raw):
    if len(raw) == 16:
        return str(uuid.UUID(bytes=raw[::-1]))

    return (
        f"{int.from_bytes(raw, 'little'):08x}"
        "-0000-1000-8000-00805f9b34fb"
    )


class Bridge:

    def __init__(self):
        self.api = BGAPI(self.on_event)
        self.events = asyncio.Queue(maxsize=256)
        self.lock = asyncio.Lock()
        self.udp = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)

        self.source = None
        self.connection = None
        self.owner = None
        self.scanning = False
        self.seen = {}
        self.mtu = 23

    def send(self, writer, packet):
        if writer is not None and not writer.is_closing():
            if writer.transport.get_write_buffer_size() > 262144:
                writer.close()
                return

            writer.write(
                (json.dumps(packet) + "\n").encode()
            )

    def clear_events(self):
        while not self.events.empty():
            self.events.get_nowait()

    def on_event(self, cls, cmd, data):

        # BLE advertisements
        if (cls, cmd) == (3, 0) and len(data) >= 11:

            address = mac(data[2:8])
            packet_type = data[1]
            length = data[10]

            if len(data) < 11 + length:
                return

            if packet_type & 7 in (0, 1):
                if len(self.seen) >= 1024:
                    self.seen.pop(next(iter(self.seen)))

                self.seen[address] = (
                    data[8],
                    time.monotonic()
                )

            packet = {
                "source": self.source,
                "address": address,
                "address_type": data[8],
                "packet_type": packet_type,
                "rssi": int.from_bytes(
                    data[:1], "little", signed=True
                ),
                "data": data[11:11 + length].hex()
            }

            if self.source:
                self.udp.sendto(
                    json.dumps(packet).encode(),
                    ("127.0.0.1", 8766)
                )

            return

        # MTU update
        if (cls, cmd) == (9, 0) and len(data) >= 3:
            self.mtu = int.from_bytes(data[1:3], "little")

        # Notifications
        if (cls, cmd) == (9, 4) and len(data) >= 7:
            if data[3] == 0x1B:
                self.send(self.owner, {
                    "event": "notification",
                    "handle": int.from_bytes(data[1:3], "little"),
                    "value": data[7:7 + data[6]].hex()
                })
                return

        # Disconnect
        if (cls, cmd) == (8, 1):
            if len(data) >= 3 and data[2] == self.connection:
                self.connection = None
                self.send(self.owner, {
                    "event": "disconnected",
                    "reason": int.from_bytes(data[:2], "little")
                })

                asyncio.create_task(self.recover_scan())

        if not self.events.full():
            self.events.put_nowait((cls, cmd, data))

    async def initialize(self):
        await self.api.start()

        await self.api.command(3, 3, check=False)
        await self.api.command(1, 0)

        address = await self.api.command(
            1, 3, check=False
        )

        self.source = mac(address)

        await self.start_scan()

        LOG.info("Bluetooth adapter: %s", self.source)

    async def start_scan(self):
        if self.scanning:
            return

        await self.api.command(3, 0x1C, bytes([0]))
        await self.api.command(3, 0x17, bytes([1, 0]))
        await self.api.command(3, 0x18, bytes([1, 2]))

        self.scanning = True
        LOG.info("BLE scanning started")

    async def stop_scan(self):
        if self.scanning:
            await self.api.command(3, 3)
            self.scanning = False

    async def recover_scan(self):
        async with self.lock:
            if self.connection is None:
                self.owner = None
                try:
                    await self.start_scan()
                except Exception:
                    LOG.exception("Could not restart scanner")

    async def connect(self, address, writer):
        address = address.upper()

        if self.owner is not None:
            raise RuntimeError("Bluetooth connection slot occupied")

        deadline = time.monotonic() + 15

        while time.monotonic() < deadline:
            found = self.seen.get(address)

            if found and time.monotonic() - found[1] < 30:
                break

            await asyncio.sleep(0.2)

        else:
            raise RuntimeError(
                "Device not recently observed as connectable"
            )

        self.owner = writer

        try:
            await self.stop_scan()
            self.clear_events()

            payload = (
                bytes.fromhex(address.replace(":", ""))[::-1]
                + bytes([found[0], 1])
            )

            result = await self.api.command(3, 0x1A, payload)
            self.connection = result[2]
            self.mtu = 23

            async with asyncio.timeout(25):
                while True:
                    cls, cmd, data = await self.events.get()

                    if (cls, cmd) == (8, 0):
                        if data[8] == self.connection:
                            LOG.info("Connected to %s", address)
                            return {
                                "connected": True,
                                "mtu": self.mtu
                            }

                    if (cls, cmd) == (8, 1):
                        raise RuntimeError("Connection closed")

        except BaseException:
            await self.disconnect()
            raise

    async def disconnect(self, resume=True):
        handle = self.connection

        if handle is not None:
            try:
                self.clear_events()

                await self.api.command(
                    8, 4, bytes([handle])
                )

                async with asyncio.timeout(4):
                    while self.connection is not None:
                        await self.events.get()

            except BGAPIError as exc:
                if exc.code != 0x0101:
                    LOG.warning("Disconnect error: %s", exc)

            except TimeoutError:
                LOG.warning("Disconnect event timeout")

        self.connection = None
        self.owner = None
        self.clear_events()

        if resume:
            await self.start_scan()

        return True

    async def procedure(self, cmd, payload):
        if self.connection is None:
            raise RuntimeError("Not connected")

        handle = self.connection

        self.clear_events()

        await self.api.command(
            9, cmd, bytes([handle]) + payload
        )

        result = []

        async with asyncio.timeout(15):
            while True:
                cls, event, data = await self.events.get()

                if (cls, event) == (8, 1):
                    raise RuntimeError("Bluetooth disconnected")

                if cls != 9 or not data or data[0] != handle:
                    continue

                if event == 6:
                    code = int.from_bytes(data[1:3], "little")

                    if code:
                        raise BGAPIError(code)

                    return result

                result.append((event, data))

    async def discover(self, filters=None):
        services = []

        for event, data in await self.procedure(1, b""):
            if event != 1 or len(data) < 6:
                continue

            service = {
                "handle": int.from_bytes(data[1:5], "little"),
                "uuid": format_uuid(data[6:6 + data[5]]),
                "characteristics": []
            }

            if filters and service["uuid"] not in filters:
                continue

            services.append(service)

        for service in services:
            raw = service["handle"].to_bytes(4, "little")

            for event, data in await self.procedure(3, raw):
                if event != 2 or len(data) < 5:
                    continue

                characteristic = {
                    "handle": int.from_bytes(data[1:3], "little"),
                    "properties": data[3],
                    "uuid": format_uuid(data[5:5 + data[4]])
                }

                service["characteristics"].append(characteristic)

        return services

    async def read(self, handle):
        chunks = {}

        for event, data in await self.procedure(
            7, handle.to_bytes(2, "little")
        ):
            if event != 4 or len(data) < 7:
                continue

            if int.from_bytes(data[1:3], "little") != handle:
                continue

            offset = int.from_bytes(data[4:6], "little")
            chunks[offset] = data[7:7 + data[6]]

        return b"".join(
            chunks[k] for k in sorted(chunks)
        ).hex()

    async def write(self, handle, value):
        value = bytes.fromhex(value)

        if len(value) > 240:
            raise ValueError("Write too large")

        await self.procedure(
            9,
            handle.to_bytes(2, "little")
            + bytes([len(value)])
            + value
        )

        return True

    async def notify(self, handle, enable):
        await self.procedure(
            5,
            handle.to_bytes(2, "little")
            + bytes([int(enable)])
        )

        return True

    async def rpc(self, request, writer):
        op = request["op"]

        async with self.lock:

            if op == "status":
                return {
                    "source": self.source,
                    "scanning": self.scanning,
                    "connected": self.connection is not None,
                    "mtu": self.mtu
                }

            if op == "connect":
                return await self.connect(
                    request["address"], writer
                )

            if self.owner is not writer:
                raise PermissionError("No owned Bluetooth connection")

            if op == "disconnect":
                return await self.disconnect()

            if op == "discover":
                return await self.discover(
                    request.get("filter")
                )

            if op == "read":
                return await self.read(int(request["handle"]))

            if op == "write":
                return await self.write(
                    int(request["handle"]),
                    request["value"]
                )

            if op == "notify":
                return await self.notify(
                    int(request["handle"]),
                    bool(request["enable"])
                )

            raise ValueError("Unsupported operation")

    async def client(self, reader, writer):
        authenticated = False

        try:
            async with asyncio.timeout(5):
                line = await reader.readline()

            request = json.loads(line)

            authenticated = (
                bool(TOKEN)
                and request.get("op") == "auth"
                and hmac.compare_digest(
                    str(request.get("token", "")),
                    TOKEN
                )
            )

            self.send(writer, {
                "id": request.get("id"),
                "ok": authenticated
            })

            if not authenticated:
                return

            while not reader.at_eof():
                line = await reader.readline()

                if not line:
                    break

                request = json.loads(line)

                try:
                    result = await self.rpc(request, writer)

                    response = {
                        "id": request.get("id"),
                        "ok": True,
                        "result": result
                    }

                except Exception as exc:

                    if isinstance(exc, TimeoutError):
                        async with self.lock:
                            if self.owner is writer:
                                await self.disconnect()

                    response = {
                        "id": request.get("id"),
                        "ok": False,
                        "error": str(exc) or type(exc).__name__
                    }

                self.send(writer, response)
                await writer.drain()

        except Exception:
            if authenticated:
                LOG.exception("RPC connection error")

        finally:
            async with self.lock:
                if self.owner is writer:
                    await self.disconnect()

            writer.close()

    async def shutdown(self):
        async with self.lock:
            await self.disconnect(resume=False)
            await self.stop_scan()
            await self.api.close()
            self.udp.close()


async def main():
    bridge = Bridge()
    await bridge.initialize()

    server = await asyncio.start_server(
        bridge.client,
        "127.0.0.1",
        8767,
        limit=65536
    )

    LOG.info("Authenticated RPC server on 127.0.0.1:8767")

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()

    for sig in (signal.SIGTERM, signal.SIGINT):
        loop.add_signal_handler(sig, stop.set)

    async with server:
        try:
            await stop.wait()
        finally:
            await bridge.shutdown()


TOKEN = ""


if __name__ == "__main__":
    credential_dir = os.environ.get("CREDENTIALS_DIRECTORY", "/opt/futurehome-ble")
    TOKEN = (Path(credential_dir) / "rpc_token").read_text().strip()
    if len(TOKEN) < 32:
        raise RuntimeError("RPC token outside expected length")
    asyncio.run(main())
