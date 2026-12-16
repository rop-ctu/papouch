
import asyncio
import logging
import random
import warnings
from contextlib import suppress

from typing import Any, Awaitable, Callable, List, Optional
from papouch.error import QuidoError
from papouch.info import QuidoInfo


log = logging.getLogger()


class _InputChangeCallbacks:
    _input_change_cb: Optional[Callable[[List[bool]], Awaitable[None]]] = None

    def set_input_change_cb(self, cb: Callable[[List[bool]], Awaitable[None]]):
        if self._input_change_cb is not None:
            raise QuidoError("Input change handler already set")
        self._input_change_cb = cb

    def clear_input_change_cb(self):
        self._input_change_cb = None


class _QuidoStream(_InputChangeCallbacks):
    """Shared Spinel 66 protocol for asyncio stream transports."""

    def __init__(self, timeout: float):
        self.timeout = timeout
        self.reader = None
        self.writer = None
        self._recv_task = None
        self._command_lock = asyncio.Lock()
        self._reply = None

    async def connect(self):
        """Open the transport and start listening for replies and notifications."""
        async with self._command_lock:
            if self.writer is not None and not self.writer.is_closing():
                return
            await self.close()
            try:
                self.reader, self.writer = await asyncio.wait_for(
                    self._open_stream(), timeout=self.timeout)
            except Exception as e:
                raise QuidoError(f"Unable to connect: {e!r}") from e

            self._recv_task = asyncio.create_task(self._recv(self.reader, self.writer))

    def _deliver_reply(self, reply):
        if self._reply is not None and not self._reply.done():
            self._reply.set_result(reply)

    async def _recv(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter):
        try:
            while True:
                frame = await reader.readuntil(b'\r')
                log.debug("Quido read:  %s", frame)
                msg = frame[:-1].decode()
                if len(msg) < 4 or not msg.startswith("*B"):
                    continue
                if not self._process_unsolicited_msg(msg):
                    self._deliver_reply(msg)
        except asyncio.IncompleteReadError:
            self._deliver_reply(QuidoError("Quido connection closed"))
            writer.close()
        except (OSError, UnicodeError, asyncio.LimitOverrunError) as e:
            self._deliver_reply(QuidoError(f"Failed to read from Quido: {e}"))
            writer.close()

    def _process_unsolicited_msg(self, msg: str) -> bool:
        if msg[3] == "D":
            states = msg[4:].replace(" ", "")
            if self._input_change_cb is not None and states and all(v in "HL" for v in states):
                inputs = [v == "H" for v in states]
                log.debug("Input change notification: %s", inputs)
                asyncio.create_task(self._input_change_cb(inputs))
            return True
        return msg[3] == "E"  # Unsolicited continuous measurements.

    async def _cmd(self, inst, data=b'', adr=b'$'):
        # Spinel 66 replies have no command ID, so only one command may be in flight.
        async with self._command_lock:
            writer = self.writer
            if writer is None or writer.is_closing():
                raise QuidoError("No active connection")

            msg = b'*B' + adr + inst + data + b'\r'
            log.debug("Quido write: %s", msg)
            reply = self._reply = asyncio.get_running_loop().create_future()

            async def exchange():
                writer.write(msg)
                await writer.drain()
                return await reply

            try:
                response = await asyncio.wait_for(exchange(), timeout=self.timeout)
                if isinstance(response, QuidoError):
                    raise response
                return response
            except (asyncio.TimeoutError, asyncio.CancelledError, OSError) as e:
                # Do not let a late reply get matched to a later command.
                await self.close()
                if isinstance(e, asyncio.CancelledError):
                    raise
                if isinstance(e, asyncio.TimeoutError):
                    raise QuidoError(f"Timeout while executing {msg!r}") from e
                raise QuidoError(f"Failed to execute {msg!r}: {e}") from e
            finally:
                self._reply = None

    async def close(self):
        """Close the connection and stop the background reader."""
        writer, recv_task = self.writer, self._recv_task
        self.reader = self.writer = self._recv_task = None
        if writer is not None:
            self._deliver_reply(QuidoError("Quido connection closed"))
            recv_task.cancel()
            writer.close()
            await asyncio.gather(recv_task, return_exceptions=True)
            with suppress(OSError):
                await writer.wait_closed()

    def check_reponse(self, resp, adr=b'$'):
        if adr == b'$':
            return len(resp) > 3 and resp[3] == '0'
        else:
            return len(resp) > 3 and resp[3] == '0' and resp[2].encode() == adr

    async def reset(self, adr=b'$'):
        inst = b'RE'
        recv = await self._cmd(inst, adr=adr)

        if self.check_reponse(recv, adr):
            return True
        else:
            log.error("Unable reset, response: %s", recv)
            return None

    async def _read_info_payload(self, adr: bytes) -> Optional[str]:
        recv = await self._cmd(b'?', adr=adr)
        if not self.check_reponse(recv, adr):
            log.error("Unable to read device information, response: %s", recv)
            return None
        return recv[4:]

    async def get_info(self, adr=b'$') -> Optional[QuidoInfo]:
        """Read and parse device information, retaining the original reply payload."""
        raw = await self._read_info_payload(adr)
        return QuidoInfo.from_raw_name_and_version(raw) if raw is not None else None

    async def get_name(self, adr=b'$') -> Optional[List[str]]:
        """Deprecated: use get_info() for structured device information."""
        warnings.warn("get_name() is deprecated; use get_info() instead",
                      DeprecationWarning, stacklevel=2)
        raw = await self._read_info_payload(adr)
        return [field.strip() for field in raw.split(';')] if raw is not None else None

    async def get_temperature(self, n=1, adr=b'$'):
        inst = b'TR'
        data = as_bytes(n)
        recv = await self._cmd(inst, data, adr=adr)

        if self.check_reponse(recv, adr):
            try:
                return float(recv[4:-1])
            except ValueError:
                raise QuidoError(f"Failed to parse temperature from: {recv}")
        else:
            log.error("Unable to read temperature, response: %s", recv)
            return None

    async def set_output(self, n, state, duration=None, adr=b'$') -> bool:
        if duration is None:
            inst = b'OS'
            data = as_bytes(n) + b'H' if state else as_bytes(n) + b'L'
        else:
            inst = b'OT'
            data = as_bytes(n) + b'H' if state else as_bytes(n) + b'L'
            data += as_bytes(int(duration*2))
        recv = await self._cmd(inst, data, adr=adr)

        if self.check_reponse(recv, adr):
            return True
        else:
            log.error("Unable to set output, response: %s", recv)
            return False

    async def get_output(self, n, adr=b'$') -> bool:
        inst = b'OR'
        data = as_bytes(n)
        recv = await self._cmd(inst, data, adr=adr)

        if self.check_reponse(recv, adr):
            return True if recv[4] == 'H' else False
        else:
            log.error("Unable to get output, response: %s", recv)
            return False

    async def get_input(self, n, adr=b'$') -> bool:
        inst = b'IR'
        data = as_bytes(n)
        recv = await self._cmd(inst, data, adr=adr)

        if self.check_reponse(recv, adr):
            return True if recv[4] == 'H' else False
        else:
            log.error("Unable to get input, response: %s", recv)
            return False

    async def set_change_reporting(self, enabled: bool, adr=b'$') -> bool:
        value = b'1' if enabled else b'0'
        recv = await self._cmd(b'IS', value, adr=adr)
        if self.check_reponse(recv, adr):
            return True
        else:
            log.error("Failed to set change reporting, response: %s", recv)
            return False


