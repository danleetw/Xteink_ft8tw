"""Retro TV test cards on the X3, held long enough to film.

    python testcard_demo.py render OUT_DIR          needs Pillow
    python testcard_demo.py send OUT_DIR            needs bleak
        [--hold SECONDS] [--loops N]

The device must be in External Display mode, held in landscape (front buttons on
the right) and already paired.
"""

import argparse
import asyncio
import math
import sys
import time
from pathlib import Path

WIDTH, HEIGHT = 792, 528
CARDS = ("1-testcard", "2-bars", "3-star")
BAYER = ((0, 8, 2, 10), (12, 4, 14, 6), (3, 11, 1, 9), (15, 7, 13, 5))


def font(size):
    from PIL import ImageFont

    return ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", size)


def canvas(shade):
    from PIL import Image, ImageDraw

    image = Image.new("L", (WIDTH, HEIGHT), shade)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    return image, draw


def label(draw, x, y, text, size, ink=0, box=None, pad=10):
    face = font(size)
    if box is not None:
        left, top, right, bottom = draw.textbbox((x, y), text, font=face, anchor="mm")
        draw.rectangle((left - pad, top - pad, right + pad, bottom + pad), fill=box, outline=ink, width=3)
    draw.text((x, y), text, font=face, anchor="mm", fill=ink)


def castellations(draw, size=24):
    for index, x in enumerate(range(0, WIDTH, size)):
        for y, odd in ((0, 0), (HEIGHT - size, 1)):
            draw.rectangle((x, y, x + size - 1, y + size - 1), fill=255 if (index + odd) % 2 else 0)
    for index, y in enumerate(range(size, HEIGHT - size, size)):
        for x, odd in ((0, 1), (WIDTH - size, 0)):
            draw.rectangle((x, y, x + size - 1, y + size - 1), fill=255 if (index + odd) % 2 else 0)


def registration(draw, x, y, radius=34):
    draw.ellipse((x - radius, y - radius, x + radius, y + radius), fill=255, outline=0, width=4)
    draw.pieslice((x - radius + 9, y - radius + 9, x + radius - 9, y + radius - 9), 0, 90, fill=0)
    draw.pieslice((x - radius + 9, y - radius + 9, x + radius - 9, y + radius - 9), 180, 270, fill=0)
    draw.line((x - radius, y, x + radius, y), fill=0, width=2)
    draw.line((x, y - radius, x, y + radius), fill=0, width=2)


