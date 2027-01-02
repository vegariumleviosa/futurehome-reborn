import serial
import time
import json
import glob
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import RLock

from danalock_support import Danalock

PORT = 8768

# FUTUREHOME_AQARA_BUTTON_V1
import os
import signal
import hmac
import queue
import http.client

WEBHOOK_ID = os.environ.get("ZIGBEE_WEBHOOK_ID", "")

def configured_id(name):
    raw = os.environ.get(name, "").strip()
    if not raw:
        return None
    value = int(raw)
    if not 1 <= value <= 255:
        raise ValueError(f"{name} must be between 1 and 255")
    return value

BUTTON_ID = configured_id("AQARA_BUTTON_ID")
button_queue = queue.Queue(maxsize=64)
last_button = None

BUTTON_ACTIONS = {
    0: "hold",
    1: "single",
    2: "double"
}

def webhook_worker():
    while True:
        event = button_queue.get()
        conn = None

        try:
            if not WEBHOOK_ID:
                continue

            conn = http.client.HTTPConnection(
                "127.0.0.1", 8123, timeout=5
            )

            conn.request(
                "POST",
                "/api/webhook/" + WEBHOOK_ID,
                body=json.dumps(event).encode(),
                headers={
                    "Content-Type": "application/json"
                }
            )

            response = conn.getresponse()
            response.read(1024)

            print("Home Assistant webhook HTTP:", response.status)

        except Exception as exc:
            print("Webhook error:", exc)

        finally:
            if conn:
                conn.close()

            button_queue.task_done()

def handle_aqara_button(frame):
    global last_button

    if frame[2:4] != b"\x85\x0a":
        return

    p = frame[4:-1]

    if len(p) < 10:
        return

    if BUTTON_ID is None or p[:4] != bytes([BUTTON_ID, 1, 0, 0x12]):
        return

    if p[5:8] != b"\x55\x00\x21":
        return

    value = int.from_bytes(p[8:10], "little")
    action = BUTTON_ACTIONS.get(value)

    if action is None:
        return

    sequence = p[4]
    now = time.monotonic()

    if (
        last_button
        and last_button[:2] == (sequence, value)
        and now - last_button[2] < 2
    ):
        return

    last_button = (sequence, value, now)

    event = {
        "device_id": BUTTON_ID,
        "model": "lumi.remote.b1acn02",
        "action": action,
        "sequence": sequence
    }

    print("AQARA BUTTON:", action)

    try:
        button_queue.put_nowait(event)
    except queue.Full:
        print("Button event queue full")



def decode(frame):
    if frame[2:4] != b"\x85\x0a":
        return {}

    p = frame[4:-1]

    if len(p) < 8 or p[1] != 1:
        return {}

    cluster = int.from_bytes(p[2:4], "big")
    values = {}

    if p[5:7] == b"\x00\x00" and len(p) >= 10:

        if cluster == 0x0402 and p[7] == 0x29:
            values["temperature"] = (
                int.from_bytes(
                    p[8:10], "little", signed=True
                ) / 100
            )

        elif cluster == 0x0405 and p[7] == 0x21:
            values["humidity"] = (
                int.from_bytes(p[8:10], "little") / 100
            )

        elif cluster == 0x0403 and p[7] == 0x29:
            values["pressure"] = int.from_bytes(
                p[8:10], "little", signed=True
            )

    if cluster == 0x0000:

        if p[5:8] == b"\x05\x00\x42" and len(p) >= 9:
            values["model"] = p[9:9+p[8]].decode(
                "utf-8", errors="replace"
            )

        if p[5:8] == b"\x01\xff\x42" and len(p) >= 9:

            data = p[9:9+p[8]]
            pos = 0

            sizes = {
                0x20: 1,
                0x21: 2,
                0x23: 4,
                0x24: 5,
                0x28: 1,
                0x29: 2,
                0x2b: 4
            }

            while pos + 2 <= len(data):

                tag = data[pos]
                typ = data[pos + 1]
                pos += 2

                size = sizes.get(typ)

                if size is None or pos + size > len(data):
                    break

                value = int.from_bytes(
                    data[pos:pos+size],
                    "little",
                    signed=typ in (0x28, 0x29, 0x2b)
                )

                pos += size

                if tag == 1 and typ == 0x21:
                    values["battery_voltage"] = value / 1000

                elif tag == 100 and typ == 0x29:
                    values["temperature"] = value / 100

                elif tag == 101 and typ == 0x21:
                    values["humidity"] = value / 100

                elif tag == 102 and typ == 0x2b:
                    values["pressure"] = value / 100

    return values


