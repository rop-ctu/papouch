import asyncio
import unittest
from unittest.mock import Mock, patch

from papouch import QuidoError
from papouch.quido_async import QuidoDummy


class QuidoDummyTest(unittest.IsolatedAsyncioTestCase):

    async def test_reads_and_seed(self):
        first = QuidoDummy(inputs=3, outputs=2, seed=42)
        second = QuidoDummy(inputs=3, outputs=2, seed=42)
        for quido in (first, second):
            await quido.connect()
            self.addAsyncCleanup(quido.close)

        info = await first.get_info()
        self.assertEqual((info.name, info.inputs, info.outputs), ('Quido Dummy 3/2', 3, 2))
        inputs = [await first.get_input(n) for n in range(1, 4)]
        self.assertEqual(inputs, [await second.get_input(n) for n in range(1, 4)])
        self.assertIn(True, inputs)
        self.assertIn(False, inputs)
        temperatures = [await first.get_temperature() for _ in range(3)]
        self.assertEqual(temperatures, [await second.get_temperature() for _ in range(3)])
        self.assertGreater(len(set(temperatures)), 1)
        self.assertTrue(all(18 <= temperature <= 26 for temperature in temperatures))

    async def test_input_callbacks_report_changed_snapshots(self):
        quido = QuidoDummy(inputs=2, input_interval=0.01)
        samples = Mock(side_effect=[[False, True], [False, True], [True, False], [True, False]])
        changes = asyncio.Queue()

        async def changed(snapshot):
            await changes.put((snapshot, [await quido.get_input(n) for n in (1, 2)]))

        with patch.object(quido, '_random_inputs', samples):
            await quido.connect()
            try:
                quido.set_input_change_cb(changed)
                await quido.set_change_reporting(True)
                snapshot, readings = await asyncio.wait_for(changes.get(), 1)
                self.assertEqual(snapshot, [True, False])
                self.assertEqual(snapshot, readings)
                self.assertTrue(changes.empty())
            finally:
                await quido.close()
        with self.assertRaisesRegex(QuidoError, 'No active connection'):
            await quido.get_input(1)

    async def test_outputs_and_pulses(self):
        quido = QuidoDummy(outputs=2)
        await quido.connect()
        self.addAsyncCleanup(quido.close)
        self.assertFalse(await quido.get_output(1))
        self.assertTrue(await quido.set_output(1, True))
        self.assertTrue(await quido.get_output(1))
        self.assertFalse(await quido.set_output(3, True))

        self.assertTrue(await quido.set_output(2, True, duration=0.01))
        self.assertTrue(await quido.get_output(2))
        await asyncio.sleep(0.03)
        self.assertFalse(await quido.get_output(2))

        self.assertTrue(await quido.set_output(2, False, duration=0.01))
        self.assertTrue(await quido.reset())
        await asyncio.sleep(0.03)
        self.assertFalse(await quido.get_output(1))
        self.assertFalse(await quido.get_output(2))