def circle_content(radius):
    """The bands inside the big circle, drawn on a square that is masked afterwards."""
    from PIL import Image, ImageDraw

    size = 2 * radius
    image = Image.new("L", (size, size), 255)
    draw = ImageDraw.Draw(image)
    draw.fontmode = "1"
    middle = radius

    draw.rectangle((0, 0, size, 54), fill=255)
    draw.rectangle((middle - 62, 14, middle + 62, 54), fill=0)
    label(draw, middle, 34, "X3", 30, ink=255)

    draw.rectangle((0, 55, size, 106), fill=0)
    label(draw, middle, 81, "XTEINK", 38, ink=255)

    for index, x in enumerate(range(0, size, 38)):  # square wave
        draw.rectangle((x, 107, x + 37, 158), fill=255 if index % 2 else 0)

    step = size / 6  # grey steps
    for index in range(6):
        draw.rectangle((index * step, 159, (index + 1) * step, 222), fill=round(index * 255 / 5))

    draw.rectangle((0, 223, size, 268), fill=0)  # centre cross
    for x in range(middle % 32, size, 32):
        draw.line((x, 223, x, 268), fill=255, width=2)
    draw.line((0, middle, size, middle), fill=255, width=2)
    draw.line((middle, 205, middle, 286), fill=255, width=4)

    draw.rectangle((0, 269, size, 332), fill=255)  # line gratings
    left = 14
    for pitch in (8, 5, 4, 3, 2, 1):
        for x in range(left, left + (size - 28) // 6 - 6, 2 * pitch):
            draw.rectangle((x, 269, x + pitch - 1, 332), fill=0)
        left += (size - 28) // 6

    step = size / 8  # grey steps, reversed
    for index in range(8):
        draw.rectangle((index * step, 333, (index + 1) * step, 378), fill=round((7 - index) * 255 / 7))

    draw.rectangle((0, 379, size, 428), fill=0)
    label(draw, middle, 404, "BLE TEST", 34, ink=255)
    draw.rectangle((middle - 28, 429, middle + 28, size), fill=0)
    return image


def testcard():
    from PIL import Image, ImageDraw

    image, draw = canvas(176)
    centre_x, centre_y, radius = WIDTH // 2, HEIGHT // 2, 232
    for x in range(centre_x % 48 + 24, WIDTH, 48):
        draw.rectangle((x - 1, 0, x + 1, HEIGHT), fill=255)
    for y in range(centre_y % 48 + 24, HEIGHT, 48):
        draw.rectangle((0, y - 1, WIDTH, y + 1), fill=255)

    for x, ascending in ((60, True), (WIDTH - 108, False)):  # side wedges
        for index in range(6):
            level = index if ascending else 5 - index
            top = 120 + index * 48
            draw.rectangle((x, top, x + 47, top + 47), fill=round(level * 255 / 5))
        draw.rectangle((x - 3, 117, x + 50, 410), outline=0, width=3)

    mask = Image.new("1", (2 * radius, 2 * radius), 0)
    ImageDraw.Draw(mask).ellipse((0, 0, 2 * radius - 1, 2 * radius - 1), fill=1)
    image.paste(circle_content(radius), (centre_x - radius, centre_y - radius), mask)
    ring = (centre_x - radius - 5, centre_y - radius - 5, centre_x + radius + 4, centre_y + radius + 4)
    draw.ellipse(ring, outline=255, width=5)

    for x in (88, WIDTH - 88):
        for y in (70, HEIGHT - 70):
            registration(draw, x, y)
    castellations(draw)
    return image


def bars():
    image, draw = canvas(255)
    step = WIDTH / 8
    for index in range(8):
        draw.rectangle((index * step, 0, (index + 1) * step, 352), fill=round((7 - index) * 255 / 7))
    for index in range(WIDTH // 24):
        draw.rectangle((index * 24, 353, index * 24 + 23, 400), fill=0 if index % 2 else 255)
    for x in range(WIDTH):
        draw.line((x, 401, x, 456), fill=round(x * 255 / (WIDTH - 1)))
    draw.rectangle((0, 457, WIDTH, HEIGHT), fill=0)
    label(draw, WIDTH // 2, 492, "XTEINK X3  *  BLUETOOTH LE DISPLAY", 32, ink=255)
    draw.ellipse((WIDTH // 2 - 150, 26, WIDTH // 2 + 150, 326), fill=255, outline=0, width=6)
    label(draw, WIDTH // 2, 140, "PLEASE", 52)
    label(draw, WIDTH // 2, 212, "STAND BY", 52)
    return image


def star():
    image, draw = canvas(255)
    for x in range(0, WIDTH, 33):
        draw.line((x, 0, x, HEIGHT), fill=0, width=1)
    for y in range(0, HEIGHT, 33):
        draw.line((0, y, WIDTH, y), fill=0, width=1)
    centre_x, centre_y, radius = WIDTH // 2, HEIGHT // 2, 238
    box = (centre_x - radius, centre_y - radius, centre_x + radius, centre_y + radius)
    draw.ellipse(box, fill=255)
    spokes = 72
    for index in range(0, spokes, 2):
        draw.pieslice(box, index * 360 / spokes, (index + 1) * 360 / spokes, fill=0)
    for r, shade, width in ((238, 0, 6), (150, 255, 10), (78, 255, 0)):
        circle = (centre_x - r, centre_y - r, centre_x + r, centre_y + r)
        if width:
            draw.ellipse(circle, outline=shade, width=width)
        else:
            draw.ellipse(circle, fill=shade, outline=0, width=4)
    for r in (62, 46, 30, 14):
        draw.ellipse((centre_x - r, centre_y - r, centre_x + r, centre_y + r), outline=0, width=5)
    draw.line((centre_x - 78, centre_y, centre_x + 78, centre_y), fill=0, width=2)
    draw.line((centre_x, centre_y - 78, centre_x, centre_y + 78), fill=0, width=2)
    for x in (92, WIDTH - 92):
        for y in (92, HEIGHT - 92):
            registration(draw, x, y, 62)
    label(draw, 92, centre_y, "BLE", 40, box=255)
    label(draw, WIDTH - 92, centre_y, "X3", 40, box=255)
    return image


def to_native(image):
    """Ordered dither to the panel's 1 bit format: landscape is the native layout."""
    pixels = image.load()
    frame = bytearray(b"\xff" * (WIDTH * HEIGHT // 8))
    for y in range(HEIGHT):
        for x in range(WIDTH):
            if pixels[x, y] * 16 <= BAYER[y % 4][x % 4] * 255 + 127:
                frame[y * (WIDTH // 8) + x // 8] &= ~(0x80 >> (x % 8)) & 0xFF
    return bytes(frame)


def render(out):
    from PIL import Image

    out.mkdir(parents=True, exist_ok=True)
    for name, draw_card in zip(CARDS, (testcard, bars, star)):
        frame = to_native(draw_card())
        (out / f"{name}.bin").write_bytes(frame)
        Image.frombytes("1", (WIDTH, HEIGHT), frame).save(out / f"{name}.png")
        print(f"rendered {out / name}.png")


async def send(out, hold, loops):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    from bleak import BleakClient, BleakScanner

    from xteink_display import protocol as p
    from xteink_display.display import Display

    frames = [(name, (out / f"{name}.bin").read_bytes()) for name in CARDS]
    device = await BleakScanner.find_device_by_filter(lambda _d, a: p.SERVICE_UUID in a.service_uuids, timeout=20)
    if device is None:
        raise SystemExit("No display found. Is the device in External Display mode?")
    async with BleakClient(device) as client:
        screen = await Display.create(client)
        await screen.clear()
        await screen.lines(p.LANDSCAPE, ["", "  GET READY ..."], start_row=8)
        await screen.commit(full=True)
        await asyncio.sleep(hold)
        for loop in range(loops):
            for name, frame in frames:
                await screen.frame(frame)
                await screen.commit(full=True)
                print(f"{time.strftime('%H:%M:%S')} loop {loop + 1}/{loops} {name}", flush=True)
                await asyncio.sleep(hold)
        # The film ends on the first card.
        await screen.frame(frames[0][1])
        await screen.commit(full=True)
        print(f"{time.strftime('%H:%M:%S')} done, staying connected for {3 * hold:.0f} s", flush=True)
        await asyncio.sleep(3 * hold)


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("action", choices=["render", "send"])
    parser.add_argument("out", type=Path)
    parser.add_argument("--hold", type=float, default=8.0)
    parser.add_argument("--loops", type=int, default=2)
    args = parser.parse_args()
    if args.action == "render":
        render(args.out)
    else:
        asyncio.run(send(args.out, args.hold, args.loops))


if __name__ == "__main__":
    main()