def serial_path():
    explicit = os.environ.get("ZIGBEE_SERIAL_PORT", "").strip()
    if explicit:
        return explicit
    ports = glob.glob("/dev/serial/by-id/*CP2102N*")
    if len(ports) != 1:
        raise RuntimeError("Expected exactly one CP2102N port; configure ZIGBEE_SERIAL_PORT")
    return ports[0]


def extract_frames(buffer):
    """Yield complete checksummed Futurehome serial frames."""
    while len(buffer) >= 5:
        if buffer[0] != 0xaa:
            del buffer[0]
            continue
        size = buffer[1] + 5
        if len(buffer) < size:
            break
        frame = bytes(buffer[:size])
        if sum(frame) & 0xff:
            del buffer[0]
            continue
        del buffer[:size]
        yield frame


MODEL = "lumi.weather"
ADMIN_TOKEN = os.environ.get("ZIGBEE_ADMIN_TOKEN", "")
FIELDS = ("temperature", "humidity", "pressure", "battery_voltage")
EMPTY = dict.fromkeys(("model", *FIELDS, "last_seen"))
EMPTY["packets"] = 0
OPEN = bytes.fromhex("aa 00 21 02 33")
CLOSE = bytes.fromhex("aa 00 21 04 31")
OPEN_OK = bytes.fromhex("aa 01 41 02 00 12")
CLOSE_OK = bytes.fromhex("aa 01 41 04 00 10")


def atomic_json(path, data):
    tmp = path.with_suffix(".tmp")
    with tmp.open("w") as f:
        json.dump(data, f, indent=2)
        f.flush()
        os.fsync(f.fileno())
    tmp.replace(path)
    # Persist the directory rename too, including the pending-join marker.
    fd = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)


class Devices:
    """Persistent metadata, volatile measurements. Access through Manager.lock."""
    def __init__(self, folder, seeds):
        self.path = Path(folder) / "devices.json"
        if self.path.exists():
            self.items = json.loads(self.path.read_text())
            if not isinstance(self.items, dict):
                raise ValueError("Invalid registry")
        else:
            self.items = {f"legacy-{slot}": {"slot": slot, "model": MODEL, "ieee": None}
                          for slot in seeds}
            self.save()
        self.values = {}
        self.ages = {}
        self.pending = {}
        self.blocked = {v["slot"] for v in self.items.values() if v.get("blocked")}

    def save(self):
        atomic_json(self.path, self.items)

    def key_for_slot(self, slot):
        if slot in self.blocked:
            return None
        return next((k for k, v in self.items.items() if v["slot"] == slot), None)

    def note_join(self, slot, ieee, fresh=False):
        if slot == BUTTON_ID or not 1 <= slot <= 255:
            return
        self.pending[slot] = ieee
        key = self.key_for_slot(slot)
        if key and (self.items[key]["ieee"] not in (None, ieee) or (fresh and self.items[key]["ieee"] is None)):
            # Do not overwrite or silently reattribute an existing device.
            self.blocked.add(slot)
            self.items[key]["blocked"] = True
            self.save()

    def update(self, frame, allow_join):
        if frame[2:4] != b"\x85\x0a" or len(frame) < 9:
            return
        slot = frame[4]
        if slot == BUTTON_ID or slot in self.blocked:
            return
        values = decode(frame)
        if not values:
            return
        key = self.key_for_slot(slot)
        if key and values.get("model") not in (None, MODEL):
            self.blocked.add(slot)
            self.items[key]["blocked"] = True
            self.save()
            return
        if not key:
            if not allow_join or values.get("model") != MODEL or slot not in self.pending:
                return
            ieee = self.pending[slot]
            key = f"ieee-{ieee}"
            if key in self.items and self.items[key]["slot"] != slot:
                # Automatic remapping intentionally not supported yet.
                return
            self.items[key] = {"slot": slot, "model": MODEL, "ieee": ieee}
            self.save()
        # Never automatically attach a newly observed IEEE to a legacy slot.
        # It may actually be a different device reusing that slot.
        result = self.values.setdefault(key, dict(EMPTY))
        ages = self.ages.setdefault(key, {})
        result.update(values)
        for metric in values:
            ages[metric] = time.monotonic()
        result["last_seen"] = datetime.now(timezone.utc).isoformat()
        result["packets"] += 1
        print("Weather slot", slot, ":", values, flush=True)

    def snapshot(self, key):
        result = dict(self.values.get(key, EMPTY))
        meta = self.items.get(key)
        if meta and meta["slot"] in self.blocked:
            result = dict(EMPTY)
        for metric, timestamp in self.ages.get(key, {}).items():
            if time.monotonic() - timestamp > (86400 if metric == "battery_voltage" else 21600):
                result[metric] = None
        return result


