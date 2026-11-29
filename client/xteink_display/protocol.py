"""Wire format of docs/ble-protocol.md. No Bluetooth here, only bytes."""

import enum
import struct
import zlib
from typing import NamedTuple, Optional

SERVICE_UUID = "c5f34260-2034-4708-b64d-74686bd28be8"
INFO_UUID = "c5f34261-2034-4708-b64d-74686bd28be8"
COMMAND_UUID = "c5f34262-2034-4708-b64d-74686bd28be8"
DATA_UUID = "c5f34263-2034-4708-b64d-74686bd28be8"
STATUS_UUID = "c5f34264-2034-4708-b64d-74686bd28be8"
EVENT_UUID = "c5f34265-2034-4708-b64d-74686bd28be8"  # protocol 1.1

VERSION = 1
WIDTH, HEIGHT = 792, 528
ROW_BYTES = WIDTH // 8
FRAME_BYTES = ROW_BYTES * HEIGHT
MAX_BLOCK = 8192
MAX_COMMAND = 244
PORTRAIT, LANDSCAPE = 0, 1
GRID = {PORTRAIT: (33, 44), LANDSCAPE: (22, 66)}  # (rows, columns)
RAW, RLE = 0, 1
TEXT, BEGIN_BITMAP, END_BITMAP, COMMIT, CLEAR, ABORT = range(1, 7)
_MAX_TEXT = MAX_COMMAND - 5


class Result(enum.IntEnum):
    OK = 0
    BAD_VERSION = 1
    UNSUPPORTED = 2
    BAD_LENGTH = 3
    BAD_PARAM = 4
    OUT_OF_RANGE = 5
    TOO_LARGE = 6
    BUSY = 7
    NO_TRANSFER = 8
    BAD_SEQUENCE = 9
    BAD_CRC = 10
    BAD_DATA = 11
    INTERNAL = 12


class Button(enum.IntEnum):
    UP = 1
    DOWN = 2
    LEFT = 3
    RIGHT = 4
    CONFIRM = 5
    BACK = 6


class Press(enum.IntEnum):
    SHORT = 1
    LONG = 2


class Event(NamedTuple):
    seq: int
    button: Button
    press: Press


class Info(NamedTuple):
    major: int
    minor: int
    width: int
    height: int
    encodings: int
    max_block: int
    cell_width: int
    cell_height: int
    portrait_rows: int
    portrait_cols: int
    landscape_rows: int
    landscape_cols: int
    battery: Optional[int] = None  # percent (protocol 1.2); None is no reading


class Status(NamedTuple):
    seq: int
    opcode: int
    result: Result
    detail: int


class Block(NamedTuple):
    x: int
    y: int
    width: int
    height: int
    encoding: int
    data: bytes


def parse_info(data):
    layout = "<BBHHBHBBBBBB"
    if len(data) < struct.calcsize(layout):
        raise ValueError(f"Info is too short: {len(data)} bytes")
    info = Info(*struct.unpack_from(layout, data))
    if info.major != VERSION:
        raise ValueError(f"unsupported protocol version {info.major}")
    at = struct.calcsize(layout)
    if info.minor >= 2 and len(data) > at and data[at] <= 100:
        info = info._replace(battery=data[at])
    return info


def parse_status(data):
    if len(data) != 8:
        raise ValueError(f"Status must be 8 bytes, got {len(data)}")
    version, seq, opcode, result, detail = struct.unpack("<BBBBI", data)
    if version != VERSION:
        raise ValueError(f"unsupported protocol version {version}")
    return Status(seq, opcode, Result(result), detail)


def parse_event(data):
    if len(data) != 4:
        raise ValueError(f"Event must be 4 bytes, got {len(data)}")
    version, seq, button, press = data
    if version != VERSION:
        raise ValueError(f"unsupported protocol version {version}")
    return Event(seq, Button(button), Press(press))


def missed_events(previous, seq):
    """Events lost before `seq`; previous is None for the first event of a connection."""
    expected = 0 if previous is None else (previous + 1) % 256
    return (seq - expected) % 256


def _command(opcode, seq, payload=b""):
    return struct.pack("<BBB", VERSION, opcode, seq % 256) + payload


def _grid(orientation):
    if orientation not in GRID:
        raise ValueError(f"unknown orientation {orientation}")
    return GRID[orientation]


def text(seq, orientation, start_row, lines):
    """One TEXT command that writes the given lines from start_row down."""
    rows, _columns = _grid(orientation)
    if not lines or start_row < 0 or start_row + len(lines) > rows:
        raise ValueError(f"{len(lines)} lines from row {start_row} do not fit {rows} rows")
    if any("\n" in line for line in lines):
        raise ValueError("a line must not contain a line feed")
    encoded = [line.encode("utf-8") for line in lines]
    body = b"\n".join(encoded)
    # The device drops one final line feed, so an empty last line needs its own.
    if len(encoded) > 1 and not encoded[-1]:
        body += b"\n"
    if len(body) > _MAX_TEXT:
        raise ValueError(f"text of {len(body)} bytes exceeds one command ({_MAX_TEXT})")
    return _command(TEXT, seq, bytes((orientation, start_row)) + body)


