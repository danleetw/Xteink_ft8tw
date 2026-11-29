"""Commands over a connected GATT client (bleak's BleakClient or anything like it)."""

import asyncio

from . import protocol as p


class DisplayError(Exception):
    def __init__(self, status):
        super().__init__(f"command {status.opcode} seq {status.seq}: {status.result.name} ({status.detail})")
        self.status = status


class NoButtonEvents(Exception):
    """The device speaks protocol 1.0."""


class Display:
    def __init__(self, client, timeout, busy_delay, busy_retries):
        self.client = client
        self.timeout = timeout
        self.busy_delay = busy_delay
        self.busy_retries = busy_retries
        self._seq = 0
        self._reports = asyncio.Queue()

    @classmethod
    async def create(cls, client, timeout=10.0, busy_delay=0.25, busy_retries=20):
        screen = cls(client, timeout, busy_delay, busy_retries)
        await client.start_notify(p.STATUS_UUID, screen._on_status)
        return screen

    async def watch_buttons(self, on_event):
        """Calls on_event(event, missed) for every button event of this connection."""
        info = p.parse_info(bytes(await self.client.read_gatt_char(p.INFO_UUID)))
        if info.minor < 1:
            raise NoButtonEvents(f"protocol {info.major}.{info.minor} has no button events")
        previous = None

        def notified(_characteristic, data):
            nonlocal previous
            try:
                event = p.parse_event(bytes(data))
            except ValueError:
                return  # a code a newer device added
            missed = p.missed_events(previous, event.seq)
            previous = event.seq
            on_event(event, missed)

        await self.client.start_notify(p.EVENT_UUID, notified)

    def _on_status(self, _characteristic, data):
        self._reports.put_nowait(p.parse_status(bytes(data)))

    async def _await_status(self, seq, opcode):
        async def matching():
            while True:
                status = await self._reports.get()
                if (status.seq, status.opcode) == (seq, opcode):
                    return status

        try:
            return await asyncio.wait_for(matching(), self.timeout)
        except asyncio.TimeoutError:
            # A lost notification: the same result is readable.
            status = p.parse_status(bytes(await self.client.read_gatt_char(p.STATUS_UUID)))
            if (status.seq, status.opcode) == (seq, opcode):
                return status
            raise TimeoutError(f"no status for command {opcode} seq {seq}") from None

    async def send(self, build):
        """build(seq) returns the command bytes; retried while the device is busy."""
        for attempt in range(self.busy_retries + 1):
            self._seq = (self._seq + 1) % 256
            command = build(self._seq)
            await self.client.write_gatt_char(p.COMMAND_UUID, command, response=True)
            status = await self._await_status(self._seq, command[1])
            if status.result != p.Result.BUSY or attempt == self.busy_retries:
                break
            await asyncio.sleep(self.busy_delay)
        if status.result != p.Result.OK:
            raise DisplayError(status)
        return status

    async def clear(self):
        return await self.send(p.clear)

    async def commit(self, full=False):
        return await self.send(lambda seq: p.commit(seq, full))

    async def lines(self, orientation, lines, start_row=0):
        for command in p.page(0, orientation, lines, start_row):
            await self.send(lambda seq, c=command: c[:2] + bytes((seq,)) + c[3:])

    async def write_data(self, data):
        packet = min(self.client.mtu_size - 3, p.MAX_COMMAND)
        for part in p.data_packets(data, packet):
            await self.client.write_gatt_char(p.DATA_UUID, part, response=False)

    async def block(self, block):
        await self.send(
            lambda seq: p.begin(seq, block.x, block.y, block.width, block.height, block.encoding, block.data)
        )
        await self.write_data(block.data)
        return await self.send(p.end)

    async def frame(self, native):
        """Sends a whole native frame; commit() shows it."""
        for block in p.frame_blocks(native):
            await self.block(block)