class Manager:
    """Single UART owner. HTTP workers only express desired state."""
    def __init__(self, folder, seeds):
        self.lock = RLock()
        self.folder = Path(folder)
        self.marker = self.folder / "pairing-pending.json"
        self.devices = Devices(self.folder, seeds)
        self.danalock = Danalock({BUTTON_ID, *(x["slot"] for x in self.devices.items.values())})
        self.phase = "closing" if self.marker.exists() else "idle"
        self.deadline = 0.0
        self.next_retry = 0.0
        self.attempts = 0
        self.error = None

    def request(self, action):
        with self.lock:
            if action == "start":
                if self.phase != "idle" or self.danalock.busy():
                    return False
                self.error = None
                self.devices.pending.clear()
                self.phase = "requested"
                return True
            if action == "stop":
                self.phase = "closing"
                self.next_retry = 0
                self.attempts = 0
                return True
            return False

    def request_lock(self, action):
        with self.lock:
            return self.danalock.request(action, self.phase == "idle")

    def tick(self, port):
        with self.lock:
            now = time.monotonic()
            if self.phase == "requested":
                atomic_json(self.marker, {"pending": True})
                self.phase = "opening"
                self.deadline = now + 60
                self.next_retry = now + 4
                port.write(OPEN)
            if self.phase == "opening" and now >= self.next_retry:
                self.error = "Open not confirmed"
                self.phase = "closing"
                self.next_retry = 0
            if self.phase == "open" and now >= self.deadline:
                self.phase = "closing"
                self.next_retry = 0
            if self.phase in ("closing", "close_unconfirmed") and now >= self.next_retry:
                if not self.marker.exists():
                    atomic_json(self.marker, {"pending": True})
                port.write(CLOSE)
                self.attempts += 1
                if self.attempts >= 3:
                    self.phase = "close_unconfirmed"
                    self.error = "Network closure not confirmed; retrying"
                self.next_retry = now + (10 if self.attempts >= 3 else 3)

            self.danalock.tick(port, self.phase == "idle")

    def frame(self, frame):
        with self.lock:
            if frame[2:4] in (b"\x81\x0c", b"\x81\x09") and len(frame) >= 14:
                print("ZIGBEE DEVICE DETECTED - slot:", frame[4], flush=True)

            if frame[2:4] == b"\x83\x05":
                payload = frame[4:-1]
                if payload:
                    name = payload[1:1+payload[0]]
                    if name in (b"keyVerified", b"keyTimeOut", b"tcJoint", b"newDev"):
                        print("ZIGBEE COMMISSIONING:", name.decode(), flush=True)
            if frame == OPEN_OK and self.phase == "opening":
                self.phase = "open"
                print("Pairing opened", flush=True)
            elif frame == CLOSE_OK and self.phase in ("closing", "close_unconfirmed"):
                self.phase = "idle"
                self.marker.unlink(missing_ok=True)
                fd = os.open(self.folder, os.O_RDONLY | os.O_DIRECTORY)
                try:
                    os.fsync(fd)
                finally:
                    os.close(fd)
                self.attempts = 0
                self.devices.pending.clear()
                print("Pairing closed (confirmed)", flush=True)
            elif self.phase in ("opening", "open") and frame[2:4] in (b"\x81\x0c", b"\x81\x09") and len(frame) >= 14:
                if not self.danalock.enabled or frame[4] != self.danalock.slot:
                    self.devices.note_join(frame[4], frame[5:13][::-1].hex(), fresh=frame[3] == 0x0c)
            self.danalock.receive(frame, self.phase == "idle")
            handle_aqara_button(frame)
            if not self.danalock.enabled or len(frame) < 5 or frame[4] != self.danalock.slot:
                self.devices.update(frame, self.phase in ("opening", "open"))

    def status(self):
        with self.lock:
            return {"api_version": 2, "pairing": self.phase,
                    "remaining": max(0, int(self.deadline - time.monotonic())) if self.phase in ("opening", "open") else 0,
                    "error": self.error,
                    "devices": {k: {**meta, **self.devices.snapshot(k), "model": meta["model"],
                                    "blocked": meta["slot"] in self.devices.blocked}
                                for k, meta in self.devices.items.items()},
                    "button_slot": BUTTON_ID, "blocked_slots": sorted(self.devices.blocked),
                    "danalock": self.danalock.snapshot(self.phase == "idle")}

    def legacy(self, slot):
        with self.lock:
            key = self.devices.key_for_slot(slot)
            return self.devices.snapshot(key) if key else dict(EMPTY)


