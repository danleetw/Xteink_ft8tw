"""Encoder and decoder tests. Byte examples are the vectors of docs/ble-protocol.md."""

import struct
import unittest
import zlib

from xteink_display import protocol as p


def h(text):
    return bytes.fromhex(text)


def rle_decode(data):
    out, at = bytearray(), 0
    while at < len(data):
        control = data[at]
        at += 1
        if control < 0x80:
            out += data[at : at + control + 1]
            at += control + 1
        else:
            out += data[at : at + 1] * (control - 0x80 + 2)
            at += 1
    return bytes(out)


class InfoAndStatus(unittest.TestCase):
    def test_info_vector(self):
        info = p.parse_info(h("01 00 18 03 10 02 03 00 20 0C 18 21 2C 16 42"))
        self.assertEqual((info.major, info.minor, info.width, info.height), (1, 0, 792, 528))
        self.assertEqual((info.max_block, info.cell_width, info.cell_height), (8192, 12, 24))
        self.assertEqual((info.portrait_rows, info.portrait_cols), (33, 44))
        self.assertEqual((info.landscape_rows, info.landscape_cols), (22, 66))

    def test_info_ignores_extra_bytes_and_rejects_short_or_foreign(self):
        data = h("01 00 18 03 10 02 03 00 20 0C 18 21 2C 16 42")
        self.assertEqual(p.parse_info(data + b"\x99").width, 792)
        with self.assertRaises(ValueError):
            p.parse_info(data[:-1])
        with self.assertRaises(ValueError):
            p.parse_info(b"\x02" + data[1:])

    def test_battery_vector(self):
        info = p.parse_info(h("01 02 18 03 10 02 03 00 20 0C 18 21 2C 16 42 49"))
        self.assertEqual((info.minor, info.landscape_cols, info.battery), (2, 66, 73))

    def test_battery_limits(self):
        head = h("01 02 18 03 10 02 03 00 20 0C 18 21 2C 16 42")
        for value, expected in ((0, 0), (100, 100), (101, None), (254, None), (255, None)):
            self.assertEqual(p.parse_info(head + bytes((value,))).battery, expected, value)

    def test_battery_needs_minor_2_and_the_16th_byte(self):
        head = h("01 02 18 03 10 02 03 00 20 0C 18 21 2C 16 42")
        self.assertIsNone(p.parse_info(head).battery)
        for minor in (0, 1):
            older = bytes((1, minor)) + head[2:] + b"\x49"
            self.assertIsNone(p.parse_info(older).battery, minor)
        newer = bytes((1, 3)) + head[2:] + b"\x49\x99"
        self.assertEqual(p.parse_info(newer).battery, 73)

    def test_status_vector(self):
        status = p.parse_status(h("01 07 01 00 02 00 00 00"))
        self.assertEqual((status.seq, status.opcode, status.result, status.detail), (7, p.TEXT, p.Result.OK, 2))

    def test_status_rejects_wrong_length_and_unknown_result(self):
        with self.assertRaises(ValueError):
            p.parse_status(b"\x01" * 7)
        with self.assertRaises(ValueError):
            p.parse_status(h("01 07 01 7F 00 00 00 00"))


