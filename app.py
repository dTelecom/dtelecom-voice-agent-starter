"""Serve the local browser and own one Cloud voice worker per call."""

import asyncio
import logging
import os
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from uuid import uuid4

from dtelecom_server import CloudClient
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from agent import run_agent

ROOT = Path(__file__).resolve().parent
log = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not os.getenv("OPENROUTER_API_KEY"):
        raise RuntimeError("Set OPENROUTER_API_KEY in .env before starting.")
    async with CloudClient() as cloud:
        app.state.cloud = cloud
        yield


app = FastAPI(lifespan=lifespan)
app.mount("/static", StaticFiles(directory=ROOT / "static"), name="static")


@app.get("/")
async def index():
    return FileResponse(ROOT / "static/index.html")


@app.get("/client.js")
async def client_bundle():
    return FileResponse(
        ROOT / "node_modules/@dtelecom/livekit-client/dist/livekit-client.umd.js",
        media_type="text/javascript",
    )


async def command(socket: WebSocket) -> str:
    message = await socket.receive_json()
    if not isinstance(message, dict) or message.get("type") not in ("ready", "end"):
        raise ValueError("Invalid call command")
    return message["type"]


async def serve_call(socket: WebSocket):
    # Keep the room and both identities server-owned. Only the browser grant leaves the server.
    room = f"voice-{uuid4().hex}"
    cloud = socket.app.state.cloud
    grant = await cloud.create_token(room, "caller", name="Caller")
    await socket.send_json({"type": "grant", **grant.client_fields()})

    # The browser joins with the ranked URLs and publishes its microphone first.
    async with asyncio.timeout(120):
        if await command(socket) == "end":
            return

    forwarding = True

    async def send(event):
        if forwarding:
            # A tab can close while a speech callback is in flight.
            with suppress(WebSocketDisconnect, OSError):
                await socket.send_json(event)

    worker = asyncio.create_task(run_agent(room, cloud, send))
    browser = asyncio.create_task(command(socket))
    try:
        done, _ = await asyncio.wait((worker, browser), return_when=asyncio.FIRST_COMPLETED)
        if worker in done:
            await worker
        if browser in done and await browser != "end":
            raise ValueError("Expected end")
    finally:
        forwarding = False
        # Wait for the worker to disconnect RTC and close STT, TTS and the LLM client.
        for task in (browser, worker):
            if not task.done():
                task.cancel()
        await asyncio.gather(browser, worker, return_exceptions=True)


@app.websocket("/call")
async def call(socket: WebSocket):
    scheme = "https" if socket.url.scheme == "wss" else "http"
    if (
        socket.url.hostname not in {"localhost", "127.0.0.1", "::1"}
        or socket.headers.get("origin") != f"{scheme}://{socket.url.netloc}"
    ):
        await socket.close(code=1008)
        return

    await socket.accept()
    try:
        await serve_call(socket)
    except WebSocketDisconnect:
        return
    except Exception as exc:
        log.warning("Voice call ended with %s", type(exc).__name__)
        with suppress(WebSocketDisconnect, OSError):
            await socket.send_json({
                "type": "error",
                "message": "The call could not continue. Check your connection and server configuration, then try again.",
            })
    finally:
        with suppress(WebSocketDisconnect, RuntimeError, OSError):
            await socket.close()
