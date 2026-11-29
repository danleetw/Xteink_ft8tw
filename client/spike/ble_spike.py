"""Throwaway PC side of the BLE spike (OpenSpec tasks 2.2-2.3). Windows only.

One process holds the serial port (it can be opened once), sends CMD:BLESPIKE, reads the
passkey from the log, pairs, and runs the measurements.

    python ble_spike.py --port COM11 --log spike.log --runs 3 --ghost 100
"""

import argparse
import asyncio
import re
import struct
import sys
import threading
import time
import zlib

import serial
from bleak import BleakClient, BleakScanner
from winrt.windows.devices.bluetooth import BluetoothLEDevice
from winrt.windows.devices.enumeration import (
    DevicePairingKinds,
    DevicePairingProtectionLevel,
    DevicePairingResultStatus,
)

UUID = "c5f342{}-2034-4708-b64d-74686bd28be8"
SERVICE, INFO, COMMAND, DATA, STATUS = (UUID.format(n) for n in ("60", "61", "62", "63", "64"))
WIDTH, HEIGHT = 792, 528


class Monitor:
    """Logs the serial output and remembers the passkey the device prints."""

    def __init__(self, port, logfile):
        self.serial = serial.Serial()
        self.serial.port, self.serial.baudrate, self.serial.timeout = port, 115200, 0.2
        self.serial.dtr = False
        self.serial.rts = False
        self.serial.open()
        self.log = open(logfile, "a", encoding="utf-8")
        self.passkey = None
        self.booted = threading.Event()
        self.stop = threading.Event()
        self.thread = threading.Thread(target=self._read, daemon=True)
        self.thread.start()

    def note(self, text):
        line = f"{time.strftime('%H:%M:%S')} {text}"
        print(line, flush=True)
        self.log.write(line + "\n")
        self.log.flush()

    def _read(self):
        buffer = b""
        while not self.stop.is_set():
            try:
                buffer += self.serial.read(4096)
            except (serial.SerialException, OSError) as error:
                self.note(f"## serial lost: {error}")
                return
            while b"\n" in buffer:
                raw, buffer = buffer.split(b"\n", 1)
                text = raw.decode("utf-8", "replace").rstrip("\r")
                found = re.search(r"\[SPK\] passkey=(\d{6})", text)
                if found:
                    self.passkey = found.group(1)
                if "Entering activity:" in text and "Boot" not in text:
                    self.booted.set()
                if "[SPK]" in text or "[MEM]" in text or "[ERR]" in text:
                    self.note(text)
                else:
                    self.log.write(text + "\n")

    def reset(self):
        # Windows usbser.sys only sends the new RTS state when DTR is written as well.
        for state in (True, False):
            self.serial.rts = state
            self.serial.dtr = self.serial.dtr
            time.sleep(0.2)

    def send(self, command):
        self.serial.write(f"CMD:{command}\n".encode())
        self.serial.flush()

    def close(self):
        self.stop.set()
        self.thread.join(timeout=2)
        self.serial.close()
        self.log.close()


