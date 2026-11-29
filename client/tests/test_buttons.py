"""Button events of protocol 1.1. Byte examples are the vectors of docs/ble-protocol.md."""

import asyncio
import unittest

from xteink_display import display as d
from xteink_display import protocol as p

INFO_11 = bytes.fromhex("01 01 18 03 10 02 03 00 20 0C 18 21 2C 16 42")
INFO_10 = bytes.fromhex("01 00 18 03 10 02 03 00 20 0C 18 21 2C 16 42")


class Parsing(unittest.TestCase):
    def test_vectors(self):
        self.assertEqual(p.parse_event(bytes.fromhex("01 07 02 01")), (7, p.Button.DOWN, p.Press.SHORT))
        self.assertEqual(p.parse_event(bytes.fromhex("01 FF 05 02")), (255, p.Button.CONFIRM, p.Press.LONG))

    def test_rejects_wrong_length_version_and_unknown_codes(self):
        for bad in ("01 00 01", "01 00 01 01 00", "02 00 01 01", "01 00 00 01", "01 00 07 01", "01 00 01 03"):
            with self.assertRaises(ValueError, msg=bad):
                p.parse_event(bytes.fromhex(bad))

    def test_missed_events(self):
        self.assertEqual(p.missed_events(None, 0), 0)
        self.assertEqual(p.missed_events(None, 2), 2)
        self.assertEqual(p.missed_events(4, 5), 0)
        self.assertEqual(p.missed_events(255, 0), 0)
        self.assertEqual(p.missed_events(254, 1), 2)


class FakeClient:
    def __init__(self, info=INFO_11):
        self.info, self.callbacks = info, {}

    async def start_notify(self, uuid, callback):
        self.callbacks[uuid] = callback

    async def read_gatt_char(self, uuid):
        assert uuid == p.INFO_UUID
        return self.info


class Subscription(unittest.TestCase):
    def test_delivers_events_with_the_number_missed(self):
        async def scenario():
            client, seen = FakeClient(), []
            screen = await d.Display.create(client)
            await screen.watch_buttons(lambda event, missed: seen.append((event.button, event.press, missed)))
            for data in ("01 00 01 01", "01 03 06 01"):
                client.callbacks[p.EVENT_UUID](None, bytearray.fromhex(data))
            return seen

        self.assertEqual(
            asyncio.run(scenario()),
            [(p.Button.UP, p.Press.SHORT, 0), (p.Button.BACK, p.Press.SHORT, 2)],
        )

    def test_a_bad_notification_is_ignored(self):
        async def scenario():
            client, seen = FakeClient(), []
            screen = await d.Display.create(client)
            await screen.watch_buttons(lambda event, missed: seen.append(event.seq))
            client.callbacks[p.EVENT_UUID](None, bytearray(b"\x01\x00"))
            client.callbacks[p.EVENT_UUID](None, bytearray.fromhex("01 00 01 01"))
            return seen

        self.assertEqual(asyncio.run(scenario()), [0])

    def test_a_device_without_events_is_reported(self):
        async def scenario():
            screen = await d.Display.create(FakeClient(INFO_10))
            await screen.watch_buttons(lambda *_: None)

        with self.assertRaises(d.NoButtonEvents):
            asyncio.run(scenario())


if __name__ == "__main__":
    unittest.main()
