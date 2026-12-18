import logging
from typing import Any, List, Optional
import socket
import warnings

from papouch.error import QuidoError
from papouch.info import QuidoInfo

log = logging.getLogger()


# b'0\r*B10Quido ETH 4/4; v0254.03.35; f66 97; t1\r'


class Quido(object):
    def __init__(self):
        self.connection = "none"

    def connect_tcp(self, ip: str, port: int = 1001):
        self.connection = "tcp"
        self.tcp_ip = ip
        self.tcp_port = port
        self.socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.socket.connect((self.tcp_ip, self.tcp_port))
        self._tcp_rx = bytearray()
        self.cmd = self.__cmd_tcp
        self.recv = self.__recv_tcp
        self.cmd(b"IS", b"0")  # disable sending changes
        log.debug("Connected to tcp ip: %s port: %s", self.tcp_ip, self.tcp_port)

    def __cmd_tcp(
        self, inst: bytes, data: bytes = b"", adr: bytes = b"$", buff: int = 1000
    ) -> bytes:
        msg = b"*B" + adr + inst + data + b"\r"
        self.socket.sendall(msg)
        log.debug("Cmd send: %s", msg)
        recv = self.__recv_tcp(buff)
        return recv

    def __recv_tcp(self, buff: int = 1000) -> bytes:
        while b"\r" not in self._tcp_rx:
            chunk = self.socket.recv(buff)
            if not chunk:
                raise QuidoError("TCP connection closed", bytes(self._tcp_rx))
            self._tcp_rx.extend(chunk)

        i = self._tcp_rx.index(b"\r")
        recv = bytes(self._tcp_rx[: i + 1])
        del self._tcp_rx[: i + 1]

        log.debug("Cmd recv: %s", recv)
        return recv

    def connect_usb(self, dev: str, baud: int = 115200):
        import serial

        self.connection = "serial"
        self.dev = dev
        self.baud = baud
        self.ser = serial.Serial(self.dev, self.baud)
        self.cmd = self.__cmd_serial
        self.recv = self.__recv_serial
        log.debug("Connected to serial dev: %s baud: %d", self.dev, self.baud)

    def __cmd_serial(
        self, inst: bytes, data: bytes = b"", adr: bytes = b"$", buff: int = 1000
    ) -> bytes:
        msg = b"*B" + adr + inst + data + b"\r"
        self.ser.write(msg)
        self.ser.flush()
        log.debug("Serial write: %s", msg)
        recv = self.__recv_serial()
        return recv

    def __recv_serial(self, buff=None) -> bytes:
        recv = read_util(self.ser)
        log.debug("Serial read: %s", recv)
        return recv

    def check_reponse(self, resp) -> bool:
        return len(resp) > 3 and resp[3:4] == b"0"

    def reset(self) -> bool:
        inst = b"RE"
        recv = self.cmd(inst)

        if self.check_reponse(recv):
            return True
        else:
            raise QuidoError("Unable to reset", recv)

    def _read_info_payload(self) -> str:
        recv = self.cmd(b"?")
        if not self.check_reponse(recv):
            raise QuidoError("Unable to read device information", recv)
        return recv[4:].rstrip(b"\r").decode("utf-8")

    def get_info(self) -> QuidoInfo:
        """Read and parse device information, retaining the original reply payload."""
        return QuidoInfo.from_raw_name_and_version(self._read_info_payload())

    def get_name(self) -> List[str]:
        """Deprecated: use get_info() for structured device information."""
        warnings.warn("get_name() is deprecated; use get_info() instead",
                      DeprecationWarning, stacklevel=2)
        return [field.strip() for field in self._read_info_payload().split(";")]

    def get_temperature(self, n=1) -> float:
        inst = b"TR"
        data = as_bytes(n)
        recv = self.cmd(inst, data)

        if self.check_reponse(recv):
            return float(recv[4:-2])
        else:
            raise QuidoError("Failed to read temperature", recv)

    def set_output(self, n: int, state: bool, duration: Optional[int] = None) -> bool:
        if duration is None:
            inst = b"OS"
            data = as_bytes(n) + b"H" if state else as_bytes(n) + b"L"
        else:
            inst = b"OT"
            data = as_bytes(n) + b"H" if state else as_bytes(n) + b"L"
            data += as_bytes(int(duration * 2))
        recv = self.cmd(inst, data)

        if self.check_reponse(recv):
            return True
        else:
            raise QuidoError(f"Failed to set output {n} to {state}", recv)

    def get_output(self, n: int) -> bool:
        inst = b"OR"
        data = as_bytes(n)
        recv = self.cmd(inst, data)

        if self.check_reponse(recv):
            return True if recv[4] == "H" else False
        else:
            raise QuidoError(f"Failed to get output {n}", recv)

    def get_input(self, n: int) -> bool:
        inst = b"IR"
        data = as_bytes(n)
        recv = self.cmd(inst, data)

        if self.check_reponse(recv):
            return True if recv[4] == "H" else False
        else:
            raise QuidoError(f"Failed to get input {n}", recv)

    def wait_for_edge(self, n: int, timeout: Optional[float] = None) -> bool:
        v0 = self.get_input(n)
        v1 = v0

        recv = self.cmd(b"IS", b"1")
        if not self.check_reponse(recv):
            raise QuidoError("IS1 command failed", recv)

        while v1 == v0:
            recv = self.recv()

            if self.check_reponse(recv):
                raise QuidoError("Wrong reply", recv)
            else:
                v1 = get_val_is(recv, n)

        recv = self.cmd(b"IS", b"0")
        if not self.check_reponse(recv):
            raise QuidoError("IS0 command failed", recv)

        return v1


def get_val_is(recv, n: int) -> bool:
    recv = recv[5:]
    return True if recv[n - 1] == "H" else False


def read_util(ser, eol: bytes = b"\r") -> bytes:
    buffer = bytearray()
    while True:
        one_byte = ser.read(1)
        if one_byte == eol:
            return bytes(buffer)
        else:
            buffer.extend(one_byte)


def as_bytes(val: Any) -> bytes:
    return str(val).encode()