def _fit(line):
    """The longest prefix whose UTF-8 form fits one command, without splitting a character."""
    return line.encode("utf-8")[:_MAX_TEXT].decode("utf-8", "ignore")


def page(seq, orientation, lines, start_row=0):
    """As many TEXT commands as needed; lines are cut at the last column and to one command."""
    rows, columns = _grid(orientation)
    if start_row + len(lines) > rows:
        raise ValueError(f"{len(lines)} lines do not fit {rows} rows")
    commands, batch, size, row = [], [], 0, start_row
    for line in (_fit(line[:columns]) for line in lines):
        cost = len(line.encode("utf-8")) + 1
        if batch and size + cost > _MAX_TEXT:
            commands.append(text(seq + len(commands), orientation, row, batch))
            row, batch, size = row + len(batch), [], 0
        batch.append(line)
        size += cost
    if batch:
        commands.append(text(seq + len(commands), orientation, row, batch))
    return commands


def begin(seq, x, y, width, height, encoding, data):
    if width <= 0 or height <= 0 or x < 0 or y < 0 or x % 8 or width % 8:
        raise ValueError("x and width must be multiples of 8, sizes positive")
    if x + width > WIDTH or y + height > HEIGHT:
        raise ValueError("region is outside the screen")
    if encoding not in (RAW, RLE):
        raise ValueError(f"unknown encoding {encoding}")
    if not 0 < len(data) <= MAX_BLOCK:
        raise ValueError(f"block must be 1 to {MAX_BLOCK} bytes, got {len(data)}")
    if encoding == RAW and len(data) != width // 8 * height:
        raise ValueError("raw data does not match the region")
    payload = struct.pack("<HHHHBII", x, y, width, height, encoding, len(data), zlib.crc32(data))
    return _command(BEGIN_BITMAP, seq, payload)


def end(seq):
    return _command(END_BITMAP, seq)


def commit(seq, full=False):
    return _command(COMMIT, seq, bytes((1 if full else 0,)))


def clear(seq):
    return _command(CLEAR, seq)


def abort(seq):
    return _command(ABORT, seq)


def data_packets(data, packet_size):
    """Data writes of at most packet_size bytes, offsets included."""
    chunk = packet_size - 4
    if chunk < 1:
        raise ValueError("packet size must exceed the 4 byte offset")
    return [struct.pack("<I", at) + data[at : at + chunk] for at in range(0, len(data), chunk)]


def rle_encode(data):
    out, at, size = bytearray(), 0, len(data)
    while at < size:
        run = 1
        while run < 129 and at + run < size and data[at + run] == data[at]:
            run += 1
        if run >= 2:
            out += bytes((0x80 + run - 2, data[at]))
            at += run
            continue
        stop = at + 1
        while stop < size and stop - at < 128 and not (stop + 1 < size and data[stop] == data[stop + 1]):
            stop += 1
        out.append(stop - at - 1)
        out += data[at:stop]
        at = stop
    return bytes(out)


def frame_blocks(frame):
    """Splits a native frame into full-width bands that each fit one transfer."""
    if len(frame) != FRAME_BYTES:
        raise ValueError(f"a frame is {FRAME_BYTES} bytes, got {len(frame)}")
    band = MAX_BLOCK // ROW_BYTES
    blocks = []
    for y in range(0, HEIGHT, band):
        height = min(band, HEIGHT - y)
        raw = frame[y * ROW_BYTES : (y + height) * ROW_BYTES]
        packed = rle_encode(raw)
        encoding, data = (RLE, packed) if len(packed) < len(raw) else (RAW, raw)
        blocks.append(Block(0, y, WIDTH, height, encoding, data))
    return blocks


def portrait_to_native(image):
    """Turns a 528x792 one-bit image (66 bytes per row) into the native 792x528 frame."""
    if len(image) != FRAME_BYTES:
        raise ValueError(f"a portrait image is {FRAME_BYTES} bytes, got {len(image)}")
    portrait_row = HEIGHT // 8
    native = bytearray(b"\xff" * FRAME_BYTES)
    for py in range(WIDTH):
        for byte_index in range(portrait_row):
            value = image[py * portrait_row + byte_index]
            if value == 0xFF:
                continue
            for bit in range(8):
                if not value & (0x80 >> bit):
                    px = byte_index * 8 + bit
                    x, y = py, HEIGHT - 1 - px
                    native[y * ROW_BYTES + x // 8] &= 0xFF ^ (0x80 >> (x % 8))
    return bytes(native)
