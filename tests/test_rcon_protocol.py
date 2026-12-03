"""Protocol tests for bridge.rcon using an injected fake socket (no real VPS)."""

import struct
import unittest
from unittest import mock

from bridge.rcon import RconClient, RconError


def packet(req_id, ptype, body):
    """Build one Source RCON packet: len, id, type, body, \\x00\\x00."""
    payload = body.encode("utf-8") if isinstance(body, str) else body
    return struct.pack("<iii", 10 + len(payload), req_id, ptype) + payload + b"\x00\x00"


def parse_packets(raw):
    """Split concatenated packets into (id, type, body, terminator)."""
    out = []
    offset = 0
    while offset + 4 <= len(raw):
        length = struct.unpack_from("<i", raw, offset)[0]
        if length < 10 or offset + length + 4 > len(raw):
            break
        req_id, ptype = struct.unpack_from("<ii", raw, offset + 4)
        out.append((
            req_id,
            ptype,
            bytes(raw[offset + 12:offset + length + 2]),
            bytes(raw[offset + length + 2:offset + length + 4]),
        ))
        offset += length + 4
    return out


class FakeSocket:
    """Minimal socket stand-in: sendall/recv/close/settimeout/connect."""

    def __init__(self, *responses):
        self.sent = bytearray()
        self._in = [bytearray(bytes(r)) for r in responses]
        self._idx = 0
        self.timeouts = []
        self.connect_args = None
        self.closed = False

    def settimeout(self, timeout):
        self.timeouts.append(timeout)

    def connect(self, address):
        self.connect_args = address

    def sendall(self, data):
        self.sent.extend(data)

    def recv(self, bufsize):
        if self._idx >= len(self._in):
            return b""
        current = self._in[self._idx]
        size = min(bufsize, len(current))
        chunk = bytes(current[:size])
        del current[:size]
        if not current:
            self._idx += 1
        return chunk

    def close(self):
        self.closed = True


class TestRconProtocol(unittest.TestCase):
    def test_01_auth_packet_and_positive_response(self):
        fake = FakeSocket(packet(1, 2, ""))
        with mock.patch("bridge.rcon.socket.socket", return_value=fake) as ctor:
            client = RconClient("127.0.0.1", 25575, "senha")
            client.connect()

        ctor.assert_called_once()
        self.assertEqual(fake.connect_args, ("127.0.0.1", 25575))
        packets = parse_packets(fake.sent)
        self.assertEqual(len(packets), 1)
        req_id, ptype, body, terminator = packets[0]
        self.assertGreater(req_id, 0)
        self.assertEqual(ptype, 3)
        self.assertEqual(body, b"senha")
        self.assertEqual(terminator, b"\x00\x00")
        self.assertIsNotNone(client._sock)

    def test_02_auth_response_id_minus_one_raises(self):
        fake = FakeSocket(packet(-1, 2, ""))
        with mock.patch("bridge.rcon.socket.socket", return_value=fake):
            with self.assertRaises(RconError):
                RconClient("127.0.0.1", 25575, "errada").connect()

        packets = parse_packets(fake.sent)
        self.assertEqual(len(packets), 1)
        self.assertEqual(packets[0][1], 3)

    def test_03_command_packet_and_response_without_terminator(self):
        fake = FakeSocket(packet(1, 2, ""), packet(2, 0, "Olá mundo"))
        with mock.patch("bridge.rcon.socket.socket", return_value=fake):
            client = RconClient("localhost", 25575, "senha")
            client.connect()
            result = client.command("say oi")

        self.assertEqual(result, "Olá mundo")
        packets = parse_packets(fake.sent)
        self.assertEqual([p[1] for p in packets], [3, 2])
        req_id, ptype, body, terminator = packets[1]
        self.assertGreater(req_id, 0)
        self.assertEqual(ptype, 2)
        self.assertEqual(body, b"say oi")
        self.assertEqual(terminator, b"\x00\x00")

    def test_04_timeout_passed_to_socket(self):
        fake = FakeSocket(packet(1, 2, ""))
        with mock.patch("bridge.rcon.socket.socket", return_value=fake):
            RconClient("127.0.0.1", 25575, "senha", timeout=7.5).connect()
        self.assertTrue(fake.timeouts)
        self.assertEqual(set(fake.timeouts), {7.5})

    def test_05_non_loopback_rejected_before_connect(self):
        with mock.patch("bridge.rcon.socket.socket") as ctor:
            with self.assertRaises(RconError):
                RconClient("8.8.8.8", 25575, "senha").connect()
        ctor.assert_not_called()

    def test_06_context_manager_closes_socket(self):
        fake = FakeSocket(packet(1, 2, ""))
        with mock.patch("bridge.rcon.socket.socket", return_value=fake):
            with RconClient("127.0.0.1", 25575, "senha") as client:
                self.assertIs(client._sock, fake)
                self.assertFalse(fake.closed)
            self.assertTrue(fake.closed)


if __name__ == "__main__":
    unittest.main()