class Handler(BaseHTTPRequestHandler):
    def setup(self):
        super().setup()
        self.connection.settimeout(5)

    def respond(self, status, obj):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        value = self.headers.get("Authorization", "")
        return len(ADMIN_TOKEN) >= 32 and hmac.compare_digest(
            value.encode(), ("Bearer " + ADMIN_TOKEN).encode())

    def do_GET(self):
        manager = self.server.manager
        if self.path == "/v2/status":
            if not self.authorized():
                return self.respond(401, {"error": "Unauthorized"})
            return self.respond(200, manager.status())
        if self.path == "/aqara":
            return self.respond(200, manager.legacy(1))
        if self.path.startswith("/aqara/") and self.path[7:].isdigit():
            return self.respond(200, manager.legacy(int(self.path[7:])))
        return self.respond(404, {"error": "Not found"})

    def do_POST(self):
        if not self.authorized():
            return self.respond(401, {"error": "Unauthorized"})
        if self.path not in ("/v2/pair/start", "/v2/pair/stop", "/v2/danalock/lock", "/v2/danalock/unlock"):
            return self.respond(404, {"error": "Not found"})
        if self.headers.get("Content-Length", "0") != "0" or self.headers.get("Transfer-Encoding"):
            return self.respond(400, {"error": "Body not allowed"})
        if self.path.startswith("/v2/danalock/"):
            job = self.server.manager.request_lock(self.path.rsplit("/", 1)[-1])
            return self.respond(202 if job else 409, {"id": job, "accepted": bool(job)})
        ok = self.server.manager.request(self.path.rsplit("/", 1)[-1])
        return self.respond(202 if ok else 409, {"accepted": ok})

    def log_message(self, *args):
        pass


def main():
    if len(ADMIN_TOKEN) < 32:
        raise RuntimeError("Missing management credential")
    folder = Path(os.environ.get("STATE_DIRECTORY", "/var/lib/futurehome-zigbee"))
    seeds = [int(x) for x in os.environ.get("AQARA_WEATHER_SLOTS", "").split(",") if x.strip()]
    if any(not 1 <= x <= 255 or x == BUTTON_ID for x in seeds):
        raise ValueError("Invalid initial weather slot")
    manager = Manager(folder, seeds)
    port = serial.Serial(port=None, baudrate=115200, timeout=0.2, write_timeout=1,
                         exclusive=True, rtscts=False, xonxoff=False)
    port.port = serial_path()
    port.dtr = port.rts = False
    port.open()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    server.manager = manager
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=webhook_worker, daemon=True).start()
    stop = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: stop.set())
    print("Futurehome Zigbee management bridge ready", flush=True)
    buffer = bytearray()
    try:
        while not stop.is_set():
            manager.tick(port)
            buffer.extend(port.read(256))
            for frame in extract_frames(buffer):
                manager.frame(frame)
    finally:
        if manager.phase != "idle":
            manager.request("stop")
            end = time.monotonic() + 5
            try:
                while manager.phase != "idle" and time.monotonic() < end:
                    manager.tick(port)
                    buffer.extend(port.read(256))
                    for frame in extract_frames(buffer):
                        manager.frame(frame)
            except Exception:
                pass
            if manager.phase != "idle":
                print("WARNING: pairing closure not confirmed; will retry on restart", flush=True)
        server.shutdown()
        server.server_close()
        port.close()


if __name__ == "__main__":
    main()
