"""Pages on the X3, turned with its buttons. Protocol 1.1.

    python buttons.py [--seconds N]

The device must be paired and in External Display mode, held upright. Left/Up go
back a page, Right/Down forward, a long press jumps to the first or last page.
"""

import argparse
import asyncio
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from bleak import BleakClient, BleakScanner  # noqa: E402

from xteink_display import protocol as p  # noqa: E402
from xteink_display.display import Display  # noqa: E402

PAGES = 5
BACKWARD = (p.Button.UP, p.Button.LEFT)
FORWARD = (p.Button.DOWN, p.Button.RIGHT)


def turn(page, event):
    if event.button in BACKWARD:
        return 0 if event.press == p.Press.LONG else max(page - 1, 0)
    if event.button in FORWARD:
        return PAGES - 1 if event.press == p.Press.LONG else min(page + 1, PAGES - 1)
    return page


async def main(seconds):
    device = await BleakScanner.find_device_by_filter(lambda _d, a: p.SERVICE_UUID in a.service_uuids, timeout=20)
    if device is None:
        raise SystemExit("No display found. Is the device in External Display mode?")
    events = asyncio.Queue()
    async with BleakClient(device, disconnected_callback=lambda _c: events.put_nowait(None)) as client:
        screen = await Display.create(client)
        await screen.watch_buttons(lambda event, missed: events.put_nowait((event, missed)))
        page, last = 0, "press a button"
        await screen.clear()
        end = time.monotonic() + seconds
        while True:
            await screen.lines(p.PORTRAIT, [f"PAGE {page + 1} / {PAGES}", "", last])
            await screen.commit()
            try:
                item = await asyncio.wait_for(events.get(), max(end - time.monotonic(), 0))
            except asyncio.TimeoutError:
                return
            # Several presses during one refresh: one redraw for all of them.
            while True:
                if item is None:
                    print("disconnected", flush=True)
                    return
                event, missed = item
                last = f"{event.button.name} {event.press.name} #{event.seq}"
                print(f"{time.strftime('%H:%M:%S')} {last} missed={missed}", flush=True)
                page = turn(page, event)
                if events.empty():
                    break
                item = events.get_nowait()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--seconds", type=float, default=180)
    asyncio.run(main(parser.parse_args().seconds))
