#!/usr/bin/env python3
"""Local, authenticated host metrics and narrowly scoped system actions."""
import hmac
import json
import os
import re
import socket
import subprocess
import threading
import time
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

MOUNT = "/mnt/futurehome-storage"
UNITS = {
    "zigbee": "futurehome-zigbee.service",
    "ble": "futurehome-ble-v2.service",
    "camera": "futurehome-camera.service",
    "backup": "futurehome-backup.service",
    "backup_timer": "futurehome-backup.timer",
}
ACTIONS = ("backup", "reboot", "shutdown")
CACHE = {}
CACHE_LOCK = threading.Lock()
ACTION_LOCK = threading.Lock()


def command(*args, timeout=3):
    try:
        return subprocess.run(args, capture_output=True, text=True,
                              timeout=timeout, check=False)
    except (OSError, subprocess.TimeoutExpired):
        return None


def unit_properties(unit):
    result = command("/usr/bin/systemctl", "show", unit,
                     "-p", "LoadState", "-p", "ActiveState",
                     "-p", "Result", "-p", "InactiveEnterTimestamp",
                     "-p", "ExecMainExitTimestamp", "-p", "NextElapseUSecRealtime")
    if result is None or result.returncode:
        return {}
    return dict(line.split("=", 1) for line in result.stdout.splitlines() if "=" in line)


def unit_status(props):
    if not props:
        return "unknown"
    if props.get("LoadState") == "not-found":
        return "not installed"
    return props.get("ActiveState") or "unknown"


def usage(path):
    s = os.statvfs(path)
    total = s.f_blocks * s.f_frsize
    free = s.f_bavail * s.f_frsize
    used = (s.f_blocks - s.f_bfree) * s.f_frsize
    return round(100 * used / (used + free), 1) if used + free else None, round(free / 2**30, 2)


def usb_mounted():
    result = command("/usr/bin/findmnt", "-n", "--mountpoint", MOUNT, "-o", "SOURCE")
    return bool(result and result.returncode == 0 and result.stdout.strip())


def reachable(port):
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.8):
            return "reachable"
    except OSError:
        return "unreachable"


def cpu_counters():
    values = [int(x) for x in Path("/proc/stat").read_text().splitlines()[0].split()[1:9]]
    return sum(values), values[3] + values[4]


def cpu_percent(previous, current):
    total = current[0] - previous[0]
    idle = current[1] - previous[1]
    return round(max(0, min(100, 100 * (total - idle) / total)), 1) if total > 0 else None


def wifi_signal():
    try:
        for line in Path("/proc/net/wireless").read_text().splitlines()[2:]:
            name, sep, rest = line.partition(":")
            if sep and name.strip() == "wlx3c333240acd0":
                signal = float(rest.split()[2])
                if -120 <= signal < 0:
                    return round(signal)
    except (OSError, ValueError, IndexError):
        pass
    result = command("/usr/sbin/iw", "dev", "wlx3c333240acd0", "link")
    match = re.search(r"signal:\s*(-?\d+)\s*dBm", result.stdout) if result else None
    return int(match[1]) if match else None


def collect(previous):
    current = cpu_counters()
    mem = {}
    for line in Path("/proc/meminfo").read_text().splitlines():
        key, _, value = line.partition(":")
        if key in ("MemTotal", "MemAvailable"):
            mem[key] = int(value.split()[0])
    root_usage, root_free = usage("/")
    mounted = usb_mounted()
    usb_usage, usb_free = usage(MOUNT) if mounted else (None, None)
    try:
        temp = round(int(Path("/sys/class/thermal/thermal_zone0/temp").read_text()) / 1000, 1)
    except (OSError, ValueError):
        temp = None
    props = {key: unit_properties(value) for key, value in UNITS.items()}
    backup = props["backup"]
    return {
        "cpu_temperature": temp,
        "cpu_usage": cpu_percent(previous, current) if previous else None,
        "memory_usage": round(100 * (1 - mem["MemAvailable"] / mem["MemTotal"]), 1),
        "root_usage": root_usage, "root_free": root_free,
        "usb_usage": usb_usage, "usb_free": usb_free,
        "usb": "mounted" if mounted else "not mounted",
        "wifi_signal": wifi_signal(),
        "uptime": round(float(Path("/proc/uptime").read_text().split()[0]) / 3600, 2),
        **{key: unit_status(value) for key, value in props.items()},
        "home_assistant": reachable(8123),
        "zwave": reachable(8091),
        "backup_result": backup.get("Result") if backup.get("ExecMainExitTimestamp") else None,
        "backup_last_run": backup.get("ExecMainExitTimestamp") or None,
        "backup_next_run": props["backup_timer"].get("NextElapseUSecRealtime") or None,
        "sampled_at": datetime.now(timezone.utc).isoformat(),
    }, current


def sampler():
    previous = None
    while True:
        try:
            data, previous = collect(previous)
            with CACHE_LOCK:
                CACHE.clear()
                CACHE.update(data)
                CACHE["_monotonic"] = time.monotonic()
        except Exception as exc:
            print("Metrics collection failed:", type(exc).__name__, flush=True)
        time.sleep(10)


class Handler(BaseHTTPRequestHandler):
    timeout = 8

    def log_message(self, *args):
        pass

    def answer(self, status, payload):
        body = json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def authorized(self):
        expected = "Bearer " + os.environ["FUTUREHOME_SYSTEM_TOKEN"]
        if not hmac.compare_digest(self.headers.get("Authorization", "").encode(), expected.encode()):
            self.answer(401, {"error": "Unauthorized"})
            return False
        return True

    def do_GET(self):
        if not self.authorized():
            return
        if self.path != "/status":
            return self.answer(404, {"error": "Unknown endpoint"})
        with CACHE_LOCK:
            data = dict(CACHE)
        if time.monotonic() - data.pop("_monotonic", -100000) > 90:
            return self.answer(503, {"error": "Metrics unavailable"})
        self.answer(200, data)

    def do_POST(self):
        if not self.authorized():
            return
        action = self.path.removeprefix("/action/")
        if self.path != "/action/" + action or action not in ACTIONS:
            return self.answer(404, {"error": "Unknown action"})
        if self.headers.get("Content-Length", "0") != "0" or self.headers.get("Transfer-Encoding"):
            return self.answer(400, {"error": "No request body allowed"})
        if not ACTION_LOCK.acquire(blocking=False):
            return self.answer(409, {"error": "Another system action is in progress"})
        try:
            result = command("/usr/bin/sudo", "-n", "/usr/local/sbin/futurehome-system-action", action, timeout=10)
            if result is None:
                return self.answer(503, {"error": "Action result unknown; do not retry automatically"})
            if result.returncode:
                return self.answer(409, {"error": (result.stderr.strip() or "Action rejected")[:240]})
            self.answer(202, {"accepted": True, "action": action})
        finally:
            ACTION_LOCK.release()


if __name__ == "__main__":
    if len(os.environ.get("FUTUREHOME_SYSTEM_TOKEN", "")) < 32:
        raise RuntimeError("Missing authentication token")
    threading.Thread(target=sampler, daemon=True).start()
    print("Futurehome system API listening on 127.0.0.1:8769", flush=True)
    ThreadingHTTPServer(("127.0.0.1", 8769), Handler).serve_forever()