def test_frame(size):
    """Border, diagonal stripes and one solid block at byte 0 to show origin and orientation."""
    row_bytes = WIDTH // 8
    frame = bytearray(b"\xff" * size)
    for y in range(size // row_bytes):
        for x in range(row_bytes):
            edge = y < 8 or y >= HEIGHT - 8 or x == 0 or x == row_bytes - 1
            origin_block = x < 20 and y < 88  # 160 x 88 pixels at the start of the buffer
            if edge or origin_block or (x * 8 + y) % 96 < 16:
                frame[y * row_bytes + x] = 0x00
    return bytes(frame)


async def pair(address, passkey, monitor):
    device = await BluetoothLEDevice.from_bluetooth_address_async(int(address.replace(":", ""), 16))
    pairing = device.device_information.pairing
    if pairing.is_paired:
        # A bond from an earlier boot is removed so the passkey flow is really exercised.
        result = await pairing.unpair_async()
        monitor.note(f"## removed old pairing, status={result.status}")
        await asyncio.sleep(2)
        device = await BluetoothLEDevice.from_bluetooth_address_async(int(address.replace(":", ""), 16))
        pairing = device.device_information.pairing

    def on_request(_sender, args):
        monitor.note(f"## pairing requested, kind={args.pairing_kind}")
        if args.pairing_kind == DevicePairingKinds.PROVIDE_PIN:
            args.accept_with_pin(passkey)

    custom = pairing.custom
    token = custom.add_pairing_requested(on_request)
    try:
        result = await custom.pair_with_protection_level_async(
            DevicePairingKinds.PROVIDE_PIN, DevicePairingProtectionLevel.ENCRYPTION_AND_AUTHENTICATION
        )
    finally:
        custom.remove_pairing_requested(token)
        device.close()
    monitor.note(f"## pairing status={result.status}")
    return result.status in (DevicePairingResultStatus.PAIRED, DevicePairingResultStatus.ALREADY_PAIRED)


async def run(args, monitor):
    # The spike firmware starts the radio without raising the CPU clock, so the command
    # has to arrive in the full-speed window right after boot.
    monitor.reset()
    if not await asyncio.to_thread(monitor.booted.wait, 20):
        raise RuntimeError("device did not finish booting")
    monitor.send("BLESPIKE")
    deadline = time.time() + 20
    while monitor.passkey is None:
        if time.time() > deadline:
            raise RuntimeError("no passkey on serial; is the spike firmware running?")
        await asyncio.sleep(0.2)

    device = await BleakScanner.find_device_by_filter(
        lambda _d, adv: SERVICE in adv.service_uuids, timeout=20
    )
    if device is None:
        raise RuntimeError("service not found by scan")
    monitor.note(f"## found {device.address}")
    if not await pair(device.address, monitor.passkey, monitor):
        raise RuntimeError("pairing failed")

    replies = asyncio.Queue()
    async with BleakClient(device) as client:
        await client.start_notify(STATUS, lambda _c, data: replies.put_nowait(bytes(data).decode("utf-8", "replace")))
        info = (await client.read_gatt_char(INFO)).decode()
        size = int(info.split()[3])
        chunk = client.mtu_size - 3 - 4
        monitor.note(f"## info='{info}' mtu={client.mtu_size} chunk={chunk}")

        async def command(payload, prefix, timeout):
            await client.write_gatt_char(COMMAND, payload, response=True)
            if prefix is None:
                return None
            while True:
                reply = await asyncio.wait_for(replies.get(), timeout)
                if reply.startswith(prefix):
                    monitor.note(f"## reply: {reply}")
                    return reply

        frame = test_frame(size)
        if args.show:  # one transfer and a full refresh; the picture stays until the device reboots
            await command(b"B" + struct.pack("<II", size, zlib.crc32(frame)), None, 0)
            for offset in range(0, size, chunk):
                part = struct.pack("<I", offset) + frame[offset : offset + chunk]
                await client.write_gatt_char(DATA, part, response=False)
            await command(b"E", "xfer", 30)
            await command(bytes((ord("R"), 1)), "refresh", 30)
            return
        for response in (False, True):
            for attempt in range(args.runs):
                await command(b"B" + struct.pack("<II", size, zlib.crc32(frame)), None, 0)
                start = time.perf_counter()
                for offset in range(0, size, chunk):
                    part = struct.pack("<I", offset) + frame[offset : offset + chunk]
                    await client.write_gatt_char(DATA, part, response=response)
                sent = time.perf_counter() - start
                await command(b"E", "xfer", 30)
                total = time.perf_counter() - start
                monitor.note(f"## transfer response={response} run={attempt + 1} send={sent:.2f}s total={total:.2f}s")

        for full in (1, 0):
            for _ in range(args.runs):
                await command(bytes((ord("R"), full)), "refresh", 30)
        if args.ghost:
            await command(bytes((ord("G"), args.ghost)), "ghost", 300)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", required=True)
    parser.add_argument("--log", required=True)
    parser.add_argument("--runs", type=int, default=3, choices=range(1, 11))
    parser.add_argument("--ghost", type=int, default=0, choices=range(0, 256), metavar="0-255")
    parser.add_argument("--show", action="store_true", help="only draw the test picture")
    args = parser.parse_args()
    monitor = Monitor(args.port, args.log)
    try:
        asyncio.run(run(args, monitor))
    except Exception as error:  # report in the log, then fail
        monitor.note(f"## FAILED: {type(error).__name__}: {error}")
        return 1
    finally:
        time.sleep(1)
        monitor.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
