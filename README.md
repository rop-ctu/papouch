# Library for Papouch Devices

This library provide python interface for the communication with the Papouch devices, namely the Quido family of IO modules. The library supports both ETH and USB variants, the RS232 was not tested. For now the library supports just the Quido over Spinel 66 protocol.

## Tools

This is a list of tools provided with the Papouch library that demonstrate the possibilities of the library. All tools provides help with `-h` or `--help` and debug mode with `--debug`.

 - **quido-cli** Command line interface for the Quido family of devices.
 - **quido-test** Test utility for the Quido device.
 - **quido-async-test** Async USB and Ethernet test utility for the Quido device.
 - **quido-list** List all devices on the network segment, prints out MAC and IP addresses.

## Usage

The following is the simplest example of the library in action.

``` python
from papouch import Quido

# initialize Quido USB
q = Quido()
q.connect_usb('/dev/ttyUSB0')

# get info about the device
info = q.get_info()
print(info.name)  # Quido USB 4/4

# set output
q.set_output(1, True) # => True

```

**quido-cli**

``` shell
quido-cli --conn usb:/dev/ttyUSB0 info
quido-cli --conn eth:192.168.1.254 seto 1H 2L 3T
quido-cli --conn eth:192.168.1.254 geto 1 2 3
quido-cli --conn eth:192.168.1.254 geti 1 2 3
quido-cli --conn eth:192.168.1.254 inst OR 1
```

**quido-list**

Broadcast discovery is sent across all active IPv4 interfaces automatically.

```sh
$ quido-list --help
usage: quido-list [-h] [-i INTERFACE] [-t TIMEOUT]

Discover Papouch Quido devices by UDP broadcast on network interfaces.

options:
  -h, --help            show this help message and exit
  -i, --interface INTERFACE
                        Limit discovery to one network interface (for example:
                        eno1)
  -t, --timeout TIMEOUT
                        Discovery timeout in seconds [default: 3.0]

Note: discovery uses Linux raw sockets (AF_PACKET). Run as root or grant
CAP_NET_RAW (for example via sudo).
```

Using `sudo` and venv does not work well so it is also possible to call the module directly, while in the root directory run:

```sh
sudo python -m papouch.scripts.list [-h] [-i IFACE] [-t TIMEOUT]
```


**quido-test**

``` shell
quido-test --usb /dev/ttyUSB0
quido-test --eth 192.168.1.254 --port 1001
```

**quido-async-test**

``` shell
quido-async-test --usb /dev/ttyUSB0
quido-async-test --eth 192.168.1.254 --port 1001
quido-async-test --dummy
```

Use `--dummy` instead of `--usb` or `--eth` to run without hardware. In dummy
mode, `--inputs` and `--outputs` configure the simulated channel counts.

Use `--input` to print rising and falling edges until Ctrl+C, without toggling
any outputs. Set `--inputs` to the number of input channels on your model
(default: 4) so the first notification can be compared with the startup readings.

``` shell
quido-async-test --eth 192.168.1.254 --input --inputs 4
quido-async-test --usb /dev/ttyUSB0 --input --inputs 4
quido-async-test --dummy --input
```

For Python asyncio code, `papouch.quido_async.QuidoETH(host, port=1001,
timeout=5)` has the same command and input-notification API as `QuidoUSB`:

```python
import asyncio
from papouch.quido_async import QuidoETH


async def main():
    quido = QuidoETH("192.168.1.254")
    await quido.connect()
    try:
        info = await quido.get_info()
        print(info)
    finally:
        await quido.close()


asyncio.run(main())
```

To receive device notifications, register an async callback with
`quido.set_input_change_cb(callback)` and await `quido.set_change_reporting(True)`.
The callback receives a list of booleans in input channel order, starting at
channel 1. If a command times out, call `connect()` again before sending another
command; the client closes the old stream rather than risk using a late reply.

`get_info()` is also available on the synchronous `Quido` client. For a reply
like `Quido USB 4/4; v0253.03.35; f66 97; t1`, the result has
`name="Quido USB 4/4"`, `inputs=4`, `outputs=4`, and `version="v0253.03.35"`.
`info.raw` holds the original reply text, including its whitespace, without
the Spinel header or carriage return. Pass that same text to
`QuidoInfo.from_raw_name_and_version(raw)` to parse it without a device. You can
also construct `QuidoInfo(name="Quido USB 4/4", inputs=4, outputs=4)` directly;
`version` and `raw` default to `None`. When a device reply omits the version,
`get_info()` returns `version=None`. `get_name()` is deprecated and kept for
compatibility.

### Simulating a Quido without hardware

Use `papouch.quido_async.QuidoDummy` in place of `QuidoUSB` or `QuidoETH`:

```python
from papouch.quido_async import QuidoDummy

quido = QuidoDummy(inputs=4, outputs=4, input_interval=0.5, seed=42)
await quido.connect()
try:
    print(await quido.get_input(1))
    print(await quido.get_temperature())
    await quido.set_output(1, True)
    assert await quido.get_output(1)
finally:
    await quido.close()
```

Inputs are sampled randomly at `input_interval` seconds (default: 1), and
`get_input()` returns the latest sample. Change reporting sends a full input
snapshot only when at least one channel changes. Temperatures are random;
outputs start low and reflect writes, including timed pulses. Omit `seed` for
non-reproducible samples.

## Library Reference

- `class papouch.Quido`

  - `.__init__()`
  - `.connect_tcp(ip, port=1001)`
  - `.connect_usb(dev, baud=115200)`
  - `.cmd(inst, data='', adr='$', buff=100)`
  - `.reset()`
  - `.get_info() => QuidoInfo`
  - `.get_name() => [...]` (deprecated)
  - `.get_temperature() => float`
  - `.set_output(n, state, duration=None) => bool`
  - `.get_output(n) => bool`
  - `.get_input(n) => bool`
  - `.connection => str`
  - `.wait_for_edge(n) => bool` returns True for raising edge and False for falling edge for given input.

- `class papouch.QuidoWeb`

  - `__init__(ip)`
  - `set_output(n, state, duration=None)`

## Installation

Dependencies:

 - [pyserial](https://pythonhosted.org/pyserial/)
 - [pyserial-asyncio](https://pypi.org/project/pyserial-asyncio/)
 - [requests](http://docs.python-requests.org/en/latest/)

Install for local development (editable mode):

``` shell
python -m pip install -e .
```

Install as a regular package:

``` shell
python -m pip install .
```

## ROS

In order to enable the ROS support clone this repository same as in the previous examples without using pip but inside the ROS workspace i.e:

``` shell
cs [ros/ssh] # your ros workspace
git clone http://gitlab.ciirc.cvut.cz/b635/papouch.git
cd papouch
sudo python setup.py install
catkin build
source devel/setup.sh
```

Then do the `catkin build` as normal in order to register the package. The ros node is then started with:

``` shell
rosrun papouch_ros quido_node --dev /dev/ttyACM0
```

Note that the quido device may appear under different name than `/dev/ttyACM0`. If you are using ETH version of the quido use the following command instead:

``` shell
rosrun papouch_ros quido_node --eth 192.168.1.2
```

Providing appropriate IP address of the device. The node then provides the following services:

- `~write_io` with the service description [papouch_ros/WriteIO](papouch_ros/srv/WriteIO.srv). Use to write outputs of the quido module. Multiple outputs can be written using single request.