class Commands(unittest.TestCase):
    def test_text_vector(self):
        self.assertEqual(
            p.text(7, p.PORTRAIT, 2, ["CQ TEST", "73"]),
            h("01 01 07 00 02 43 51 20 54 45 53 54 0A 37 33"),
        )

    def test_a_final_empty_line_survives(self):
        self.assertEqual(p.text(1, p.PORTRAIT, 0, ["a", ""])[5:], b"a\n\n")
        self.assertEqual(p.text(1, p.PORTRAIT, 0, [""])[5:], b"")

    def test_text_rejects_bad_arguments(self):
        for args in ((p.PORTRAIT, 33, ["a"]), (p.LANDSCAPE, 21, ["a", "b"]), (2, 0, ["a"]), (p.PORTRAIT, 0, [])):
            with self.assertRaises(ValueError):
                p.text(1, *args)
        with self.assertRaises(ValueError):
            p.text(1, p.PORTRAIT, 0, ["a\nb"])
        with self.assertRaises(ValueError):
            p.text(1, p.PORTRAIT, 0, ["x" * 240])

    def test_page_splits_into_commands_and_cuts_long_lines(self):
        lines = [str(i % 10) * 60 for i in range(33)]
        commands = p.page(250, p.PORTRAIT, lines)
        self.assertGreater(len(commands), 1)
        row = 0
        for index, command in enumerate(commands):
            self.assertLessEqual(len(command), 244)
            self.assertEqual(command[2], (250 + index) % 256)
            self.assertEqual(command[4], row)
            body = command[5:].split(b"\n")
            self.assertTrue(all(len(line) == 44 for line in body))
            row += len(body)
        self.assertEqual(row, 33)

    def test_page_keeps_multibyte_characters_whole(self):
        (command,) = p.page(0, p.LANDSCAPE, ["中" * 70])
        self.assertEqual(command[5:].decode("utf-8"), "中" * 66)

    def test_page_cuts_lines_that_exceed_one_command_in_bytes(self):
        (command,) = p.page(0, p.LANDSCAPE, [chr(0x1F4FB) * 66])
        self.assertLessEqual(len(command), 244)
        self.assertEqual(command[5:].decode("utf-8"), chr(0x1F4FB) * 59)

    def test_page_rejects_too_many_lines(self):
        with self.assertRaises(ValueError):
            p.page(0, p.LANDSCAPE, ["a"] * 23)

    def test_begin_vectors(self):
        self.assertEqual(
            p.begin(8, 0, 0, 16, 1, p.RAW, bytes([0x7F, 0xFF])),
            h("01 02 08 00 00 00 00 10 00 01 00 00 02 00 00 00 4B 98 7C C4"),
        )
        white = h("FF FF") * 405 + h("99 FF")
        self.assertEqual(
            p.begin(9, 0, 0, 792, 528, p.RLE, white),
            h("01 02 09 00 00 00 00 18 03 10 02 01 2C 03 00 00 C6 57 09 20"),
        )

    def test_begin_rejects_what_the_device_would(self):
        for args in (
            (4, 0, 8, 1, p.RAW, b"x"),
            (0, 0, 12, 1, p.RAW, b"x"),
            (0, 0, 0, 1, p.RAW, b"x"),
            (792, 0, 8, 1, p.RAW, b"x"),
            (0, 527, 8, 2, p.RAW, b"xx"),
            (0, 0, 16, 1, p.RAW, b"x"),
            (0, 0, 8, 1, 2, b"x"),
            (0, 0, 8, 1, p.RLE, b""),
            (0, 0, 8, 1, p.RLE, b"x" * 8193),
        ):
            with self.assertRaises(ValueError):
                p.begin(1, *args)

    def test_short_commands(self):
        self.assertEqual(p.end(9), h("01 03 09"))
        self.assertEqual(p.commit(3, full=True), h("01 04 03 01"))
        self.assertEqual(p.commit(3), h("01 04 03 00"))
        self.assertEqual(p.clear(4), h("01 05 04"))
        self.assertEqual(p.abort(5), h("01 06 05"))
        self.assertEqual(p.clear(256 + 4), h("01 05 04"))

    def test_data_packets(self):
        packets = p.data_packets(bytes(range(10)), 8)
        self.assertEqual(packets[0], struct.pack("<I", 0) + bytes(range(4)))
        self.assertEqual(packets[-1], struct.pack("<I", 8) + bytes([8, 9]))
        with self.assertRaises(ValueError):
            p.data_packets(b"x", 4)


class RleAndBlocks(unittest.TestCase):
    def test_round_trip(self):
        samples = [b"", b"a", b"aa", b"ab", h("AA AA AA 01 02 03 00 00"), bytes(range(256)) * 3, b"\xff" * 52272]
        samples.append(bytes((i * 7919 >> 3) % 3 for i in range(5000)))
        for sample in samples:
            self.assertEqual(rle_decode(p.rle_encode(sample)), sample)

    def test_full_white_screen_vector(self):
        encoded = p.rle_encode(b"\xff" * 52272)
        self.assertEqual(len(encoded), 812)
        self.assertEqual(zlib.crc32(encoded), 0x200957C6)

    def test_blocks_cover_the_frame_within_the_limit(self):
        frame = bytes((i * 31) % 251 for i in range(p.FRAME_BYTES))
        blocks = p.frame_blocks(frame)
        self.assertEqual(len(blocks), 7)
        rebuilt, y = bytearray(), 0
        for block in blocks:
            self.assertEqual((block.x, block.y, block.width), (0, y, 792))
            self.assertLessEqual(len(block.data), 8192)
            rebuilt += block.data if block.encoding == p.RAW else rle_decode(block.data)
            y += block.height
        self.assertEqual(bytes(rebuilt), frame)

    def test_blocks_use_rle_when_it_is_smaller(self):
        self.assertTrue(all(b.encoding == p.RLE for b in p.frame_blocks(b"\xff" * p.FRAME_BYTES)))
        with self.assertRaises(ValueError):
            p.frame_blocks(b"\xff")


class Rotation(unittest.TestCase):
    def test_portrait_pixels_land_where_the_document_says(self):
        portrait = bytearray(b"\xff" * p.FRAME_BYTES)
        for px, py in ((0, 0), (527, 0), (0, 791), (13, 5)):
            portrait[py * 66 + px // 8] &= ~(0x80 >> px % 8) & 0xFF
        native = p.portrait_to_native(bytes(portrait))
        black = {
            (x, y)
            for y in range(528)
            for x in range(792)
            if not native[y * 99 + x // 8] & (0x80 >> x % 8)
        }
        self.assertEqual(black, {(0, 527), (0, 0), (791, 527), (5, 514)})

    def test_wrong_size(self):
        with self.assertRaises(ValueError):
            p.portrait_to_native(b"\xff")


if __name__ == "__main__":
    unittest.main()
