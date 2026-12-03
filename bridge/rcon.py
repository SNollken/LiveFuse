"""Minimal stdlib RCON client for loopback-only Minecraft bridges."""

from __future__ import annotations

import socket
import struct

SERVERDATA_RESPONSE_VALUE = 0
SERVERDATA_EXECCOMMAND = 2
SERVERDATA_AUTH_RESPONSE = 2
SERVERDATA_AUTH = 3

_ALLOWED_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})
_AUTH_ID = 1
_TERMINATOR = b"\x00\x00"
_MAX_PACKET_SIZE = 4 * 1024 * 1024  # ponytail: generous cap; tighten if protocol abuse observed


class RconError(Exception):
    """Raised for RCON protocol, transport, or configuration errors."""


class RconClient:
    def __init__(
        self, host: str, port: int, password: str, timeout: float = 5.0
    ) -> None:
        if host not in _ALLOWED_HOSTS:
            raise RconError("RCON host must be 127.0.0.1, localhost or ::1")
        if type(port) is not int or not 1 <= port <= 65535:
            raise RconError("RCON port must be an integer in 1-65535")
        if not isinstance(password, str):
            raise RconError("RCON password must be a string")
        try:
            timeout = float(timeout)
        except (TypeError, ValueError) as exc:
            raise RconError("RCON timeout must be a positive number") from exc
        if timeout <= 0:
            raise RconError("RCON timeout must be a positive number")

        self.host = host
        self.port = port
        self.timeout = timeout
        self._password = password
        self._sock: socket.socket | None = None
        self._authenticated = False
        self._req_id = _AUTH_ID

    @staticmethod
    def _pack(req_id: int, p_type: int, body: bytes) -> bytes:
        return (
            struct.pack("<iii", len(body) + 10, req_id, p_type)
            + body
            + _TERMINATOR
        )

    @staticmethod
    def _recv_exact(sock: socket.socket, size: int) -> bytes:
        data = bytearray()
        while len(data) < size:
            chunk = sock.recv(size - len(data))
            if not chunk:
                raise RconError("RCON connection closed")
            data.extend(chunk)
        return bytes(data)

    def _read_packet(self, sock: socket.socket) -> tuple[int, int, bytes]:
        try:
            size = struct.unpack("<i", self._recv_exact(sock, 4))[0]
            if size < 10 or size > _MAX_PACKET_SIZE:
                raise RconError("invalid RCON packet size")
            raw = self._recv_exact(sock, size)
        except OSError as exc:
            raise RconError("RCON socket error") from exc
        if raw[-2:] != _TERMINATOR:
            raise RconError("malformed RCON packet")
        req_id, p_type = struct.unpack("<ii", raw[:8])
        return req_id, p_type, raw[8:-2]

    def _send(self, req_id: int, p_type: int, body: bytes) -> None:
        if self._sock is None:
            raise RconError("RCON client is not connected")
        try:
            self._sock.sendall(self._pack(req_id, p_type, body))
        except OSError as exc:
            raise RconError("RCON socket error") from exc

    def _next_id(self) -> int:
        self._req_id += 1
        return self._req_id

    def connect(self) -> None:
        if self._sock is not None:
            return
        if self.host not in _ALLOWED_HOSTS:
            raise RconError("RCON host must be 127.0.0.1, localhost or ::1")

        family = socket.AF_INET6 if self.host == "::1" else socket.AF_INET
        try:
            sock = socket.socket(family, socket.SOCK_STREAM)
            sock.settimeout(self.timeout)
            sock.connect((self.host, self.port))
        except OSError as exc:
            raise RconError("RCON connection failed") from exc

        try:
            sock.sendall(
                self._pack(_AUTH_ID, SERVERDATA_AUTH, self._password.encode("utf-8"))
            )
            while True:
                req_id, p_type, _ = self._read_packet(sock)
                if p_type == SERVERDATA_RESPONSE_VALUE:
                    continue
                if p_type != SERVERDATA_AUTH_RESPONSE:
                    raise RconError("unexpected RCON packet during authentication")
                if req_id == -1:
                    raise RconError("RCON authentication failed")
                if req_id != _AUTH_ID:
                    raise RconError("unexpected RCON auth response id")
                break
        except BaseException:
            sock.close()
            raise

        self._sock = sock
        self._authenticated = True
        self._req_id = _AUTH_ID

    def command(self, cmd: str) -> str:
        if self._sock is None or not self._authenticated:
            raise RconError("RCON client is not connected")
        if not isinstance(cmd, str):
            raise RconError("RCON command must be a string")

        req_id = self._next_id()
        self._send(req_id, SERVERDATA_EXECCOMMAND, cmd.encode("utf-8"))

        # ponytail: one RESPONSE_VALUE per command; add a sentinel-id read loop
        # only if multi-packet command output becomes necessary.
        while True:
            resp_id, p_type, body = self._read_packet(self._sock)
            if p_type == SERVERDATA_AUTH_RESPONSE:
                self.close()
                raise RconError("RCON authentication lost")
            if p_type == SERVERDATA_RESPONSE_VALUE:
                if resp_id != req_id:
                    continue  # stale/other response; ponytail covers multi-packet
                return body.decode("utf-8", "replace").strip("\x00")
            raise RconError("unexpected RCON response")

    def close(self) -> None:
        sock = self._sock
        self._sock = None
        self._authenticated = False
        if sock is not None:
            try:
                sock.close()
            except OSError:
                pass

    def __enter__(self) -> RconClient:
        self.connect()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()
