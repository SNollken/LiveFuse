"""Runnable stub-server check for bridge.rcon (stdlib only)."""

from __future__ import annotations

import socket
import struct
import threading
import unittest

from bridge.rcon import RconError, RconClient


def _client_packet(req_id: int, p_type: int, body: bytes) -> bytes:
    """Framing emitted by RconClient: size excludes its own 4-byte field."""
    return struct.pack("<iii", len(body) + 10, req_id, p_type) + body + b"\x00\x00"


def _server_packet(req_id: int, p_type: int, body: bytes) -> bytes:
    """Framing returned to RconClient: size excludes its own 4-byte field."""
    return struct.pack("<iii", len(body) + 10, req_id, p_type) + body + b"\x00\x00"


def _recv_exact(conn: socket.socket, size: int) -> bytes:
    data = bytearray()
    while len(data) < size:
        chunk = conn.recv(size - len(data))
        if not chunk:
            raise ConnectionError("closed")
        data.extend(chunk)
    return bytes(data)


def _read_client_packet(conn: socket.socket) -> tuple[int, int, bytes]:
    size = struct.unpack("<i", _recv_exact(conn, 4))[0]
    raw = _recv_exact(conn, size)
    req_id, p_type = struct.unpack("<ii", raw[:8])
    return req_id, p_type, raw[8:-2]


class _StubServer(threading.Thread):
    def __init__(self, *, auth_ok: bool = True) -> None:
        super().__init__(daemon=True)
        self.auth_ok = auth_ok
        self.listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(1)
        self.port = self.listener.getsockname()[1]
        self.auth_packet: tuple[int, int, bytes] | None = None
        self.command_packet: tuple[int, int, bytes] | None = None

    def run(self) -> None:
        try:
            conn, _ = self.listener.accept()
        except OSError:
            return
        with conn:
            conn.settimeout(2)
            self.auth_packet = _read_client_packet(conn)
            auth_id = self.auth_packet[0] if self.auth_ok else -1
            conn.sendall(_server_packet(auth_id, 2, b""))
            if not self.auth_ok:
                return
            self.command_packet = _read_client_packet(conn)
            conn.sendall(_server_packet(self.command_packet[0], 0, b"pong"))

    def stop(self) -> None:
        self.listener.close()


class RconClientTests(unittest.TestCase):
    def test_auth_command_close_and_host_allowlist(self) -> None:
        server = _StubServer()
        server.start()
        try:
            with RconClient("127.0.0.1", server.port, "pw", timeout=2.0) as client:
                self.assertEqual(client.command("ping"), "pong")
            server.join(timeout=2)
            self.assertFalse(server.is_alive())
            self.assertEqual(server.auth_packet, (1, 3, b"pw"))
            self.assertEqual(server.command_packet, (2, 2, b"ping"))
        finally:
            server.stop()

        for host in ("example.com", "127.0.0.2"):
            with self.assertRaises(RconError):
                RconClient(host, 25575, "pw")

    def test_auth_failure(self) -> None:
        server = _StubServer(auth_ok=False)
        server.start()
        try:
            with self.assertRaisesRegex(RconError, "authentication failed"):
                RconClient("localhost", server.port, "bad", timeout=2.0).connect()
            server.join(timeout=2)
            self.assertFalse(server.is_alive())
        finally:
            server.stop()


if __name__ == "__main__":
    unittest.main()
