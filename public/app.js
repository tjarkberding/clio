const find = (selector) => document.querySelector(selector);
const findAll = (selector) => [...document.querySelectorAll(selector)];

const routeNames = {
  home: 'Home', companion: 'Companion', productivity: 'Productivity', pomodoro: 'Pomodoro',
};
const phaseNames = { focus: 'Focus block', break: 'Short break', longBreak: 'Long break' };
const eyePhaseNames = {
  booting: 'Waking up', chill: 'Chill', attentive: 'Neutral', away: 'Looking away',
  angry: 'Angry', angry_away: 'Angry · Looking away', satisfied: 'Satisfied', complete: 'Focus complete',
  desk_away: 'Away from desk', desk_angry: 'Angry · Away from desk',
  voice_listening: 'Listening', voice_thinking: 'Thinking', voice_speaking: 'Speaking',
  voice_speaking_gentle: 'Speaking', voice_speaking_bright: 'Speaking',
};
const deskEyeArt = { desk_away: 'away', desk_angry: 'angry_away' };
const voiceEyeArt = { listening: 'voice_listening', followUp: 'voice_listening', thinking: 'voice_thinking', speaking: 'voice_speaking' };
const speakingEyeArt = { gentle: 'voice_speaking_gentle', bright: 'voice_speaking_bright' };
const distractionNames = {
  absent: 'Away from desk',
  head_turned: 'Head turned away',
  phone: 'Phone detected',
  eyes_closed: 'Eyes closed',
  gaze_away: 'Looking away',
};
const dayName = new Intl.DateTimeFormat('en', { weekday: 'short', timeZone: 'UTC' });
const fullDay = new Intl.DateTimeFormat('en', { weekday: 'long', month: 'long', day: 'numeric', timeZone: 'UTC' });
const dateLabel = new Intl.DateTimeFormat('en', { month: 'short', day: 'numeric', timeZone: 'UTC' });

const settingsControls = findAll('[data-setting]');
const timerButtons = findAll('[data-timer-action]');
const faces = findAll('[data-face]');
const form = find('#pomodoro-form');
const timingFields = [...form.querySelectorAll('input')];
const stage = find('#preview-stage');
const reminder = find('#preview-reminder');
const notice = find('#notice');
const voiceCue = find('#voice-cue');
const voicePreview = find('#voice-preview');
const voiceStatus = find('#voice-status');
const voiceQuestion = find('#voice-question');
const voiceAudio = find('#voice-audio');
const questionMessages = {
  starting: 'Starting voice questions…',
  ready: 'Say “Hey Clio” to ask a question.',
  wakeOnly: 'Clio is listening for “Hey Clio”. Answers are not set up yet.',
  listening: 'Clio is listening…',
  followUp: 'Clio is listening for a follow-up. Just speak.',
  thinking: 'Clio is thinking… Say “Hey Clio” to ask something else.',
  speaking: 'Clio is answering through its speaker.',
  error: 'Clio couldn’t answer. Say “Hey Clio” to try again.',
  unavailable: 'Voice questions are unavailable. Check the speaker and the Pi logs.',
};
let state;
let online = false;
let writing = false;
let polling = false;
let generation = 0;
let timingEdited = false;
let pointer;
let chartKey = '';
let noticeTimer;
let reminderTimer;
let voicePlaying = false;
let voiceRequest = 0;
let voiceError = '';

