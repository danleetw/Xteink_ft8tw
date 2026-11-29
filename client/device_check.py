"""Manual checks against a real Xteink in External Display mode (OpenSpec tasks 4.x). Windows.

    python device_check.py unpaired   a write without pairing must be refused
    python device_check.py pair       asks for the passkey on the device screen (run it yourself)
    python device_check.py info|portrait|landscape|pixels|image|busy|hold
"""

import argparse
import asyncio
import re
import sys
import time

from bleak import BleakClient, BleakScanner

from xteink_display import protocol as p
from xteink_display.display import Display, DisplayError


async def find():
    device = await BleakScanner.find_device_by_filter(
        lambda _d, adv: p.SERVICE_UUID in adv.service_uuids, timeout=20
    )
    if device is None:
        raise SystemExit("No display found. Is the device in External Display mode?")
    print(f"found {device.name} {device.address}")
    return device


async def pair():
    from winrt.windows.devices.bluetooth import BluetoothLEDevice
    from winrt.windows.devices.enumeration import (
        DevicePairingKinds,
        DevicePairingProtectionLevel,
        DevicePairingResultStatus,
    )

    device = await find()
    ble = await BluetoothLEDevice.from_bluetooth_address_async(int(device.address.replace(":", ""), 16))
    pairing = ble.device_information.pairing
    if pairing.is_paired:
        print("Windows already holds a pairing; remove it in Bluetooth settings to pair again.")
        return
    loop = asyncio.get_running_loop()

    def on_request(_sender, args):
        deferral = args.get_deferral()

        async def answer():
            try:
                passkey = (await asyncio.to_thread(input, "Passkey shown on the device: ")).strip()
                if len(passkey) == 6 and passkey.isdigit():
                    args.accept_with_pin(passkey)
                else:
                    print("A passkey is six digits.")
            finally:
                deferral.complete()

        asyncio.run_coroutine_threadsafe(answer(), loop)

    custom = pairing.custom
    token = custom.add_pairing_requested(on_request)
    try:
        result = await custom.pair_with_protection_level_async(
            DevicePairingKinds.PROVIDE_PIN, DevicePairingProtectionLevel.ENCRYPTION_AND_AUTHENTICATION
        )
    finally:
        custom.remove_pairing_requested(token)
        ble.close()
    print("paired" if result.status == DevicePairingResultStatus.PAIRED else f"pairing failed: {result.status}")


async def unpaired():
    async with BleakClient(await find()) as client:
        try:
            await client.write_gatt_char(p.COMMAND_UUID, p.clear(1), response=True)
        except Exception as error:
            # Only a security refusal counts; a dropped link or timeout proves nothing.
            security = re.search(r"authenticat|encrypt|authoriz|access.?denied|0x0*(5|8|f)\b", str(error), re.I)
            verdict = "PASS: write refused" if security and client.is_connected else "INCONCLUSIVE"
            print(f"{verdict} ({type(error).__name__}: {error})")
            return
        print("FAIL: an unpaired write was accepted")


def ruler(orientation):
    rows, columns = p.GRID[orientation]
    digits = "".join(str(i % 10) for i in range(columns))
    return [digits] + [f"row {i:02d}".ljust(columns - 1, ".") + "|" for i in range(1, rows)]


async def show_text(screen, orientation):
    await screen.clear()
    await screen.lines(orientation, ruler(orientation))
    status = await screen.commit(full=True)
    print(f"committed in {status.detail} ms; expect {p.GRID[orientation]} rows and columns, last column '|'")


def pixel_pattern():
    """Uneven bit patterns: a wrong bit order mirrors every group of eight pixels."""
    frame = bytearray(b"\xff" * p.FRAME_BYTES)
    for y in range(528):
        for x in range(p.ROW_BYTES):
            if y < 264:
                frame[y * p.ROW_BYTES + x] = 0x3F  # two black pixels at the left of each byte
            elif x % 2 == 0:
                frame[y * p.ROW_BYTES + x] = 0x0F  # four black, four white, one blank byte
    return bytes(frame)


async def run(check):
    if check == "pair":
        return await pair()
    if check == "unpaired":
        return await unpaired()
    async with BleakClient(await find()) as client:
        info = p.parse_info(bytes(await client.read_gatt_char(p.INFO_UUID)))
        print(f"mtu={client.mtu_size} {info}")
        if check == "info":
            return
        screen = await Display.create(client)
        if check in ("portrait", "landscape"):
            await show_text(screen, p.PORTRAIT if check == "portrait" else p.LANDSCAPE)
        elif check == "pixels":
            await screen.clear()
            await screen.frame(pixel_pattern())
            await screen.lines(p.LANDSCAPE, ["A  <- landscape row 0"])
            await screen.lines(p.PORTRAIT, ["A  <- portrait row 32"], start_row=32)
            await screen.commit(full=True)
        elif check == "image":
            portrait = bytearray(b"\xff" * p.FRAME_BYTES)
            for y in range(792):
                for x in range(66):
                    if y < 8 or y >= 784 or x in (0, 65) or (x * 8 + y) % 96 < 16 or (x < 20 and y < 88):
                        portrait[y * 66 + x] = 0
            await screen.clear()
            started = time.perf_counter()
            await screen.frame(p.portrait_to_native(bytes(portrait)))
            print(f"frame sent in {time.perf_counter() - started:.2f} s; solid block expected at the TOP LEFT")
            await screen.commit(full=True)
        elif check == "busy":
            first = asyncio.create_task(screen.commit(full=True))
            await asyncio.sleep(0.3)
            await client.write_gatt_char(p.COMMAND_UUID, p.clear(201), response=True)
            await asyncio.sleep(0.2)
            seen = p.parse_status(bytes(await client.read_gatt_char(p.STATUS_UUID)))
            print(f"during the refresh: {seen}")
            print(f"after it: {await first}")
        elif check == "hold":
            for pause in (10, 60):
                print(f"idle for {pause} s")
                await asyncio.sleep(pause)
                await screen.commit()
            for index in range(100):
                await screen.lines(p.PORTRAIT, [f"update {index + 1}/100"])
                await screen.commit()
            print("PASS: still connected" if client.is_connected else "FAIL: disconnected")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    checks = ["unpaired", "pair", "info", "portrait", "landscape", "pixels", "image", "busy", "hold"]
    parser.add_argument("check", choices=checks)
    try:
        asyncio.run(run(parser.parse_args().check))
    except DisplayError as error:
        print(f"FAIL: {error}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