class QuidoUSB(_QuidoStream):
    """Async Quido client over a USB serial device."""

    def __init__(self, port: str, baud: int = 115200, timeout: float = 5):
        super().__init__(timeout)
        self.port = port
        self.baudrate = baud

    async def _open_stream(self):
        import serial_asyncio

        return await serial_asyncio.open_serial_connection(
            url=self.port, baudrate=self.baudrate)


class QuidoETH(_QuidoStream):
    """Async Quido client over the device's Spinel TCP port."""

    def __init__(self, host: str, port: int = 1001, timeout: float = 5):
        super().__init__(timeout)
        self.host = host
        self.port = port

    async def _open_stream(self):
        return await asyncio.open_connection(self.host, self.port)


class QuidoDummy(_InputChangeCallbacks):
    """In-memory asyncio Quido with randomly sampled inputs and simulated outputs.

    ``input_interval`` is the number of seconds between input samples. Supply a
    ``seed`` to make the random samples reproducible. Channels are one-based.
    """

    def __init__(self, inputs: int = 4, outputs: int = 4, *,
                 input_interval: float = 1.0, seed: Optional[int] = None):
        if inputs < 0 or outputs < 0:
            raise ValueError("Input and output counts must not be negative")
        if not input_interval > 0:
            raise ValueError("Input interval must be positive")
        self._info = QuidoInfo(name=f"Quido Dummy {inputs}/{outputs}",
                               inputs=inputs, outputs=outputs)
        self._random = random.Random(seed)
        self._input_interval = input_interval
        self._inputs: List[bool] = []
        self._outputs = [False] * outputs
        self._pulses: dict[int, asyncio.TimerHandle] = {}
        self._sample_task: Optional[asyncio.Task] = None
        self._report_changes = False

    async def connect(self):
        """Start the simulator without opening a socket or serial port."""
        if self._sample_task is None:
            self._inputs = self._random_inputs()
            self._sample_task = asyncio.create_task(self._sample_inputs())

    async def close(self):
        """Stop generating input changes and clear any pending output pulses."""
        task, self._sample_task = self._sample_task, None
        self._report_changes = False
        self._reset_outputs()
        if task is not None and task is not asyncio.current_task():
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    def _require_connection(self):
        if self._sample_task is None:
            raise QuidoError("No active connection")

    def _random_inputs(self) -> List[bool]:
        return [bool(self._random.getrandbits(1)) for _ in range(self._info.inputs)]

    async def _sample_inputs(self):
        while self._sample_task is asyncio.current_task():
            await asyncio.sleep(self._input_interval)
            states = self._random_inputs()
            changed = states != self._inputs
            self._inputs = states
            if changed and self._report_changes and self._input_change_cb is not None:
                try:
                    await self._input_change_cb(states.copy())
                except Exception:
                    log.exception("Dummy input change callback failed")

    def _reset_outputs(self):
        for pulse in self._pulses.values():
            pulse.cancel()
        self._pulses.clear()
        self._outputs = [False] * self._info.outputs

    async def reset(self, adr=b'$') -> bool:
        """Reset all simulated outputs to low."""
        self._require_connection()
        self._reset_outputs()
        return True

    async def get_info(self, adr=b'$') -> QuidoInfo:
        """Return the configured model and channel counts."""
        self._require_connection()
        return QuidoInfo(name=self._info.name, inputs=self._info.inputs,
                         outputs=self._info.outputs)

    async def get_name(self, adr=b'$') -> List[str]:
        """Deprecated: use get_info() for structured device information."""
        warnings.warn("get_name() is deprecated; use get_info() instead",
                      DeprecationWarning, stacklevel=2)
        return [(await self.get_info(adr)).name, ""]

    async def get_temperature(self, n: int = 1, adr=b'$') -> Optional[float]:
        """Return a random room temperature in Celsius from sensor 1."""
        self._require_connection()
        return round(self._random.uniform(18.0, 26.0), 2) if n == 1 else None

    async def get_input(self, n: int, adr=b'$') -> bool:
        """Read the most recent random sample for an input channel."""
        self._require_connection()
        return 1 <= n <= len(self._inputs) and self._inputs[n - 1]

    async def get_output(self, n: int, adr=b'$') -> bool:
        """Read the current state of a simulated output."""
        self._require_connection()
        return 1 <= n <= len(self._outputs) and self._outputs[n - 1]

    async def set_output(self, n: int, state: bool, duration: Optional[float] = None,
                         adr=b'$') -> bool:
        """Set an output; for a timed write, flip it when the pulse expires."""
        self._require_connection()
        if not 1 <= n <= len(self._outputs) or (duration is not None and not 0 < duration):
            return False
        previous_pulse = self._pulses.pop(n, None)
        if previous_pulse is not None:
            previous_pulse.cancel()
        self._outputs[n - 1] = bool(state)
        if duration is not None:
            self._pulses[n] = asyncio.get_running_loop().call_later(
                duration, self._end_pulse, n, not state)
        return True

    def _end_pulse(self, n: int, state: bool):
        self._pulses.pop(n, None)
        self._outputs[n - 1] = state

    async def set_change_reporting(self, enabled: bool, adr=b'$') -> bool:
        """Enable or disable callbacks for changes in sampled inputs."""
        self._require_connection()
        self._report_changes = enabled
        return True


def parse_automatic_reply(recv, n):
    recv = recv[5:]
    return True if recv[n-1] == 'H' else False

def as_bytes(val: Any):
    return str(val).encode()