function showPage(moveFocus = false) {
  const requested = location.hash.slice(1);
  const route = Object.hasOwn(routeNames, requested) ? requested : 'home';
  findAll('.page').forEach((page) => { page.hidden = page.id !== `page-${route}`; });
  findAll('[data-route]').forEach((link) => {
    if (link.dataset.route === route) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  find('#workspace-name').textContent = routeNames[route];
  document.title = route === 'home' ? 'Clio · Focus companion' : `${routeNames[route]} · Clio`;
  if (route !== 'companion') {
    stopVoicePreview();
    renderVoicePreview();
  }
  if (moveFocus) {
    const heading = find(`#page-${route} h1`);
    heading.tabIndex = -1;
    heading.focus({ preventScroll: true });
    window.scrollTo(0, 0);
  }
}

function timeText(seconds, short = false) {
  const hours = Math.floor(seconds / 3600);
  const minutes = Math.floor(seconds / 60) % 60;
  if (hours > 0) {
    const label = short ? `${hours}h` : `${hours} ${hours === 1 ? 'hour' : 'hours'}`;
    return minutes ? `${label} ${minutes}${short ? 'm' : ' min'}` : label;
  }
  if (seconds === 0 || minutes > 0) return `${minutes}${short ? 'm' : ' min'}`;
  return `${seconds}${short ? 's' : seconds === 1 ? ' second' : ' seconds'}`;
}

function clockText(seconds) {
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}

function calendarDate(isoDate) {
  return new Date(`${isoDate}T00:00:00Z`);
}

function renderStatistics(stats) {
  find('#welcome-total').textContent = timeText(stats.weekSeconds);
  find('#week-metric').textContent = timeText(stats.weekSeconds);
  find('#today-metric').textContent = timeText(stats.todaySeconds);
  find('#session-metric').textContent = stats.sessions;
  findAll('[data-demo]').forEach((tag) => { tag.hidden = !stats.demo; });
  find('#empty-chart').hidden = stats.weekSeconds !== 0;

  const key = JSON.stringify([stats.todayDate, stats.days]);
  if (key === chartKey) return;
  chartKey = key;
  const dates = stats.days.map(({ date }) => calendarDate(date));
  const scale = Math.max(60, ...stats.days.map(({ seconds }) => seconds));
  if (dates.length) {
    find('#week-range').textContent = `${dateLabel.format(dates[0])} – ${dateLabel.format(dates.at(-1))}`;
  }
  const columns = stats.days.map(({ date, seconds }, index) => {
    const column = document.createElement('li');
    column.className = 'chart-day';
    column.dataset.today = String(date === stats.todayDate);
    column.setAttribute('aria-label', `${fullDay.format(dates[index])}, ${timeText(seconds)}`);

    const amount = document.createElement('span');
    amount.className = 'amount';
    amount.textContent = timeText(seconds, true);
    const track = document.createElement('span');
    track.className = 'chart-track';
    const bar = document.createElement('span');
    bar.className = 'chart-bar';
    bar.style.setProperty('--bar', `${(seconds / scale) * 100}%`);
    track.append(bar);
    const day = document.createElement('span');
    day.className = 'day';
    day.textContent = dayName.format(dates[index]);
    column.append(amount, track, day);
    for (const child of column.children) child.setAttribute('aria-hidden', 'true');
    return column;
  });
  find('#week-chart').replaceChildren(...columns);
}

function currentEyePhase() {
  const { phase } = state.timer;
  const { detection } = state.device;
  const voice = state.settings.active && !state.settings.silentMode && voiceEyeArt[state.voice?.question];
  if (voice === 'voice_speaking') return speakingEyeArt[state.voice.expression] ?? voice;
  if (voice) return voice;
  return detection?.eyePhase ?? (phase === 'focus' ? 'attentive' : 'chill');
}

function renderGaze() {
  if (!state) return;
  const { active, followFace } = state.settings;
  const canFollow = ['attentive', 'away'].includes(currentEyePhase());
  const position = active && followFace && canFollow ? (state.device.face ?? pointer) : undefined;
  const x = (position?.x ?? 0) * 12;
  const y = (position?.y ?? 0) * 9;
  for (const face of faces) {
    face.style.setProperty('--look-x', `${x}cqw`);
    face.style.setProperty('--look-y', `${y}cqh`);
  }
}

function stopVoicePreview() {
  if (!voicePlaying) return;
  voicePlaying = false;
  voiceRequest += 1;
  voiceAudio.pause();
  voiceAudio.currentTime = 0;
}

function renderVoicePreview() {
  const canPlay = online && state?.settings.active && !state.settings.silentMode;
  if (!canPlay) stopVoicePreview();
  voiceCue.disabled = !canPlay || writing;
  voicePreview.disabled = !canPlay || (writing && !voicePlaying);
  voicePreview.querySelector('span').textContent = voicePlaying ? 'Stop preview' : 'Play preview';
  voicePreview.querySelector('use').setAttribute('href', voicePlaying ? '#icon-stop' : '#icon-play');
  const status = !online
    ? 'Waiting for Clio to connect.'
    : !state.settings.active
      ? 'Activate Clio to play a preview.'
      : state.settings.silentMode
        ? 'Silent mode is on.'
        : voiceError || (voicePlaying ? 'Playing in this browser.' : 'Listen to a saved reminder in this browser.');
  if (voiceStatus.textContent !== status) voiceStatus.textContent = status;
}

function voicePreviewFailed() {
  if (!voicePlaying) return;
  stopVoicePreview();
  voiceError = 'This preview could not play. Try again.';
  renderVoicePreview();
}

function renderControls() {
  const status = find('#connection');
  status.dataset.status = online ? 'connected' : state ? 'offline' : 'connecting';
  find('#connection-label').textContent = online ? 'Dashboard online' : 'Reconnecting';

  const disabled = !online || writing;
  for (const input of settingsControls) {
    input.disabled = disabled;
    if (state) {
      const value = state.settings[input.dataset.setting];
      input.checked = input.type === 'radio' ? input.value === value : value;
    }
  }
  for (const field of timingFields) {
    field.disabled = disabled;
    if (state && !timingEdited) field.value = state.settings[field.name];
  }
  form.querySelector('button').disabled = disabled;
  renderVoicePreview();
  const questionStatus = state?.voice?.question;
  voiceQuestion.hidden = !online || !questionStatus || !state.settings.active || state.settings.silentMode;
  const questionMessage = questionMessages[questionStatus] ?? '';
  if (voiceQuestion.textContent !== questionMessage) voiceQuestion.textContent = questionMessage;
  if (!state) return;

  const { active, faceArt, followFace, shootingMode, silentMode } = state.settings;
  const { connected, face: position, tracking, detection } = state.device;
  const eyePhase = currentEyePhase();
  const eyeLabel = eyePhaseNames[eyePhase] ?? 'Chill';
  for (const face of faces) {
    face.dataset.art = faceArt;
    face.dataset.active = active ? 'on' : 'off';
    face.dataset.eyePhase = deskEyeArt[eyePhase] ?? eyePhase;
  }
  const presence = detection?.present === true ? 'At desk'
    : detection?.present === false ? 'Away from desk' : 'Presence unknown';
  const live = distractionNames[detection?.reason] ?? presence;
  const eyeSummary = deskEyeArt[eyePhase] || eyeLabel === live ? eyeLabel : `${eyeLabel} · ${live}`;
  const connection = connected ? 'Pi connected' : tracking ? 'Pi disconnected' : 'Local preview';
  find('#home-device-summary').textContent = !active ? 'Companion inactive'
    : tracking ? (connected ? eyeSummary : connection)
      : `${faceArt[0].toUpperCase()}${faceArt.slice(1)} eyes · ${silentMode ? 'Silent mode' : 'Reminders on'}`;
  find('#preview-status').textContent = !active ? 'Inactive' : connection;
  const detectionSummary = find('#detection-summary');
  detectionSummary.hidden = !detection;
  detectionSummary.textContent = detection?.reason
    ? `${live} · ${timeText(detection.interruptionSeconds)} · Reminder level ${detection.escalationLevel}`
    : live;
  find('#tracking-summary').textContent = !active ? 'Activate Clio to turn on its eyes.'
    : eyePhase === 'attentive' && followFace && position
      ? 'Neutral · Following your face'
      : eyeLabel;
  reminder.disabled = disabled || !active || !shootingMode;
  renderGaze();
}

function render() {
  renderControls();
  if (!state) return;
  const { timer, settings } = state;
  const idle = timer.phase === 'idle';
  const label = idle ? 'Ready to focus' : `${phaseNames[timer.phase]} · ${timer.round > 0 ? `Round ${timer.round}` : 'In progress'}`;
  const remaining = idle ? settings.focusMinutes * 60 : timer.remainingSeconds;
  findAll('[data-timer-value]').forEach((item) => { item.textContent = clockText(remaining); });
  findAll('[data-timer-phase]').forEach((item) => { item.textContent = label; });
  findAll('[data-learning-progress]').forEach((item) => {
    item.hidden = timer.learningSeconds == null;
    if (!item.hidden) {
      item.textContent = `${clockText(timer.learningSeconds)} learning time of ${clockText(timer.totalSeconds - remaining)} elapsed`;
    }
  });
  const progress = find('[data-timer-progress]');
  progress.value = idle ? 0 : (timer.totalSeconds - remaining) / timer.totalSeconds;
  for (const button of timerButtons) {
    button.hidden = (button.dataset.timerAction === 'start') !== idle;
    button.disabled = !online || writing;
  }
  renderStatistics(state.stats);
}

async function request(path, method = 'GET', body) {
  const response = await fetch(path, {
    method,
    cache: 'no-store',
    signal: AbortSignal.timeout(6000),
    ...(body === undefined ? {} : { headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }),
  });
  const result = await response.json().catch(() => null);
  if (!response.ok || !result) {
    throw new Error(result?.error ?? (response.ok ? 'Clio returned an unreadable response.' : `Clio returned HTTP ${response.status}.`));
  }
  return result;
}

function showNotice(message = '', error = false) {
  window.clearTimeout(noticeTimer);
  notice.dataset.tone = error ? 'error' : 'success';
  notice.textContent = message;
  notice.hidden = !message;
  if (message && !error) noticeTimer = window.setTimeout(() => showNotice(), 3500);
}

async function refresh() {
  if (writing || polling || document.hidden) return;
  const revision = generation;
  polling = true;
  try {
    const result = await request('/api/state');
    if (revision !== generation) return;
    if (!online) showNotice();
    state = result;
    online = true;
    render();
  } catch {
    if (revision !== generation) return;
    online = false;
    showNotice('Clio is reconnecting. Check that the dashboard server is running.', true);
    render();
  } finally {
    polling = false;
  }
}

async function update(path, method, values, onSaved = () => {}) {
  if (writing || !online) return;
  writing = true;
  generation += 1;
  showNotice();
  render();
  try {
    state = await request(path, method, values);
    onSaved();
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    writing = false;
    render();
  }
}

for (const input of settingsControls) {
  input.addEventListener('change', () => {
    const setting = input.dataset.setting;
    const value = input.type === 'radio' ? input.value : input.checked;
    if ((setting === 'silentMode' && value) || (setting === 'active' && !value)) stopVoicePreview();
    update('/api/settings', 'PUT', { [setting]: value });
  });
}
for (const button of timerButtons) {
  button.addEventListener('click', () => {
    update('/api/timer', 'POST', { action: button.dataset.timerAction });
  });
}
form.addEventListener('input', () => { timingEdited = true; });
form.addEventListener('submit', (event) => {
  event.preventDefault();
  const values = Object.fromEntries(timingFields.map((field) => [field.name, field.valueAsNumber]));
  update('/api/settings', 'PUT', values, () => {
    timingEdited = false;
    showNotice('Timer settings saved.');
  });
});

stage.addEventListener('pointermove', (event) => {
  const bounds = stage.getBoundingClientRect();
  const normalize = (coordinate, extent) => Math.min(1, Math.max(-1, coordinate / extent * 2 - 1));
  pointer = { x: normalize(event.clientX - bounds.left, bounds.width), y: normalize(event.clientY - bounds.top, bounds.height) };
  renderGaze();
});
stage.addEventListener('pointerleave', () => {
  pointer = undefined;
  renderGaze();
});
reminder.addEventListener('click', () => {
  window.clearTimeout(reminderTimer);
  stage.classList.remove('reminding');
  void stage.offsetWidth;
  stage.classList.add('reminding');
  reminderTimer = window.setTimeout(() => stage.classList.remove('reminding'), 900);
});

voiceCue.addEventListener('change', () => {
  voiceError = '';
  stopVoicePreview();
  renderVoicePreview();
});
voicePreview.addEventListener('click', async () => {
  if (voicePlaying) {
    stopVoicePreview();
    renderVoicePreview();
    return;
  }
  const currentRequest = ++voiceRequest;
  voiceError = '';
  voicePlaying = true;
  renderVoicePreview();
  voiceAudio.src = voiceCue.value;
  try {
    await voiceAudio.play();
  } catch {
    if (currentRequest === voiceRequest) voicePreviewFailed();
  }
});
voiceAudio.addEventListener('ended', () => {
  stopVoicePreview();
  renderVoicePreview();
});
voiceAudio.addEventListener('error', voicePreviewFailed);

find('.skip-link').addEventListener('click', (event) => {
  event.preventDefault();
  find('#main').focus();
});
window.addEventListener('hashchange', () => showPage(true));
document.addEventListener('visibilitychange', () => {
  if (document.hidden) {
    stopVoicePreview();
    renderVoicePreview();
  } else {
    refresh();
  }
});
showPage();
refresh();
window.setInterval(refresh, 1000);
