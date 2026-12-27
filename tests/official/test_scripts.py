"""Tests the scripts here with names and answers that somebody else has chosen: the author of a fixture, or a node.

    python test_scripts.py

It needs execution-specs on PYTHONPATH, as the scripts do.
"""

import json
import tempfile
import threading
import unittest
from email.message import Message
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError

import live
import make
import node
from lines import show_name


class Names(unittest.TestCase):
    def test_a_name_is_one_field(self):
        self.assertEqual(show_name("a test[fork_Osaka]"), "a_test[fork_Osaka]")
        self.assertEqual(show_name("a\n@ o:0:1:0\t\r\x1b[2J\u2028\u00a0b"), "a_@_o:0:1:0___[2J__b")
        self.assertEqual(show_name(""), "_")


class Files(unittest.TestCase):
    def test_other_texts_stay(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            (out / "notes.txt").write_text("mine")
            (out / "9999.txt").write_text("a line of an earlier run\n")
            make.write(out, ["a line\n"])
            self.assertEqual((out / "notes.txt").read_text(), "mine")
            self.assertFalse((out / "9999.txt").exists())
            self.assertEqual((out / "00.txt").read_text(), "a line\n")


def answering(change):
    """The address of a node on this machine whose answers `change` has changed. Call N has the answer N."""

    class Node(BaseHTTPRequestHandler):
        def do_POST(self):
            calls = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            sent = json.dumps(change([{"id": it["id"], "result": it["id"]} for it in calls])).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(sent)))
            self.end_headers()
            self.wfile.write(sent)

        def log_message(self, *_):
            pass

    server = HTTPServer(("127.0.0.1", 0), Node)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server


class Answers(unittest.TestCase):
    def ask(self, change, count=3):
        server = answering(change)
        try:
            return node.ask(f"http://127.0.0.1:{server.server_port}", [("eth_chainId",)] * count)
        finally:
            server.shutdown()
            server.server_close()

    def test_any_order(self):
        self.assertEqual(self.ask(lambda its: its[::-1]), [0, 1, 2])

    def test_one_is_missing(self):
        with self.assertRaises(RuntimeError):
            self.ask(lambda its: its[1:])

    def test_one_comes_twice(self):
        self.assertEqual(self.ask(lambda its: [its[0], *its]), [0, 1, 2])

    def test_no_list(self):
        with self.assertRaises(RuntimeError):
            self.ask(lambda _: {"error": {"message": "too many"}})

    def test_bytes_are_bytes(self):
        log = {"address": "0x1", "topics": ["0x2"], "data": "0x"}
        self.assertEqual(node.show_logs([log, log | {"data": "0xab"}]), "1:2:-;1:2:ab")
        with self.assertRaises(ValueError):
            node.show_logs([log | {"data": "0x- - name\n@"}])

    def test_no_endless_wait(self):
        headers = Message()
        headers["Retry-After"] = "99999999"
        busy = HTTPError("http://node", 429, "busy", headers, None)
        with mock.patch.object(live, "ask", side_effect=[busy, [7]]), mock.patch("time.sleep") as sleep:
            self.assertEqual(live.patiently("http://node", [("eth_chainId",)]), [7])
        sleep.assert_called_once_with(300)


if __name__ == "__main__":
    unittest.main()
