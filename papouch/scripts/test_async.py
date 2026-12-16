
import asyncio
import logging
import argparse
from ..quido_async import QuidoETH, QuidoUSB
from .common import add_connection_arguments


def parse_cmdl_arguments():
    """
    Parses command line arguments for the quido_test application.
    """
    # Create the ArgumentParser object
    parser = argparse.ArgumentParser("quido-async-test")

    add_connection_arguments(parser)

    parser.add_argument("-i", "--inputs", type=int, default=4, help="Number of inputs [default: 4]")
    parser.add_argument("-o", "--outputs", type=int, default=4, help="Number of outputs [default: 4]")

    # Debug flag
    parser.add_argument("--debug", action="store_true", help="Enable debugging")

    # Parse the arguments
    args = parser.parse_args()
    return args


async def run():
    args = parse_cmdl_arguments()

    if args.debug:
        logging.basicConfig(level='DEBUG')
    else:
        logging.basicConfig(level='INFO')

    q = (QuidoETH(args.eth, port=args.port) if args.eth is not None
         else QuidoUSB(args.usb, baud=args.baud))
    await q.connect()
    try:
        name = await q.get_name()

        print("Name:           ", name[0])
        print("Version:        ", name[1])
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
    asyncio.run(run())


if __name__ == "__main__":
    main()
