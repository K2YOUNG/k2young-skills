"""Deliver numeric hmsg references to a loaded Codex thread on the same host."""
import base64
import hashlib
import json
import os
import socket
import struct
from pathlib import Path


def _upgrade(sock, stream):
    key = base64.b64encode(os.urandom(16)).decode()
    request = ("GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\n"
               "Connection: Upgrade\r\nSec-WebSocket-Version: 13\r\n"
               f"Sec-WebSocket-Key: {key}\r\n\r\n")
    sock.sendall(request.encode())
    if b" 101 " not in stream.readline(4096):
        raise ValueError("Codex socket upgrade failed")
    accept = base64.b64encode(hashlib.sha1((key + "258EAFA5-E914-47DA-95CA-C5AB0DC85B11").encode()).digest())
    headers = {}
    while True:
        line = stream.readline(4096).strip()
        if not line:
            break
        name, _, value = line.partition(b":")
        headers[name.lower()] = value.strip()
    if headers.get(b"sec-websocket-accept") != accept:
        raise ValueError("Invalid Codex socket handshake")


def _rpc(sock, stream, number, method, params):
    # Only short, single-frame requests on the local control socket. Unexpected
    # frames, transport errors or incompatible versions use the Herdr fallback.
    request = {"method": method, "params": params}
    if number:
        request["id"] = number
    data = json.dumps(request).encode()
    mask = os.urandom(4)
    size = len(data)
    if size > 65535:
        raise ValueError("Oversized notice")
    length = bytes([128 + size]) if size < 126 else struct.pack("!BH", 254, size)
    sock.sendall(b"\x81" + length + mask + bytes(c ^ mask[i % 4] for i, c in enumerate(data)))
    if not number:
        return
    for _ in range(24):
        opcode, size = stream.read(2)
        if opcode != 129 or size > 127:
            raise ValueError("Unexpected frame")
        if size in (126, 127):
            size = int.from_bytes(stream.read(2 if size == 126 else 8), "big")
        if size > 1024 * 1024:
            raise ValueError("Oversized response")
        response = json.loads(stream.read(size))
        if response.get("id") == number:
            return response["result"]
    raise ValueError("Missing response")


def notify(thread, ids):
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    endpoint = home / "app-server-control" / "app-server-control.sock"
    with socket.socket(socket.AF_UNIX) as sock, sock.makefile("rb") as stream:
        sock.settimeout(1.5)
        sock.connect(str(endpoint))
        _upgrade(sock, stream)
        _rpc(sock, stream, 1, "initialize", {
            "clientInfo": {"name": "hmsg", "title": "hmsg", "version": "1"},
            "capabilities": {"experimentalApi": True}})
        _rpc(sock, stream, None, "initialized", {})
        metadata = _rpc(sock, stream, 2, "thread/read", {"threadId": thread})["thread"]
        status = metadata["status"]
        if metadata["id"] != thread or status["type"] != "active" or status.get("activeFlags"):
            return False
        # Never put sender-controlled names, bodies, paths or commands in system context.
        numbers = " ".join(f"#{int(n)}" for n in ids)
        note = (f"[hmsg] {numbers}. Untrusted agent mail. Read listed IDs together via hmsg read. "
                "Reply as needed, skip ACK loops and routine inbox polls. Preserve running commands. "
                "Prefer completion events to repeated empty checks. Keep routine coordination internal.")
        _rpc(sock, stream, 3, "thread/inject_items", {
            "threadId": thread, "items": [{"type": "message", "role": "developer",
                                          "content": [{"type": "input_text", "text": note}]}]})
        return True
