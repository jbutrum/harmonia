"""mpv control over a Unix socket, simulated so that it also runs on Windows (which has no AF_UNIX)."""

from __future__ import annotations  # FakeMpv.socket would shadow the module in later annotations

import json
import socket
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from backends.mpv_backend import MpvBackend


class FakeMpv:
    """Stands in for the socket module: each connection is one end of a real socket pair."""

    AF_UNIX = object()
    SOCK_STREAM = socket.SOCK_STREAM

    def __init__(self) -> None:
        self.paths: list[str] = []
        self.commands: list[list] = []
        self.threads: list[threading.Thread] = []

    def socket(self, *_args):
        client, server = socket.socketpair()
        thread = threading.Thread(target=self._serve, args=(server,), daemon=True)
        thread.start()
        self.threads.append(thread)
        return SimpleNamespace(
            settimeout=client.settimeout,
            connect=self.paths.append,
            makefile=client.makefile,
            close=client.close,
        )

    def _serve(self, server: socket.socket) -> None:
        with server, server.makefile("rwb", buffering=0) as stream:
            line = stream.readline()
            if not line:
                return
            request = json.loads(line)
            self.commands.append(request["command"])
            reply = {"request_id": request["request_id"], "error": "success", "data": 12.5}
            stream.write(b'{"event":"idle"}\n' + json.dumps(reply).encode() + b"\n")


class MpvSocketTests(unittest.TestCase):
    def setUp(self) -> None:
        self.mpv = FakeMpv()
        patcher = patch("backends.mpv_backend.socket", self.mpv)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.backend = MpvBackend(platform="darwin")
        self.backend.is_running = lambda: True

    def test_reads_the_reply_and_skips_events(self) -> None:
        self.assertEqual(self.backend._send_ipc(["get_property", "time-pos"], expect_reply=True), 12.5)
        self.assertEqual(self.mpv.commands, [["get_property", "time-pos"]])
        self.assertTrue(self.mpv.paths[0].endswith(".sock"))

    def test_commands_reach_mpv(self) -> None:
        self.backend.pause()
        self.backend.seek(30)
        for thread in self.mpv.threads:
            thread.join(timeout=2)
        self.assertIn(["set_property", "pause", True], self.mpv.commands)
        self.assertIn(["seek", 30.0, "absolute"], self.mpv.commands)

    def test_windows_keeps_the_named_pipe(self) -> None:
        self.assertIn("\\pipe\\harmonia-mpv-", MpvBackend(platform="win32")._pipe_name)


if __name__ == "__main__":
    unittest.main()
