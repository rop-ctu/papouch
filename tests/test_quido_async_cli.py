import asyncio
import io
import unittest
from contextlib import redirect_stdout
from unittest.mock import AsyncMock, Mock, call, patch

from papouch.scripts import test_async


class QuidoAsyncCLITest(unittest.IsolatedAsyncioTestCase):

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
