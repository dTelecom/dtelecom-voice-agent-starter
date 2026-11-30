# Python voice-agent starter

Talk to a Python agent in your browser. A FastAPI app starts one worker per call. dTelecom Cloud carries the room audio and provides speech-to-text and text-to-speech. OpenRouter supplies the language model.

## Run your first call

You need [uv](https://docs.astral.sh/uv/getting-started/installation/), Node.js 22 with npm, a [dTelecom Cloud project](https://cloud.dtelecom.org/) with an API key and secret, and an [OpenRouter key](https://openrouter.ai/keys). The project selects Python 3.12. uv can install it on first run.

1. Clone the starter and copy the configuration template.

   ```sh
   git clone https://github.com/dTelecom/dtelecom-voice-agent-starter.git
   cd dtelecom-voice-agent-starter
   cp .env.example .env
   ```

2. In `.env`, fill in `DTELECOM_API_KEY`, `DTELECOM_API_SECRET` and `OPENROUTER_API_KEY`. The file also sets the Cloud URL and the model, which defaults to `openai/gpt-6-luna`. Room and speech usage are billed to your dTelecom project. Model usage is billed to your OpenRouter account.

3. Start the app. This installs the locked dependencies and serves the browser client and Python worker from one process.

   ```sh
   ./start
   ```

4. Open [localhost:8000](http://localhost:8000/), click **Start call**, and allow microphone access. After the greeting, ask a question. Speak during a reply to interrupt it. You can mute the microphone, follow the transcript, and click **End call**. Starting again creates a new conversation.

On Windows, copy the template with `Copy-Item .env.example .env`, fill it in, then run these commands in PowerShell.

```powershell
npm ci --ignore-scripts --no-audit --no-fund
uv run --locked --env-file .env uvicorn app:app --host 127.0.0.1 --port 8000 --loop asyncio --ws websockets-sansio --no-access-log
```

## How a call works

1. The browser opens a same-origin control WebSocket. FastAPI creates a unique room name and requests a participant grant with the Python Cloud SDK. It sends the browser its token, primary node URL and ranked fallback URLs.
2. The JavaScript room client connects to dTelecom Cloud with that grant and publishes the microphone. Once the browser signals that it is ready, the Python worker joins the same room with its own identity and credentials.
3. The worker streams the caller’s audio to dTelecom STT, sends the recognized text to OpenRouter, and speaks the reply through dTelecom TTS. The browser plays the remote audio track and receives transcript and state updates through the control socket.
4. Ending the call or closing the tab disconnects the browser and stops the worker. The worker closes its room and speech connections and its model client.

Edit the instructions and greeting in [agent.py](agent.py) to change the agent. The call lifecycle lives in [app.py](app.py) and the browser controls in [static/app.js](static/app.js). To use Pipecat for a different agent, see the [Python guide](https://docs.dtelecom.org/guides/python/).

## Run the worker on another machine

Run the same startup command on the host with its own `.env`. Forward its loopback port from your laptop and open the forwarded URL. The call controls require a loopback origin.

```sh
ssh -L 8000:127.0.0.1:8000 user@your-host
```

For a shared public app, authenticate callers and authorize room creation before exposing a grant issuer. Serve the browser over HTTPS and constrain usage per caller. Keep Cloud and OpenRouter credentials server-side.

## Development

```sh
uv run --locked python -m unittest discover -s tests -v
node --check static/app.js
```

If microphone access is blocked, allow it for localhost in the browser's site settings and start again. If the browser asks for a playback gesture, click **Enable sound**. If the worker cannot start, check the server terminal, project credentials, and the selected model's availability in your OpenRouter account.

[SDK catalog](https://docs.dtelecom.org/reference/sdks/) · [Python agents SDK](https://github.com/dTelecom/agents-python) · [Apache 2.0 license](LICENSE)
