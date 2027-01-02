"""Hardware-free unit and loopback API tests."""
import importlib.util
import json
from pathlib import Path
import queue
import sys
import tempfile
import threading
import types
import unittest
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

sys.modules.setdefault("serial", types.ModuleType("serial"))
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "zigbee"))
spec = importlib.util.spec_from_file_location("bridge", ROOT / "zigbee/bridge.py")
bridge = importlib.util.module_from_spec(spec)
spec.loader.exec_module(bridge)


def frame(kind, command, payload):
    prefix = bytes([0xaa, len(payload), kind, command]) + payload
    return prefix + bytes([-sum(prefix) & 255])


def report(slot, cluster, attr, datatype, data, seq=1):
    payload = bytes([slot, 1]) + cluster.to_bytes(2, "big") + bytes([seq]) + attr.to_bytes(2, "little") + bytes([datatype]) + data
    return frame(0x85, 0x0a, payload)


def weather(slot, value=2100):
    return report(slot, 0x0402, 0, 0x29, value.to_bytes(2, "little", signed=True))


def model(slot):
    value = b"lumi.weather"
    return report(slot, 0, 5, 0x42, bytes([len(value)]) + value)


class Port:
    def __init__(self):
        self.writes = []
    def write(self, data):
        self.writes.append(data)


class ManagementTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.folder = Path(self.temp.name)
        bridge.BUTTON_ID = 2
        self.mgr = bridge.Manager(self.folder, [1, 3])
        self.port = Port()
        bridge.button_queue = queue.Queue()
        bridge.last_button = None

    def start(self):
        self.assertTrue(self.mgr.request("start"))
        self.mgr.tick(self.port)
        self.mgr.frame(bridge.OPEN_OK)

    def test_two_legacy_sensors(self):
        self.mgr.frame(weather(1, -120))
        self.mgr.frame(weather(3, 2786))
        self.assertEqual(self.mgr.legacy(1)["temperature"], -1.2)
        self.assertEqual(self.mgr.legacy(3)["temperature"], 27.86)
        self.assertIsNone(self.mgr.legacy(2)["temperature"])

    def test_legacy_age(self):
        with patch.object(bridge.time, "monotonic", return_value=100):
            self.mgr.frame(weather(1))
        with patch.object(bridge.time, "monotonic", return_value=100 + 21601):
            self.assertIsNone(self.mgr.legacy(1)["temperature"])

    def test_button_keeps_old_webhook_event(self):
        self.mgr.frame(report(2, 0x12, 0x55, 0x21, b"\x02\0"))
        self.assertEqual(bridge.button_queue.get_nowait()["action"], "double")
        self.mgr.frame(report(2, 0x12, 0x55, 0x21, b"\x02\0"))
        self.assertTrue(bridge.button_queue.empty())

    def test_unknown_requires_join_and_model(self):
        self.mgr.frame(model(4))
        self.mgr.frame(weather(4))
        self.assertEqual(len(self.mgr.devices.items), 2)
        self.start()
        self.mgr.frame(model(4))
        self.assertEqual(len(self.mgr.devices.items), 2)
        self.mgr.frame(frame(0x81, 0x0c, bytes([4]) + bytes(range(8)) + bytes(6)))
        self.mgr.frame(model(4))
        self.mgr.frame(weather(4))
        key = "ieee-0706050403020100"
        self.assertEqual(self.mgr.devices.items[key]["slot"], 4)
        self.assertEqual(self.mgr.legacy(4)["temperature"], 21)
        fresh = bridge.Manager(self.folder, [1, 3])
        self.assertIn(key, fresh.devices.items)
        self.assertIsNone(fresh.legacy(4)["temperature"])

    def test_slot_collision_does_not_reassign(self):
        self.start()
        self.mgr.frame(frame(0x81, 0x0c, bytes([3]) + bytes(range(8)) + bytes(6)))
        self.mgr.frame(model(3))
        self.assertIn(3, self.mgr.devices.blocked)
        self.assertIsNone(self.mgr.legacy(3)["temperature"])
        self.assertIn(3, bridge.Manager(self.folder, [1, 3]).devices.blocked)

    def test_open_expiry_and_confirmed_close(self):
        with patch.object(bridge.time, "monotonic", return_value=100):
            self.start()
            self.assertEqual(self.port.writes, [bridge.OPEN])
            self.assertFalse(self.mgr.request("start"))
            self.assertEqual(self.mgr.phase, "open")
        with patch.object(bridge.time, "monotonic", return_value=161):
            self.mgr.tick(self.port)
            self.assertEqual(self.port.writes[-1], bridge.CLOSE)
            self.assertTrue(self.mgr.marker.exists())
            self.mgr.frame(bridge.CLOSE_OK)
            self.assertEqual(self.mgr.phase, "idle")
            self.assertFalse(self.mgr.marker.exists())

    def test_open_timeout_triggers_close(self):
        with patch.object(bridge.time, "monotonic", return_value=100):
            self.mgr.request("start")
            self.mgr.tick(self.port)
        with patch.object(bridge.time, "monotonic", return_value=105):
            self.mgr.tick(self.port)
            self.assertEqual(self.mgr.phase, "closing")
            self.assertEqual(self.port.writes[-1], bridge.CLOSE)

    def test_restart_pending_pairing_closes(self):
        self.start()
        restarted = bridge.Manager(self.folder, [1, 3])
        self.assertEqual(restarted.phase, "closing")
        restarted.tick(self.port)
        self.assertEqual(self.port.writes[-1], bridge.CLOSE)

    def test_failed_close_retries_and_does_not_claim_success(self):
        self.start()
        self.mgr.request("stop")
        for t in (100, 104, 108, 120):
            with patch.object(bridge.time, "monotonic", return_value=t):
                self.mgr.tick(self.port)
        self.assertEqual(self.mgr.phase, "close_unconfirmed")
        self.assertTrue(self.mgr.marker.exists())
        self.assertFalse(self.mgr.request("start"))

    def test_http_auth_and_legacy_routes(self):
        server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        server.manager = self.mgr
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        base = f"http://127.0.0.1:{server.server_address[1]}"
        fake = "synthetic_test_token_" * 3
        self.mgr.frame(weather(1))
        self.mgr.frame(weather(3, 2786))
        with patch.object(bridge, "ADMIN_TOKEN", fake):
            with self.assertRaises(HTTPError) as cm:
                urlopen(base + "/v2/status")
            self.assertEqual(cm.exception.code, 401)
            with urlopen(base + "/aqara/3") as res:
                self.assertEqual(json.load(res)["temperature"], 27.86)
            headers = {"Authorization": "Bearer " + fake}
            with urlopen(Request(base+"/v2/status", headers=headers)) as res:
                self.assertEqual(json.load(res)["api_version"], 2)
            with self.assertRaises(HTTPError) as cm:
                urlopen(Request(base+"/v2/pair/start", data=b"", method="POST"))
            self.assertEqual(cm.exception.code, 401)
            with urlopen(Request(base+"/v2/pair/start", headers=headers, data=b"", method="POST")) as res:
                self.assertEqual(res.status, 202)
        self.assertEqual(self.mgr.phase, "requested")


if __name__ == "__main__":
    unittest.main()
