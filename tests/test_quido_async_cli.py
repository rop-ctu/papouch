import asyncio
import io
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import AsyncMock, Mock, call, patch

from papouch.scripts import test_async


class QuidoAsyncCLITest(unittest.IsolatedAsyncioTestCase):

    async def test_dummy_smoke_test_uses_simulated_channel_counts(self):
        stdout = io.StringIO()
        argv = ['quido-async-test', '--dummy', '--inputs', '2', '--outputs', '1']
        with patch('sys.argv', argv), redirect_stdout(stdout):
            await test_async.run()

        output = stdout.getvalue()
        self.assertIn('Quido Dummy 2/1', output)
        self.assertIn('Input(2):', output)
        self.assertIn('Output(1):', output)
        self.assertNotIn('Output(2):', output)

    def test_dummy_cannot_be_combined_with_a_hardware_transport(self):
        for transport, address in (('--usb', '/dev/ttyUSB0'), ('--eth', '127.0.0.1')):
            with self.subTest(transport=transport):
                argv = ['quido-async-test', '--dummy', transport, address]
                with patch('sys.argv', argv), redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as exc:
                        test_async.parse_cmdl_arguments()
                self.assertEqual(exc.exception.code, 2)

    async def test_input_mode_prints_each_edge_without_writing_outputs(self):
        q = Mock(connect=AsyncMock(), close=AsyncMock(),
                 get_input=AsyncMock(side_effect=[False, True]))
        enabled = asyncio.Event()

        async def change_reporting(value):
            if value:
                enabled.set()
            return True

        q.set_change_reporting = AsyncMock(side_effect=change_reporting)
        stdout = io.StringIO()
        argv = ['quido-async-test', '--eth', '127.0.0.1', '--input', '--inputs', '2']
        with patch('sys.argv', argv), patch.object(test_async, 'QuidoETH', return_value=q), \
                redirect_stdout(stdout):
            task = asyncio.create_task(test_async.run())
            try:
                await asyncio.wait_for(enabled.wait(), 1)
                on_change = q.set_input_change_cb.call_args.args[0]
                await on_change([True, False])
                await on_change([True, False])
                await on_change([False, True])
            finally:
                task.cancel()
                with self.assertRaises(asyncio.CancelledError):
                    await task

        self.assertEqual(stdout.getvalue().splitlines(), [
            'Watching input edges (Ctrl+C to stop)',
            'Input(1): rising edge',
            'Input(2): falling edge',
            'Input(1): falling edge',
            'Input(2): rising edge',
        ])
        self.assertEqual(q.get_input.await_args_list, [call(1), call(2)])
        self.assertEqual(q.set_change_reporting.await_args_list, [call(True), call(False)])
        q.set_output.assert_not_called()
        q.clear_input_change_cb.assert_called_once_with()
        q.close.assert_awaited_once_with()
