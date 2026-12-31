#!/usr/bin/env python3
"""Experimental commissioning helper for the retained Futurehome firmware.

Only use with a backed-up coordinator. Stop its bridge before opening UART.
"""
import argparse
import time

from bridge import extract_frames, serial, serial_path


def encode(kind, command, data=b""):
    frame = bytes([0xAA, len(data), kind, command]) + data
    return frame + bytes([-sum(frame) & 0xFF])


class Radio:
    def __init__(self):
        self.port = serial.Serial(port=None, baudrate=115200, timeout=0.2,
                                  exclusive=True, rtscts=False, xonxoff=False)
        self.port.port = serial_path()
        self.port.dtr = self.port.rts = False
        self.port.open()
        self.buffer = bytearray()

    def send(self, frame):
        self.port.write(frame)
        self.port.flush()

    def wait(self, seconds, match=None):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            self.buffer.extend(self.port.read(256))
            for frame in extract_frames(self.buffer):
                print("RX:", frame.hex(" "), flush=True)
                if match and match(frame):
                    return frame
        return None

    def exchange(self, command, predicate, timeout=20):
        self.send(command)
        result = self.wait(timeout, predicate)
        if result is None:
            raise RuntimeError("Radio/device did not confirm request")
        return result


def response(kind, command, data):
    return lambda f: f[2:4] == bytes([kind, command]) and f[4:-1] == data


def configure_button(radio, device):
    print("Briefly tap the small pairing button to wake the switch; do not reset it.")
    model = radio.exchange(
        encode(0x25, 0, bytes([device, 1, 0, 0, 5, 0])),
        lambda f: f[2:4] == b"\x45\x00" and f[4:8] == bytes([device, 1, 0, 0])
        and f[9:14] == b"\x00\x05\x00\x00\x42"
        and f[15:-1] == b"lumi.remote.b1acn02", 30)
    print("Confirmed model:", model[15:-1].decode())
    print("Continue tapping the small pairing button briefly to keep it awake.")
    radio.exchange(
        encode(0x22, 3, bytes([device, 1, 6, 0, 1])),
        response(0x42, 3, bytes([device, 0])), 30)
    print("Host binding confirmed.")
    radio.exchange(
        encode(0x2D, 2, bytes([device, 1]) + bytes.fromhex("fc c0 11 5f 09 00 20 01")),
        lambda f: f[2:4] == b"\x4d\x02" and f[4:8] == bytes([device, 1, 0xfc, 0xc0])
        and f[9:-1] == bytes.fromhex("11 5f 00 09 00 00 20 01"), 30)
    radio.exchange(
        encode(0x2D, 0, bytes([device, 1]) + bytes.fromhex("fc c0 11 5f 09 00")),
        lambda f: f[2:4] == b"\x4d\x00" and f[4:8] == bytes([device, 1, 0xfc, 0xc0])
        and f[9:-1] == bytes.fromhex("11 5f 00 09 00 00 20 01"), 30)
    print("Event mode verified. Set AQARA_BUTTON_ID to the confirmed device index.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="mode", required=True)
    join = sub.add_parser("join", help="Open existing network temporarily, log joining devices")
    join.add_argument("--seconds", type=int, default=60, choices=range(5, 91), metavar="5..90")
    sub.add_parser("close", help="Close permit-join and confirm")
    config = sub.add_parser("configure-button", help="Configure an already joined Aqara T1")
    config.add_argument("device", type=int, choices=range(1, 256), metavar="1..255")
    args = parser.parse_args()
    print("Only commission your own device. Keep other unpaired devices away.")
    radio = Radio()
    try:
        if args.mode != "close":
            radio.exchange(encode(0x21, 2), response(0x41, 2, b"\0"), 5)
        if args.mode == "join":
            print("Network open; pair your sensor or switch now.", flush=True)
            radio.wait(args.seconds)
        elif args.mode == "configure-button":
            configure_button(radio, args.device)
    finally:
        try:
            radio.exchange(encode(0x21, 4), response(0x41, 4, b"\0"), 5)
            print("Network closed (confirmed).")
        except Exception:
            print("WARNING: network closure NOT confirmed. Retry closing before leaving radio unattended.")
            raise
        finally:
            radio.port.close()


if __name__ == "__main__":
    main()
