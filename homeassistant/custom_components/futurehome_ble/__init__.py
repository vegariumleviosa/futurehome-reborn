import asyncio
import json
import logging
import re
import time
import uuid

from habluetooth import BaseHaRemoteScanner, HaBluetoothConnector, BluetoothScanningMode
from .bleak_backend import FuturehomeBleakClient
from homeassistant.components.bluetooth import async_register_scanner

DOMAIN = "futurehome_ble"
PORT = 8766

_LOGGER = logging.getLogger(__name__)


def decode_uuid(raw):
    if len(raw) == 16:
        return str(uuid.UUID(bytes=raw[::-1]))

    value = int.from_bytes(raw, "little")
    return f"{value:08x}-0000-1000-8000-00805f9b34fb"


def parse_advertisement(raw):
    local_name = None
    service_uuids = []
    service_data = {}
    manufacturer_data = {}
    tx_power = None

    i = 0

    while i < len(raw):
        length = raw[i]

        if length == 0:
            break

        if i + length + 1 > len(raw):
            break

        ad_type = raw[i + 1]
        data = raw[i + 2:i + length + 1]

        if ad_type in (0x08, 0x09):
            local_name = data.decode("utf-8", errors="replace")

        elif ad_type in (0x02, 0x03, 0x04, 0x05, 0x06, 0x07):
            width = {
                0x02: 2,
                0x03: 2,
                0x04: 4,
                0x05: 4,
                0x06: 16,
                0x07: 16
            }[ad_type]

            for j in range(0, len(data) - width + 1, width):
                service_uuids.append(
                    decode_uuid(data[j:j + width])
                )

        elif ad_type in (0x16, 0x20, 0x21):
            width = {0x16: 2, 0x20: 4, 0x21: 16}[ad_type]

            if len(data) >= width:
                service_data[decode_uuid(data[:width])] = data[width:]

        elif ad_type == 0xFF and len(data) >= 2:
            company = int.from_bytes(data[:2], "little")
            manufacturer_data[company] = data[2:]

        elif ad_type == 0x0A and len(data) == 1:
            tx_power = int.from_bytes(data, "little", signed=True)

        i += length + 1

    return (
        local_name,
        service_uuids,
        service_data,
        manufacturer_data,
        tx_power
    )


class FuturehomeScanner(BaseHaRemoteScanner):
    last_packet = 0.0

    def receive_packet(self, packet):
        self.last_packet = time.monotonic()
        raw = bytes.fromhex(packet["data"])

        (
            name,
            uuids,
            services,
            manufacturer,
            tx_power
        ) = parse_advertisement(raw)

        self._async_on_advertisement(
            address=packet["address"],
            rssi=int(packet["rssi"]),
            local_name=name,
            service_uuids=uuids,
            service_data=services,
            manufacturer_data=manufacturer,
            tx_power=tx_power,
            details={"source": packet["source"]},
            advertisement_monotonic_time=time.monotonic()
        )


class BLEProtocol(asyncio.DatagramProtocol):

    def __init__(self, scanner, source):
        self.scanner = scanner
        self.source = source
        self.packets = 0

    def datagram_received(self, data, addr):
        try:
            packet = json.loads(data)

            if packet.get("source") != self.source:
                return

            if not re.fullmatch(
                r"(?:[0-9A-Fa-f]{2}:){5}[0-9A-Fa-f]{2}",
                packet["address"]
            ):
                return

            self.scanner.receive_packet(packet)
            self.packets += 1

            if self.packets == 1:
                _LOGGER.warning(
                    "Futurehome BLE: First advertisement received"
                )

        except (ValueError, KeyError, TypeError):
            _LOGGER.debug("Invalid Futurehome BLE packet")


async def async_setup_entry(hass, entry):
    source = entry.data["source"]
    scanner = FuturehomeScanner(
        source=source,
        adapter="Futurehome BLE",
        connector=HaBluetoothConnector(
            client=FuturehomeBleakClient,
            source=source,
            can_connect=lambda: time.monotonic() - scanner.last_packet < 30
        ),
        connectable=True
    )

    try:
        scanner.requested_mode = BluetoothScanningMode.PASSIVE
        scanner.current_mode = BluetoothScanningMode.PASSIVE
    except (AttributeError, TypeError):
        _LOGGER.debug("Unable to set scanner mode")

    unregister = async_register_scanner(
        hass,
        scanner,
        connection_slots=1,
        source_domain=DOMAIN,
        source_config_entry_id=entry.entry_id
    )

    try:
        stop_scanner = scanner.async_setup()
    except Exception:
        unregister()
        raise

    try:
        transport, protocol = await asyncio.get_running_loop().create_datagram_endpoint(
            lambda: BLEProtocol(scanner, source),
            local_addr=("127.0.0.1", PORT)
        )
    except Exception:
        stop_scanner()
        unregister()
        raise

    def cleanup():
        transport.close()
        stop_scanner()
        unregister()

    entry.runtime_data = cleanup

    _LOGGER.warning(
        "Futurehome BLE connected on UDP port %s",
        PORT
    )

    return True


async def async_unload_entry(hass, entry):
    entry.runtime_data()
    return True
