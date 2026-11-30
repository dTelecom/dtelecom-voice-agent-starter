const byId = (id) => document.getElementById(id);
const startButton = byId('start');
const endButton = byId('end');
const muteButton = byId('mute');
const playButton = byId('play');
const signal = byId('signal');
const transcript = byId('transcript');
let current = null;

// The display reflects the agent's state. Microphone audio stays in the room.
for (let i = 0; i < 45; i++) {
  const bar = document.createElement('i');
  const envelope = Math.sin((i + 1) * Math.PI / 46);
  const peak = Math.abs(Math.sin(i * .27) * Math.cos(i * .48));
  bar.style.setProperty('--height', (6 + 94 * peak * envelope) + '%');
  bar.style.setProperty('--delay', (-i * .21) + 's');
  byId('wave').append(bar);
}

function displayState(label, state = 'idle') {
  byId('status').textContent = label;
  signal.dataset.state = state;
}

function showAgentState(call) {
  const labels = {listening: 'Listening', thinking: 'Thinking', speaking: 'Agent speaking'};
  if (call.state === 'listening' && call.mic?.isMuted) {
    displayState('Microphone muted');
  } else if (labels[call.state]) {
    displayState(labels[call.state], call.state);
  }
}

function writeTranscript(call, {speaker, text, final}) {
  if (!['user', 'agent'].includes(speaker) || typeof text !== 'string' || !text.trim()) return;
  const history = byId('history');
  const follow = history.scrollHeight - history.scrollTop - history.clientHeight < 36;
  let item = call.partials.get(speaker);
  if (!item) {
    item = document.createElement('li');
    item.dataset.speaker = speaker;
    const label = document.createElement('strong');
    label.textContent = speaker === 'agent' ? 'Agent' : 'You';
    item.append(label, document.createElement('p'));
    transcript.append(item);
  }
  byId('empty').hidden = true;
  item.querySelector('p').textContent = text;
  item.dataset.final = String(final);
  if (final) {
    call.partials.delete(speaker);
    byId('spoken-text').textContent = item.querySelector('strong').textContent + ': ' + text;
  } else {
    call.partials.set(speaker, item);
  }
  if (follow) history.scrollTop = history.scrollHeight;
}

function finish(call, message = '') {
  if (current !== call) return;
  current = null;
  if (call.socket?.readyState === WebSocket.OPEN) {
    call.socket.send(JSON.stringify({type: 'end'}));
  }
  call.socket?.close();
  call.mic?.stop();
  void call.room.disconnect();
  byId('audio').replaceChildren();
  muteButton.hidden = endButton.hidden = playButton.hidden = true;
  startButton.hidden = false;
  byId('notice').textContent = message;
  displayState(message ? 'Call stopped' : 'Call ended');
  startButton.focus();
}

async function enableSound(call) {
  try {
    await call.room.startAudio();
    if (current === call) playButton.hidden = true;
  } catch {
    if (current === call) playButton.hidden = false;
  }
}

async function join(call, grant) {
  displayState('Connecting to the room…');
  await call.room.connect(grant.wsUrl, grant.token, {fallbackUrls: grant.fallbackUrls});
  if (current !== call) return;
  await call.room.localParticipant.publishTrack(call.mic);
  if (current !== call) return;
  muteButton.hidden = false;
  displayState('Connecting to the agent…');
  call.socket.send(JSON.stringify({type: 'ready'}));
}

function openControlSocket(call) {
  const url = new URL('/call', location.href);
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:';
  const socket = new WebSocket(url);
  call.socket = socket;
  socket.onmessage = async ({data}) => {
    if (current !== call) return;
    try {
      const event = JSON.parse(data);
      switch (event.type) {
        case 'grant':
          await join(call, event);
          break;
        case 'status':
          call.state = event.state;
          showAgentState(call);
          break;
        case 'transcript':
          writeTranscript(call, event);
          break;
        case 'interrupted': {
          const partial = call.partials.get('agent');
          if (partial) {
            partial.querySelector('strong').textContent = 'Agent · interrupted';
            call.partials.delete('agent');
          }
          call.state = 'listening';
          showAgentState(call);
          break;
        }
        case 'error':
          finish(call, event.message || 'The agent could not complete the call. Try again.');
          break;
      }
    } catch {
      finish(call, 'Could not join the room. Check your connection and start another call.');
    }
  };
  socket.onerror = () => finish(call, 'Could not reach the starter. Check the server and try again.');
  socket.onclose = () => finish(call, 'The connection to the starter closed. Start another call to reconnect.');
}

async function startCall() {
  if (current) return;
  byId('notice').textContent = '';
  if (!window.LivekitClient || !navigator.mediaDevices?.getUserMedia) {
    byId('notice').textContent = 'Microphone access needs a supported browser on localhost or HTTPS and the browser SDK installed.';
    return;
  }
  const {Room, RoomEvent, createLocalAudioTrack} = LivekitClient;
  const room = new Room();
  const call = {room, partials: new Map()};
  current = call;
  startButton.hidden = true;
  endButton.hidden = false;
  muteButton.disabled = false;
  muteButton.textContent = 'Mute microphone';
  byId('spoken-text').textContent = '';
  transcript.replaceChildren();
  byId('empty').hidden = false;
  displayState('Waiting for microphone…');
  endButton.focus();
  room.on(RoomEvent.TrackSubscribed, (track) => {
    if (current === call && track.kind === 'audio') byId('audio').append(track.attach());
  });
  room.on(RoomEvent.TrackUnsubscribed, (track) => {
    for (const el of track.detach()) el.remove();
  });
  room.on(RoomEvent.AudioPlaybackStatusChanged, (playing) => {
    if (current === call) playButton.hidden = playing;
  });
  room.on(RoomEvent.Disconnected, () => finish(call, 'The room disconnected. Start another call to reconnect.'));
  // Invoke playback in the original button gesture for mobile autoplay policies.
  void enableSound(call);
  try {
    const mic = await createLocalAudioTrack();
    if (current !== call) {
      mic.stop();
      return;
    }
    call.mic = mic;
  } catch (error) {
    const message = error.name === 'NotAllowedError'
      ? 'Microphone access was blocked. Allow it in your browser and start the call again.'
      : 'Could not open your microphone. Check your input device and try again.';
    finish(call, message);
    return;
  }
  displayState('Starting call…');
  openControlSocket(call);
}

startButton.addEventListener('click', startCall);
endButton.addEventListener('click', () => { if (current) finish(current); });
playButton.addEventListener('click', () => { if (current) void enableSound(current); });
muteButton.addEventListener('click', async () => {
  const call = current;
  if (!call?.mic) return;
  muteButton.disabled = true;
  try {
    if (call.mic.isMuted) await call.mic.unmute();
    else await call.mic.mute();
    if (current !== call) {
      call.mic.stop();
      return;
    }
    muteButton.textContent = call.mic.isMuted ? 'Unmute microphone' : 'Mute microphone';
    showAgentState(call);
  } catch {
    finish(call, 'Could not change the microphone. Check the input device and start again.');
  } finally {
    if (current === call) muteButton.disabled = false;
  }
});
window.addEventListener('pagehide', () => { if (current) finish(current); });
