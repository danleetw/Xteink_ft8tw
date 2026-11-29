"""Command flow against a fake GATT client."""

import asyncio
import struct
import unittest

from xteink_display import display as d
from xteink_display import protocol as p


def status(seq, opcode, result=p.Result.OK, detail=0):
    return struct.pack("<BBBBI", 1, seq, opcode, result, detail)


class FakeClient:
    """Answers each command with the queued results; the default is OK."""

    mtu_size = 247

    def __init__(self, results=(), notify=True):
        self.results, self.notify = list(results), notify
        self.commands, self.packets, self.callback, self.last = [], [], None, status(0, 0)

    async def start_notify(self, _uuid, callback):
        self.callback = callback

    async def write_gatt_char(self, uuid, data, response):
        if uuid == p.DATA_UUID:
            self.packets.append((bytes(data), response))
            return
        self.commands.append(bytes(data))
        result = self.results.pop(0) if self.results else p.Result.OK
        self.last = status(data[2], data[1], result, 5)
        if self.notify:
            self.callback(None, status(data[2], 99))  # an unrelated report first
            self.callback(None, self.last)

    async def read_gatt_char(self, _uuid):
        return self.last


def run(coroutine):
    return asyncio.run(coroutine)


class Commands(unittest.TestCase):
    def test_waits_for_the_matching_status_and_counts_sequence(self):
        async def scenario():
            client = FakeClient()
            screen = await d.Display.create(client)
            first = await screen.clear()
            second = await screen.commit(full=True)
            return client, first, second

        client, first, second = run(scenario())
        self.assertEqual((first.seq, first.opcode, first.result), (1, p.CLEAR, p.Result.OK))
        self.assertEqual((second.seq, second.opcode), (2, p.COMMIT))
        self.assertEqual(client.commands, [p.clear(1), p.commit(2, full=True)])

    def test_retries_while_busy(self):
        async def scenario():
            client = FakeClient([p.Result.BUSY, p.Result.BUSY, p.Result.OK])
            screen = await d.Display.create(client, busy_delay=0)
            return client, await screen.clear()

        client, result = run(scenario())
        self.assertEqual(result.result, p.Result.OK)
        self.assertEqual(len(client.commands), 3)

    def test_raises_on_a_refusal_and_after_too_much_busy(self):
        async def refused():
            screen = await d.Display.create(FakeClient([p.Result.OUT_OF_RANGE]))
            await screen.clear()

        async def busy():
            screen = await d.Display.create(FakeClient([p.Result.BUSY] * 50), busy_delay=0, busy_retries=2)
            await screen.clear()

        for scenario, expected in ((refused, p.Result.OUT_OF_RANGE), (busy, p.Result.BUSY)):
            with self.assertRaises(d.DisplayError) as caught:
                run(scenario())
            self.assertEqual(caught.exception.status.result, expected)

    def test_reads_the_status_when_the_notification_is_lost(self):
        async def scenario():
            screen = await d.Display.create(FakeClient(notify=False), timeout=0.01)
            return await screen.clear()

        self.assertEqual(run(scenario()).result, p.Result.OK)

    def test_timeout_without_a_matching_status(self):
        async def scenario():
            client = FakeClient(notify=False)
            screen = await d.Display.create(client, timeout=0.01)

            async def stale(_uuid):
                return status(200, p.CLEAR)

            client.read_gatt_char = stale
            await screen.clear()

        with self.assertRaises(TimeoutError):
            run(scenario())

    def test_text_page_and_block(self):
        async def scenario():
            client = FakeClient()
            screen = await d.Display.create(client)
            await screen.lines(p.PORTRAIT, ["x" * 44] * 10)
            await screen.block(p.Block(0, 0, 792, 82, p.RAW, bytes(8118)))
            return client

        client = run(scenario())
        opcodes = [c[1] for c in client.commands]
        self.assertEqual(opcodes, [p.TEXT, p.TEXT, p.TEXT, p.BEGIN_BITMAP, p.END_BITMAP][-len(opcodes) :])
        self.assertTrue(all(not response and len(packet) <= 244 for packet, response in client.packets))
        self.assertEqual(sum(len(packet) - 4 for packet, _ in client.packets), 8118)

    def test_a_whole_frame_is_sent_as_blocks(self):
        async def scenario():
            client = FakeClient()
            screen = await d.Display.create(client)
            await screen.frame(bytes(p.FRAME_BYTES))
            return client

        client = run(scenario())
        self.assertEqual([c[1] for c in client.commands].count(p.END_BITMAP), 7)


if __name__ == "__main__":
    unittest.main()
