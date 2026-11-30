"""One Python voice worker for a browser call."""

import asyncio
import logging
import os
from collections.abc import Awaitable, Callable

from dtelecom_agents import VoiceAgent
from dtelecom_agents.providers import DTelecomSTT, DTelecomTTS, OpenRouterLLM
from dtelecom_server import CloudClient
from dtelecom_server.speech import SpeechCredentials

log = logging.getLogger(__name__)


async def run_agent(
    room: str, cloud: CloudClient, send: Callable[[dict], Awaitable[None]]
) -> None:
    credentials = SpeechCredentials(cloud=cloud)
    llm = OpenRouterLLM(
        os.environ["OPENROUTER_API_KEY"],
        os.getenv("OPENROUTER_MODEL") or "openai/gpt-6-luna",
    )
    agent = VoiceAgent(
        instructions="You are a helpful voice assistant. Answer in one or two short sentences.",
        stt=DTelecomSTT(credentials, partials=True),
        llm=llm,
        tts=DTelecomTTS(credentials),
    )

    microphone_ready = asyncio.Event()
    stopped = asyncio.Event()

    def disconnected(_reason):
        stopped.set()
        microphone_ready.set()  # Wake startup if the room closed before STT connected.

    def provider_error(error):
        log.warning("Voice provider reported %s", type(error).__name__)
        disconnected(None)

    async def transcribed(_identity, result):
        await send({
            "type": "transcript", "speaker": "user",
            "text": result.text, "final": result.is_final,
        })

    spoken_sentences: list[str] = []

    async def sentence(text):
        spoken_sentences.append(text)
        await send({
            "type": "transcript", "speaker": "agent",
            "text": " ".join(spoken_sentences), "final": False,
        })

    async def response(text):
        spoken_sentences.clear()
        await send({"type": "transcript", "speaker": "agent", "text": text, "final": True})

    async def interrupted():
        spoken_sentences.clear()
        await send({"type": "interrupted"})

    agent.on("disconnected", disconnected)
    agent.on("error", provider_error)
    agent.on("stt_ready", lambda _identity, _event: microphone_ready.set())
    agent.on("transcription", transcribed)
    agent.on("sentence", sentence)
    agent.on("response", response)
    agent.on("interrupted", interrupted)
    agent.on("agent_state", lambda state: send({
        "type": "status", "state": "listening" if state == "idle" else state,
    }))

    try:
        async with asyncio.timeout(90):
            await agent.start(room, cloud=cloud)
            await microphone_ready.wait()
        if not stopped.is_set():
            await send({"type": "status", "state": "listening"})
            await agent.say("Hello! How can I help you today?")
            await stopped.wait()
        raise RuntimeError("The voice worker disconnected.")
    finally:
        try:
            await agent.stop()
        finally:
            await llm.close()
