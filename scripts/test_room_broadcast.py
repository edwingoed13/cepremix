"""Room broadcast stays responsive when one listener is slow."""

import asyncio
import time
import unittest
from unittest.mock import patch

import main


class Socket:
    def __init__(self, delay=0):
        self.delay = delay
        self.messages = []
        self.sent_at = None
        self.closed = False
        self.active_sends = 0
        self.max_active_sends = 0

    async def send_json(self, payload):
        self.active_sends += 1
        self.max_active_sends = max(self.max_active_sends, self.active_sends)
        try:
            await asyncio.sleep(self.delay)
            self.messages.append(payload)
            self.sent_at = time.monotonic()
        finally:
            self.active_sends -= 1

    async def close(self, code):
        self.closed = True


class OrderedSockets(set):
    def __init__(self, *sockets):
        super().__init__(sockets)
        self.order = sockets

    def __iter__(self):
        return iter(self.order)


class BroadcastTests(unittest.TestCase):
    def test_slow_listener_does_not_block_others(self):
        async def check():
            slow, fast = Socket(delay=1), Socket()
            room = main.Room("test")
            room.connections = OrderedSockets(slow, fast)
            room.members = {slow: "slow", fast: "fast"}
            start = time.monotonic()
            with patch.object(main, "ROOM_WS_SEND_TIMEOUT", 0.05):
                await room.broadcast({"type": "state", "data": {}})
            self.assertLess(fast.sent_at - start, 0.04)
            self.assertEqual(len(fast.messages), 1)
            self.assertNotIn(slow, room.connections)
            self.assertTrue(slow.closed)
            self.assertIn(fast, room.connections)

        asyncio.run(check())

    def test_writes_to_one_socket_are_serialized(self):
        async def check():
            socket = Socket(delay=0.01)
            room = main.Room("test")
            room.connections.add(socket)
            await asyncio.gather(room.broadcast({"type": "a"}), room.broadcast({"type": "b"}))
            self.assertEqual(socket.max_active_sends, 1)
            self.assertEqual(len(socket.messages), 2)

        asyncio.run(check())


if __name__ == "__main__":
    unittest.main()
