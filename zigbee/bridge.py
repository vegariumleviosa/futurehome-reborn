import serial
import time
import json
import glob
import threading
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, HTTPServer

PORT = 8768

state = {
    "model": None,
    "temperature": None,
    "humidity": None,
    "pressure": None,
    "battery_voltage": None,
    "last_seen": None,
    "packets": 0
}

timestamps = {}
lock = threading.Lock()


# FUTUREHOME_AQARA_BUTTON_V1
import os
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

WEATHER_ID = configured_id("AQARA_WEATHER_ID")
BUTTON_ID = configured_id("AQARA_BUTTON_ID")
if WEATHER_ID is not None and WEATHER_ID == BUTTON_ID:
    raise ValueError("Weather and button device IDs must differ")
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

    if len(p) < 8 or WEATHER_ID is None or p[:2] != bytes([WEATHER_ID, 1]):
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


class Handler(BaseHTTPRequestHandler):

    def do_GET(self):

        if self.path != "/aqara":
            self.send_error(404)
            return

        with lock:
            result = dict(state)

            for key, timestamp in timestamps.items():
                age = time.monotonic() - timestamp

                limit = 86400 if key == "battery_voltage" else 21600

                if age > limit:
                    result[key] = None

        body = json.dumps(result).encode()

        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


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


def main():
    path = serial_path()
    print("Zigbee port:", path)
    port = serial.Serial(port=None, baudrate=115200, timeout=0.5,
                         rtscts=False, xonxoff=False, exclusive=True)
    port.port = path
    port.dtr = False
    port.rts = False
    port.open()

    server = HTTPServer(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    threading.Thread(target=webhook_worker, daemon=True).start()
    print("REST API: http://127.0.0.1:8768/aqara")
    print("Futurehome Zigbee Bridge started")
    buffer = bytearray()
    try:
        while True:
            buffer.extend(port.read(256))
            for frame in extract_frames(buffer):
                if os.environ.get("ZIGBEE_DEBUG") == "1":
                    print("ZB RAW:", frame.hex(" "))
                handle_aqara_button(frame)
                values = decode(frame)
                if values:
                    with lock:
                        state.update(values)
                        for key in values:
                            timestamps[key] = time.monotonic()
                        state["last_seen"] = datetime.now(timezone.utc).isoformat()
                        state["packets"] += 1
                    print("Aqara:", values)
    finally:
        server.shutdown()
        server.server_close()
        port.close()


if __name__ == "__main__":
    main()
