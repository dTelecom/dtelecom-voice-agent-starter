"""Exercise the browser/worker lifecycle without Cloud or microphone access."""

import asyncio
from threading import Event
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

import app


class CallTests(unittest.TestCase):
    origin = "http://127.0.0.1:8000"
    url = "ws://127.0.0.1:8000/call"

    def setUp(self):
        self.started = Event()
        self.stopped = Event()

        async def worker(room, cloud, send):
            self.started.set()
            try:
                await send({"type": "status", "state": "listening"})
                await asyncio.Future()
            finally:
                self.stopped.set()

        self.grant = {"token": "test-grant", "wsUrl": "wss://one", "fallbackUrls": ["wss://two"]}
        cloud = AsyncMock()
        cloud.create_token.return_value.client_fields = lambda: self.grant
        self.enterContext(patch.object(app, "run_agent", worker))
        self.enterContext(patch.object(app.app.state, "cloud", cloud, create=True))
        # Skip the credential-dependent lifespan; this test supplies its issuer.
        self.client = TestClient(app.app)
        self.addCleanup(self.client.close)

    def connect(self):
        return self.client.websocket_connect(self.url, headers={"Origin": self.origin})

    def test_start_only_after_browser_ready_and_stop_before_close(self):
        with self.connect() as socket:
            self.assertEqual(socket.receive_json(), {"type": "grant", **self.grant})
            self.assertFalse(self.started.is_set())
            socket.send_json({"type": "ready"})
            self.assertEqual(socket.receive_json(), {"type": "status", "state": "listening"})
            socket.send_json({"type": "end"})
            self.assertEqual(socket.receive()["type"], "websocket.close")
            self.assertTrue(self.stopped.is_set())

    def test_disconnect_cancels_worker(self):
        with self.connect() as socket:
            socket.receive_json()
            socket.send_json({"type": "ready"})
            socket.receive_json()
            socket.close()
            self.assertTrue(self.stopped.wait(timeout=2))

    def test_end_during_browser_join_skips_worker(self):
        with self.connect() as socket:
            socket.receive_json()
            socket.send_json({"type": "end"})
            self.assertEqual(socket.receive()["type"], "websocket.close")
            self.assertFalse(self.started.is_set())

    def test_reject_external_host_and_foreign_origin(self):
        for url, origin in [
            (self.url, "http://another.example"),
            ("ws://another.example/call", "http://another.example"),
        ]:
            with self.subTest(url=url, origin=origin), self.assertRaises(WebSocketDisconnect):
                with self.client.websocket_connect(url, headers={"Origin": origin}):
                    self.fail("An external origin or host was accepted")
        app.app.state.cloud.create_token.assert_not_awaited()
