import asyncio
import serial
import logging
import os

_LOGGER = logging.getLogger(__name__)


class BGAPIError(Exception):

    def __init__(self, code):
        self.code = code
        super().__init__(f"BGAPI error 0x{code:04X}")


class BGAPI:

    def __init__(self, event_callback):
        self.event_callback = event_callback
        self.buffer = bytearray()
        self.lock = asyncio.Lock()
        self.response = None
        self.expected = None
        self.uart = None
        self.loop = None

    async def start(self):
        self.loop = asyncio.get_running_loop()

        self.uart = serial.Serial(
            os.environ.get("BLE_SERIAL_PORT", "/dev/ttyS0"),
            115200,
            timeout=0,
            write_timeout=1,
            exclusive=True,
            rtscts=False,
            xonxoff=False
        )

        self.uart.reset_input_buffer()
        self.loop.add_reader(
            self.uart.fileno(),
            self._serial_ready
        )

    def _serial_ready(self):
        self.buffer.extend(
            self.uart.read(max(1, self.uart.in_waiting))
        )

        while self.buffer:
            if (self.buffer[0] & 0xF8) not in (0x20, 0xA0):
                del self.buffer[0]
                continue

            if len(self.buffer) < 4:
                return

            size = ((self.buffer[0] & 7) << 8) | self.buffer[1]

            if len(self.buffer) < size + 4:
                return

            frame = bytes(self.buffer[:size + 4])
            del self.buffer[:size + 4]

            cls = frame[2]
            cmd = frame[3]
            payload = frame[4:]

            if frame[0] & 0x80:
                try:
                    self.event_callback(cls, cmd, payload)
                except Exception:
                    _LOGGER.exception("BGAPI event handler failed")

            elif (
                self.response is not None
                and not self.response.done()
                and self.expected == (cls, cmd)
            ):
                self.response.set_result(payload)

    async def command(self, cls, cmd, payload=b"",
                      check=True, timeout=5):

        async with self.lock:
            length = len(payload)

            frame = bytes([
                0x20 | (length >> 8),
                length & 255,
                cls,
                cmd
            ]) + payload

            self.expected = (cls, cmd)
            self.response = self.loop.create_future()

            try:
                self.uart.write(frame)

                result = await asyncio.wait_for(
                    self.response,
                    timeout=timeout
                )

                if check:
                    code = int.from_bytes(result[:2], "little")

                    if code:
                        raise BGAPIError(code)

                return result

            finally:
                self.expected = None
                self.response = None

    async def close(self):
        if self.uart is not None:
            self.loop.remove_reader(self.uart.fileno())
            self.uart.close()
            self.uart = None
