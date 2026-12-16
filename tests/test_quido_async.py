import asyncio
import unittest

from papouch import QuidoError, QuidoInfo
from papouch.quido_async import QuidoETH


class QuidoETHTest(unittest.IsolatedAsyncioTestCase):

    async def open_connection(self, timeout=1):
        accepted = asyncio.get_running_loop().create_future()
        server = await asyncio.start_server(
            lambda reader, writer: accepted.set_result((reader, writer)),
            '127.0.0.1', 0)
        self.addAsyncCleanup(server.wait_closed)
        self.addCleanup(server.close)

        quido = QuidoETH('127.0.0.1', port=server.sockets[0].getsockname()[1],
                         timeout=timeout)
        self.addAsyncCleanup(quido.close)
        await quido.connect()
        reader, writer = await asyncio.wait_for(accepted, 1)

        async def close_peer():
            writer.close()
            await writer.wait_closed()

        self.addAsyncCleanup(close_peer)
        return quido, reader, writer

    async def test_input_notifications_interleaved_with_command_replies(self):
        quido, reader, writer = await self.open_connection()
        changes = asyncio.Queue()
        quido.set_input_change_cb(changes.put)

        reporting = asyncio.create_task(quido.set_change_reporting(True))
        self.assertEqual(await asyncio.wait_for(reader.readuntil(b'\r'), 1), b'*B$IS1\r')
        writer.write(b'*B10\r')
        self.assertTrue(await reporting)

        output = asyncio.create_task(quido.set_output(2, True))
        self.assertEqual(await asyncio.wait_for(reader.readuntil(b'\r'), 1), b'*B$OS2H\r')
        writer.write(b'0\r*B\r*B1E 99\r*B1D HLHLH ')
        await writer.drain()
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(changes.get(), 0.02)
        writer.write(b'LH\r*B10\r*B1D LL\r')

        self.assertTrue(await output)
        self.assertEqual(await asyncio.wait_for(changes.get(), 1),
                         [True, False, True, False, True, False, True])
        self.assertEqual(await asyncio.wait_for(changes.get(), 1), [False, False])

    async def test_get_info_preserves_original_payload(self):
        quido, reader, writer = await self.open_connection()
        pending = asyncio.create_task(quido.get_info(adr=b'1'))
        self.assertEqual(await asyncio.wait_for(reader.readuntil(b'\r'), 1), b'*B1?\r')
        payload = ' Quido ETH 10/1;  v0254.03.35 '
        writer.write(b'*B10' + payload.encode() + b'\r')
        self.assertEqual(await pending, QuidoInfo(
            name='Quido ETH 10/1', inputs=10, outputs=1, version='v0254.03.35', raw=payload))

    async def test_commands_are_serialized(self):
        quido, reader, writer = await self.open_connection()
        first = asyncio.create_task(quido.get_input(1))
        self.assertEqual(await asyncio.wait_for(reader.readuntil(b'\r'), 1), b'*B$IR1\r')
        second = asyncio.create_task(quido.get_input(2))
        with self.assertRaises(asyncio.TimeoutError):
            await asyncio.wait_for(reader.readuntil(b'\r'), 0.02)
        writer.write(b'*B10H\r')
        self.assertTrue(await first)
        self.assertEqual(await asyncio.wait_for(reader.readuntil(b'\r'), 1), b'*B$IR2\r')
        writer.write(b'*B10L\r')
        self.assertFalse(await second)

    async def test_peer_disconnect_interrupts_pending_command(self):
        quido, reader, writer = await self.open_connection(timeout=5)
        command = asyncio.create_task(quido.get_input(1))
        await asyncio.wait_for(reader.readuntil(b'\r'), 1)
        writer.close()
        with self.assertRaisesRegex(QuidoError, 'Quido connection closed'):
            await asyncio.wait_for(command, 1)

    async def test_timeout_closes_stream(self):
        quido, reader, _ = await self.open_connection()
        quido.timeout = 0.02
        with self.assertRaisesRegex(QuidoError, 'Timeout while executing'):
            await quido.get_input(1)
        self.assertEqual(await asyncio.wait_for(reader.read(), 1), b'*B$IR1\r')
        with self.assertRaisesRegex(QuidoError, 'No active connection'):
            await quido.get_input(1)
