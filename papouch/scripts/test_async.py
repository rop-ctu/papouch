
import asyncio
import logging
import argparse
from ..error import QuidoError
from ..quido_async import QuidoDummy, QuidoETH, QuidoUSB
from .common import add_connection_arguments


def parse_cmdl_arguments():
    """
    Parses command line arguments for the quido_test application.
    """
    # Create the ArgumentParser object
    parser = argparse.ArgumentParser("quido-async-test")

    connections = add_connection_arguments(parser)
    connections.add_argument("--dummy", action="store_true",
                             help="Run against a simulated Quido without hardware")

    parser.add_argument("--input", action="store_true",
                        help="Watch input edges until Ctrl+C without testing outputs")
    parser.add_argument("-i", "--inputs", type=int, default=4, help="Number of inputs [default: 4]")
    parser.add_argument("-o", "--outputs", type=int, default=4, help="Number of outputs [default: 4]")

    # Debug flag
    parser.add_argument("--debug", action="store_true", help="Enable debugging")

    # Parse the arguments
    args = parser.parse_args()
    return args


async def _watch_inputs(q, count: int):
    states = [await q.get_input(channel) for channel in range(1, count + 1)]

    async def on_change(snapshot: list[bool]):
        nonlocal states
        for channel, (before, after) in enumerate(zip(states, snapshot), 1):
            if before != after:
                edge = "rising" if after else "falling"
                print(f"Input({channel}): {edge} edge", flush=True)
        states = snapshot

    q.set_input_change_cb(on_change)
    try:
        if not await q.set_change_reporting(True):
            raise QuidoError("Quido rejected input change reporting")
        print("Watching input edges (Ctrl+C to stop)", flush=True)
        try:
            await asyncio.Event().wait()
        finally:
            try:
                await q.set_change_reporting(False)
            except QuidoError as e:
                logging.warning("Could not disable input change reporting: %s", e)
    finally:
        q.clear_input_change_cb()


async def run():
    args = parse_cmdl_arguments()

    if args.debug:
        logging.basicConfig(level='DEBUG')
    else:
        logging.basicConfig(level='INFO')

    if args.dummy:
        q = QuidoDummy(inputs=args.inputs, outputs=args.outputs)
    elif args.eth is not None:
        q = QuidoETH(args.eth, port=args.port)
    else:
        q = QuidoUSB(args.usb, baud=args.baud)
    await q.connect()
    try:
        if args.input:
            await _watch_inputs(q, args.inputs)
            return

        info = await q.get_info()
        if info is None:
            raise QuidoError("Unable to read device information")

        print("Name:           ", info.name)
        print("Version:        ", info.version)
        print("Temperature(1): ", await q.get_temperature(1), 'C')
        print()
        for i in range(args.inputs):
            val = await q.get_input(i+1)
            print("Input({}):        {}".format(i+1, val))

        for i in range(args.outputs):
            print(f"Output({i+1}):        True")
            await q.set_output(i+1, 1)
            await asyncio.sleep(0.5)
            print(f"Output({i+1}):        False")
            await q.set_output(i+1, 0)

        print()
        print("Setting all outputs to HIGH for 1 s")
        for i in range(args.outputs):
            await q.set_output(i+1, 1, 1)
    finally:
        await q.close()


def main():
    try:
        asyncio.run(run())
    except KeyboardInterrupt:
        pass
    except QuidoError as e:
        raise SystemExit(str(e)) from e


if __name__ == "__main__":
    main()
