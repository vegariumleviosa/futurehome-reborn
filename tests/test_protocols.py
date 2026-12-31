"""Offline tests; hardware and third-party HA API behavior are not simulated."""
import ast
import asyncio
import importlib.util
import os
from pathlib import Path
import queue
import sys
import types
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
# Import without opening a UART or requiring pyserial on the CI runner.
sys.modules.setdefault("serial", types.ModuleType("serial"))


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, ROOT / path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


zigbee = load("reborn_zigbee", "zigbee/bridge.py")
sys.modules["bridge"] = zigbee
pair = load("reborn_pair", "zigbee/pair.py")
bgapi = load("reborn_bgapi", "bluetooth/bgapi.py")


class ZigbeeTests(unittest.TestCase):
    def setUp(self):
        zigbee.WEATHER_ID = 17
        zigbee.BUTTON_ID = 23
        zigbee.last_button = None
        zigbee.button_queue = queue.Queue()

    def report(self, device, cluster, attr, typ, data, sequence=42):
        return pair.encode(0x85, 0x0A, bytes([device, 1]) + cluster.to_bytes(2, "big")
                           + bytes([sequence]) + attr.to_bytes(2, "little")
                           + bytes([typ]) + data)

    def test_frame_checksums_and_fragmentation(self):
        frame = self.report(23, 0x12, 0x55, 0x21, b"\x01\x00")
        self.assertEqual(sum(frame) % 256, 0)
        buffer = bytearray(b"\x00\xff" + frame[:5])
        self.assertEqual(list(zigbee.extract_frames(buffer)), [])
        buffer.extend(frame[5:])
        self.assertEqual(list(zigbee.extract_frames(buffer)), [frame])
        self.assertFalse(buffer)

    def test_checksum_error_resynchronizes(self):
        frame = pair.encode(0x41, 4, b"\x00")
        invalid = bytes([0xaa, 0, 0x51, 4, 0])
        self.assertEqual(list(zigbee.extract_frames(bytearray(invalid + frame))), [frame])

    def test_temperature_signed(self):
        frame = self.report(17, 0x402, 0, 0x29, (-345).to_bytes(2, "little", signed=True))
        self.assertEqual(zigbee.decode(frame), {"temperature": -3.45})

    def test_humidity_pressure(self):
        self.assertEqual(zigbee.decode(self.report(17, 0x405, 0, 0x21, (4200).to_bytes(2, "little"))), {"humidity": 42.0})
        self.assertEqual(zigbee.decode(self.report(17, 0x403, 0, 0x29, (975).to_bytes(2, "little"))), {"pressure": 975})

    def test_model_and_battery(self):
        model = b"lumi.weather"
        frame = self.report(17, 0, 5, 0x42, bytes([len(model)]) + model)
        self.assertEqual(zigbee.decode(frame), {"model": "lumi.weather"})
        battery = bytes([1, 0x21]) + (3000).to_bytes(2, "little")
        self.assertEqual(zigbee.decode(self.report(17, 0, 0xff01, 0x42, bytes([len(battery)]) + battery)), {"battery_voltage": 3.0})

    def test_other_sensor_is_ignored(self):
        self.assertEqual(zigbee.decode(self.report(18, 0x402, 0, 0x29, b"\x00\x00")), {})
        zigbee.WEATHER_ID = None
        self.assertEqual(zigbee.decode(self.report(17, 0x402, 0, 0x29, b"\x00\x00")), {})

    def test_button_gestures(self):
        for value, action in ((0, "hold"), (1, "single"), (2, "double")):
            frame = self.report(23, 0x12, 0x55, 0x21, value.to_bytes(2, "little"), sequence=50 + value)
            zigbee.handle_aqara_button(frame)
            self.assertEqual(zigbee.button_queue.get_nowait()["action"], action)
            zigbee.handle_aqara_button(frame)
            self.assertTrue(zigbee.button_queue.empty(), "duplicate should be ignored")

    def test_invalid_unconfigured_button(self):
        for device, data in ((22, b"\x01\x00"), (23, b"\xff\x00")):
            zigbee.handle_aqara_button(self.report(device, 0x12, 0x55, 0x21, data))
        zigbee.BUTTON_ID = None
        zigbee.handle_aqara_button(self.report(23, 0x12, 0x55, 0x21, b"\x01\x00"))
        self.assertTrue(zigbee.button_queue.empty())

    def test_configured_id_validation(self):
        with patch.dict(os.environ, {"TEST_SLOT": "23"}):
            self.assertEqual(zigbee.configured_id("TEST_SLOT"), 23)
        with patch.dict(os.environ, {"TEST_SLOT": "256"}):
            with self.assertRaises(ValueError):
                zigbee.configured_id("TEST_SLOT")

    def test_commissioning_against_synthetic_responses(self):
        slot = 23
        model = b"lumi.remote.b1acn02"
        replies = [
            pair.encode(0x45, 0, bytes([slot, 1, 0, 0, 0x2a, 0, 5, 0, 0, 0x42, len(model)]) + model),
            pair.encode(0x42, 3, bytes([slot, 0])),
            pair.encode(0x4d, 2, bytes([slot, 1, 0xfc, 0xc0, 0x2b]) + bytes.fromhex("11 5f 00 09 00 00 20 01")),
            pair.encode(0x4d, 0, bytes([slot, 1, 0xfc, 0xc0, 0x2c]) + bytes.fromhex("11 5f 00 09 00 00 20 01")),
        ]
        class MockRadio:
            def exchange(self, command, check, timeout):
                reply = replies.pop(0)
                if not check(reply):
                    raise AssertionError("Response predicate failed")
                return reply
        pair.configure_button(MockRadio(), slot)
        self.assertFalse(replies)


class BleTests(unittest.TestCase):
    def test_bgapi_fragmented_event(self):
        captured = []
        api = bgapi.BGAPI(lambda *args: captured.append(args))
        class FakeUart:
            def __init__(self):
                self.chunks = iter([b"\xa0\x02", b"\x03\x00\x12\x34"])
                self.in_waiting = 4
            def read(self, _):
                return next(self.chunks)
        api.uart = FakeUart()
        api._serial_ready()
        self.assertFalse(captured)
        api._serial_ready()
        self.assertEqual(captured, [(3, 0, b"\x12\x34")])

    def test_advertisement_parser_isolated(self):
        # Extract pure functions only: this is not an integration-load test.
        src = ROOT / "homeassistant/custom_components/futurehome_ble/__init__.py"
        tree = ast.parse(src.read_text())
        import uuid
        funcs = [n for n in tree.body if isinstance(n, ast.FunctionDef)
                 and n.name in ("decode_uuid", "parse_advertisement")]
        module = ast.Module(body=funcs, type_ignores=[])
        scope = {"uuid": uuid}
        exec(compile(module, str(src), "exec"), scope)
        raw = bytes.fromhex("040954657303030f1805ff3412aabb020af6")
        name, uuids, _, manuf, power = scope["parse_advertisement"](raw)
        self.assertEqual(name, "Tes")
        self.assertEqual(uuids, ["0000180f-0000-1000-8000-00805f9b34fb"])
        self.assertEqual(manuf[0x1234], b"\xaa\xbb")
        self.assertEqual(power, -10)


if __name__ == "__main__":
    unittest.main()
