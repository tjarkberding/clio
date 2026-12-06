const find = (selector) => document.querySelector(selector);
const findAll = (selector) => [...document.querySelectorAll(selector)];

const routeNames = {
  home: 'Home', stats: 'Stats', focus: 'Focus', companion: 'Companion',
};
const phaseNames = { focus: 'Focus block', break: 'Short break', longBreak: 'Long break' };
const eyePhaseNames = {
  booting: 'Waking up', chill: 'Chill', attentive: 'Focused', away: 'Looking away',
  angry: 'Angry', angry_away: 'Angry · Looking away', satisfied: 'Satisfied', complete: 'Focus complete',
  desk_away: 'Away from desk', desk_angry: 'Angry · Away from desk', heart: 'Heart',
  voice_listening: 'Listening', voice_thinking: 'Thinking', voice_speaking: 'Speaking',
  voice_speaking_gentle: 'Speaking', voice_speaking_bright: 'Speaking',
};
// The eye states a visitor can flip through. `matches` lists the live states a chip stands for.
const previewPhases = [
  { phase: 'attentive', label: 'Focused', matches: ['attentive', 'booting'],
    text: 'Yellow eyes with the KIT iris. Clio watches you work and follows your face.' },
  { phase: 'away', label: 'Looking away', matches: ['away', 'desk_away'],
    text: 'A “!” in the eyes when your attention drifts or you leave the desk.' },
  { phase: 'angry', label: 'Angry', matches: ['angry', 'angry_away', 'desk_angry'],
    text: 'Red, narrowed eyes once a distraction, like a phone in view, goes on too long.' },
  { phase: 'chill', label: 'Break', matches: ['chill'],
    text: 'Relaxed green eyes during breaks and while the desk is empty.' },
  { phase: 'satisfied', label: 'Back on track', matches: ['satisfied'],
    text: 'A short green smile when you return to your work.' },
  { phase: 'complete', label: 'Done', matches: ['complete'],
    text: 'A little celebration when a focus block is finished.' },
];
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
const modelStages = findAll('[data-model]');
const modelFaces = modelStages.map((stageElement) => window.buildClioModel(stageElement, stageElement.dataset.model === 'fixed'));
const faces = [...findAll('[data-face]'), ...modelFaces.filter(Boolean)];
const previewFace = modelFaces[modelStages.indexOf(find('#preview-stage'))];
const snapshotKey = 'clio.dashboard-state.v1';
const form = find('#focus-form');
const timingFields = [...form.querySelectorAll('input')];
const wakeForm = find('#wake-form');
const wakeInput = find('#wake-phrase');
const personaForm = find('#persona-form');
const personaText = find('#persona-text');
const speechVoice = find('#speech-voice');
const phraseAudio = find('#phrase-audio');
const timerAudio = new Audio();
const phraseButtons = findAll('[data-phrase]');
const artButton = find('#art-button');
const artList = find('#art-list');
const chips = find('#phase-chips');
const notice = find('#notice');
const voiceQuestion = find('#voice-question');
const roarmCheck = find('#roarm-check');
const roarmStatus = find('#roarm-status');
const weekPrevious = find('#week-prev');
const weekNext = find('#week-next');
const weekCurrent = find('#week-current');
const questionMessages = (phrase) => ({
  starting: 'Starting up the microphone…',
  ready: `Say “${phrase}” to ask a question.`,
  wakeOnly: `Clio listens for “${phrase}”. Answers aren’t set up yet.`,
  listening: 'Clio is listening…',
  followUp: 'Clio is listening for a follow-up. Just speak.',
  thinking: `Clio is thinking… Say “${phrase}” to ask something else.`,
  speaking: 'Clio is answering through its speaker.',
  error: `Clio couldn’t answer. Say “${phrase}” to try again.`,
  unavailable: 'Voice questions are unavailable. Check the speaker and the Pi logs.',
});
let state;
let online = false;
let checkingRoArm = false;
let writing = false;
let polling = false;
let generation = 0;
let timingEdited = false;
let phraseEdited = false;
let personaEdited = false;
let previewJob;
let lastTimerCue;
let pointer;
let chartKey = '';
let noticeTimer;
let previewPhase;
let weekOffset = 0;
let route = 'home';
let attempted = false;
let savedSnapshot = '';

function readSnapshot() {
  try {
    const raw = localStorage.getItem(snapshotKey);
    const cached = JSON.parse(raw);
    if (!cached?.settings || !cached.device || !cached.timer || !cached.voice
        || !Array.isArray(cached.stats?.days) || cached.stats.days.length !== 7
        || cached.stats.days.some(({ date }) => !Number.isFinite(Date.parse(date)))) return;
    savedSnapshot = raw;
    return cached;
  } catch {
    // When storage is unavailable or invalid, start with the live request.
  }
}

function cacheSnapshot({ settings, timer, stats, device, voice }) {
  if (stats.week !== 0) return;
  const snapshot = JSON.stringify({
    settings, timer, stats,
    device: { connected: false, tracking: device.tracking },
    voice: { phrases: voice.phrases },
  });
  if (snapshot === savedSnapshot) return;
  try {
    localStorage.setItem(snapshotKey, snapshot);
    savedSnapshot = snapshot;
  } catch {
    // Live dashboard functionality does not depend on writable browser storage.
  }
}

function showPage(moveFocus = false) {
  const requested = location.hash.slice(1);
  const previous = route;
  route = Object.hasOwn(routeNames, requested) ? requested : 'home';
  findAll('.page').forEach((page) => { page.hidden = page.id !== `page-${route}`; });
  findAll('[data-route]').forEach((link) => {
    if (link.dataset.route === route) link.setAttribute('aria-current', 'page');
    else link.removeAttribute('aria-current');
  });
  document.title = route === 'home' ? 'Clio · Focus companion' : `${routeNames[route]} · Clio`;
  if (route !== 'companion') {
    stopPhrase();
    renderPersona();
  }
  if (route !== 'companion' && previewPhase) {
    previewPhase = undefined;
    renderPreview();
  }
  if (previous === 'stats' && route !== 'stats' && weekOffset !== 0) {
    weekOffset = 0;
    generation += 1;
    refresh(true);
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
    const label = short ? `${hours}h` : `${hours} h`;
    return minutes ? `${label} ${minutes}${short ? 'm' : ' min'}` : label;
  }
  if (seconds === 0 || minutes > 0) return `${minutes}${short ? 'm' : ' min'}`;
  return `${seconds}${short ? 's' : ' s'}`;
}

function clockText(seconds) {
  return `${String(Math.floor(seconds / 60)).padStart(2, '0')}:${String(seconds % 60).padStart(2, '0')}`;
}

function calendarDate(isoDate) {
  return new Date(`${isoDate}T00:00:00Z`);
}

function renderStatistics(stats) {
  const past = stats.week < 0;
  find('#welcome-total').textContent = timeText(stats.weekSeconds);
  find('#week-metric').textContent = timeText(stats.weekSeconds);
  find('#week-label').textContent = past ? 'That week’s total focus' : 'This week’s total focus';
  find('#sessions-label').textContent = past ? 'That week’s total sessions' : 'This week’s total sessions';
  find('#session-metric').textContent = stats.sessions;
  findAll('[data-demo]').forEach((tag) => { tag.hidden = !stats.demo; });
  const empty = find('#empty-chart');
  empty.hidden = stats.weekSeconds !== 0;
  empty.textContent = past ? 'No focus time was recorded this week.' : 'Start a focus session to record time here.';
  weekPrevious.disabled = !online || !stats.hasEarlier;
  weekNext.disabled = !online || !past;
  weekCurrent.disabled = !online || !past;

  const dates = stats.days.map(({ date }) => calendarDate(date));
  const range = `${dateLabel.format(dates[0])} – ${dateLabel.format(dates.at(-1))}`;
  find('#week-range').textContent = past ? range : `This week · ${range}`;

  const key = JSON.stringify([stats.todayDate, stats.week, stats.days]);
  if (key === chartKey) return;
  chartKey = key;
  const scale = Math.max(...stats.days.map(({ seconds }) => seconds));
  const columns = stats.days.map(({ date, seconds }, index) => {
    const column = document.createElement('li');
    column.className = 'chart-day';
    column.dataset.today = String(date === stats.todayDate);
    column.setAttribute('aria-label', `${fullDay.format(dates[index])}, ${timeText(seconds)}`);

    const plot = document.createElement('span');
    plot.className = 'chart-plot';
    plot.style.setProperty('--bar', `${seconds > 0 ? Math.max(3, (seconds / scale) * 88) : 0}%`);
    const amount = document.createElement('span');
    amount.className = 'amount';
    amount.textContent = timeText(seconds, true);
    const bar = document.createElement('span');
    bar.className = 'chart-bar';
    bar.dataset.empty = String(seconds === 0);
    plot.append(amount, bar);
    const day = document.createElement('span');
    day.className = 'day';
    day.textContent = dayName.format(dates[index]);
    column.append(plot, day);
    for (const child of column.children) child.setAttribute('aria-hidden', 'true');
    return column;
  });
  find('#week-chart').replaceChildren(...columns);
}

function liveEyePhase() {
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
  const position = state.device.face ?? pointer;
  for (const face of faces) {
    const canFollow = ['attentive', 'away'].includes(face.dataset.eyePhase);
    const target = active && followFace && canFollow ? position : undefined;
    face.style.setProperty('--look-x', `${(target?.x ?? 0) * 12}cqw`);
    face.style.setProperty('--look-y', `${(target?.y ?? 0) * 9}cqh`);
  }
}

function renderPreview() {
  if (!chips.children.length) {
    for (const { phase, label } of previewPhases) {
      const chip = document.createElement('button');
      chip.type = 'button';
      chip.className = 'chip';
      chip.dataset.phase = phase;
      chip.textContent = label;
      chips.append(chip);
    }
  }
  const live = state ? liveEyePhase() : undefined;
  for (const chip of chips.children) {
    const entry = previewPhases.find(({ phase }) => phase === chip.dataset.phase);
    const isLive = Boolean(state?.settings.active) && entry.matches.includes(live);
    chip.dataset.live = String(isLive);
    chip.setAttribute('aria-pressed', String(previewPhase === entry.phase));
    chip.title = isLive ? 'This is what Clio shows right now' : '';
  }
  const selected = previewPhases.find(({ phase }) => phase === previewPhase);
  const current = previewPhases.find(({ matches }) => matches.includes(live));
  const [lead, text] = selected ? ['Preview · ', selected.text]
    : !state ? ['', 'Waiting for Clio.']
      : !state.settings.active ? ['', 'Clio is off. Pick a state to see how it would look.']
        : ['Live now · ', `${eyePhaseNames[live] ?? 'Chill'}${current ? `. ${current.text}` : ''}`];
  const caption = find('#phase-caption');
  if (caption.textContent !== lead + text) {
    const strong = Object.assign(document.createElement('b'), { textContent: lead });
    caption.replaceChildren(...(lead ? [strong] : []), text);
  }
  if (!state || !previewFace) return;
  const shown = previewPhase ?? deskEyeArt[live] ?? live;
  previewFace.dataset.eyePhase = shown;
  previewFace.dataset.active = previewPhase || state.settings.active ? 'on' : 'off';
  renderGaze();
}

function renderConnection() {
  const connected = online && state?.device.connected;
  const local = online && state?.device.tracking === false;
  const status = find('#connection');
  status.dataset.status = !attempted ? 'connecting' : connected || local ? 'connected' : 'disconnected';
  find('#connection-label').textContent = status.dataset.status === 'connecting' ? 'Connecting'
    : local ? 'Local preview' : connected ? 'Clio connected' : 'Clio disconnected';
}

function renderWake() {
  const disabled = !online || writing;
  wakeInput.disabled = disabled;
  wakeForm.querySelector('button').disabled = disabled;
  if (state && !phraseEdited) wakeInput.value = state.settings.wakePhrase ?? '';
  const { active, silentMode, wakePhrase } = state?.settings ?? {};
  const message = !online ? 'Waiting for Clio to connect.'
    : !active ? ''
      : silentMode ? 'Silent mode keeps the microphone closed.'
        : questionMessages(wakePhrase)[state.voice.question]
          ?? 'Voice questions aren’t running on this Clio.';
  if (voiceQuestion.textContent !== message) voiceQuestion.textContent = message;
}

const artNames = { cat: 'Cat eyes', pixel: 'Pixel eyes', calm: 'Calm eyes' };
function renderArt(faceArt, disabled) {
  artButton.disabled = disabled;
  if (disabled) closeArt();
  find('#art-label').textContent = artNames[faceArt];
  artButton.querySelector('.dropdown-face').dataset.art = faceArt;
  for (const option of artList.children) option.setAttribute('aria-selected', String(option.dataset.value === faceArt));
}

function closeArt(returnFocus = false) {
  if (artList.hidden) return;
  artList.hidden = true;
  artButton.setAttribute('aria-expanded', 'false');
  if (returnFocus) artButton.focus();
}

function openArt() {
  artList.hidden = false;
  artButton.setAttribute('aria-expanded', 'true');
  artList.querySelector('[aria-selected="true"]')?.focus();
}

function chooseArt(option) {
  closeArt(true);
  if (option.dataset.value !== state?.settings.faceArt) update('/api/settings', 'PUT', { faceArt: option.dataset.value });
}

function stopPhrase() {
  if (!previewJob) return;
  const { speakerId, url } = previewJob;
  previewJob = undefined;
  phraseAudio.pause();
  if (url) {
    phraseAudio.removeAttribute('src');
    URL.revokeObjectURL(url);
  }
  if (speakerId) return request('/api/preview/stop', 'POST', { previewId: speakerId }).catch(() => {});
}

function renderPersona() {
  const disabled = !online || writing;
  personaText.disabled = disabled;
  speechVoice.disabled = disabled;
  personaForm.querySelector('button[type="submit"]').disabled = disabled;
  if (state && !personaEdited) {
    personaText.value = state.settings.persona ?? '';
    speechVoice.value = state.settings.speechVoice ?? 'jade';
  }
  find('#persona-count').textContent = `${personaText.value.length} / 500`;
  const phrases = state?.voice?.phrases;
  const description = find('#phrase-status');
  const savedMessage = {
    bundled: 'Playing the original Clio clips. Save a persona to generate your own.',
    generating: 'Preparing clips for your saved voice and persona…',
    ready: 'Previews for your saved voice and persona are ready.',
  }[phrases?.status] ?? phrases?.message;
  const message = previewJob?.pending ? 'Preparing this preview…'
    : personaEdited ? 'Play to preview these settings, or save to keep them.' : savedMessage;
  if (description.textContent !== (message ?? '')) description.textContent = message ?? '';
  const canPlay = online && state?.settings.active && !state.settings.silentMode && phrases?.status !== 'generating';
  if (!canPlay) stopPhrase();
  for (const button of phraseButtons) {
    button.disabled = !canPlay;
    button.title = canPlay ? '' : phrases?.status === 'generating' ? 'Generating the new previews'
      : 'Activate Clio and turn off Silent mode to listen';
    const playing = previewJob?.clip === button.dataset.phrase;
    button.setAttribute('aria-pressed', String(playing));
    button.querySelector('use').setAttribute('href', playing ? '#icon-stop' : '#icon-play');
  }
}

function renderControls() {
  renderConnection();
  roarmCheck.disabled = !online || checkingRoArm;
  const disabled = !online || writing;
  for (const input of settingsControls) {
    input.disabled = disabled;
    if (state) {
      const value = state.settings[input.dataset.setting];
      if (input.type === 'checkbox') input.checked = value;
      else input.value = value;
    }
  }
  for (const field of timingFields) {
    field.disabled = disabled;
    if (state && !timingEdited) field.value = state.settings[field.name];
  }
  form.querySelector('button').disabled = disabled;
  renderWake();
  renderPersona();
  if (!state) return;

  const { active, faceArt, silentMode } = state.settings;
  const { connected, tracking, detection } = state.device;
  const live = liveEyePhase();
  for (const face of faces) {
    face.dataset.art = faceArt;
    face.dataset.active = active ? 'on' : 'off';
    face.dataset.eyePhase = deskEyeArt[live] ?? live;
  }
  const presence = detection?.present === true ? 'At desk'
    : detection?.present === false ? 'Away from desk' : 'Presence unknown';
  const reason = distractionNames[detection?.reason] ?? presence;
  const label = eyePhaseNames[live] ?? 'Chill';
  const summary = deskEyeArt[live] || label === reason ? label : `${label} · ${reason}`;
  find('#home-device-summary').textContent = !active ? 'Inactive'
    : tracking ? (connected ? summary : 'Pi not connected')
      : `${silentMode ? 'Silent' : 'Reminders on'} · ${faceArt} eyes`;
  renderArt(faceArt, disabled);
  renderPreview();
}

function render() {
  renderControls();
  if (!state) return;
  const { timer, settings } = state;
  const idle = timer.phase === 'idle';
  find('#page-focus').classList.toggle('running', !idle);
  const label = idle ? 'Ready to focus' : `${phaseNames[timer.phase]} · ${timer.round > 0 ? `Round ${timer.round}` : 'In progress'}`;
  const remaining = idle ? settings.focusMinutes * 60 : timer.remainingSeconds;
  findAll('[data-timer-value]').forEach((item) => { item.textContent = clockText(remaining); });
  findAll('[data-timer-phase]').forEach((item) => { item.textContent = label; });
  findAll('[data-learning-progress]').forEach((item) => {
    item.hidden = timer.learningSeconds == null;
    if (!item.hidden) {
      item.textContent = `${clockText(timer.learningSeconds)} of ${clockText(timer.totalSeconds - remaining)} counted as learning time`;
    }
  });
  findAll('[data-timer-progress]').forEach((progress) => {
    progress.value = idle || !timer.totalSeconds ? 0 : (timer.totalSeconds - remaining) / timer.totalSeconds;
  });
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

roarmCheck.addEventListener('click', async () => {
  checkingRoArm = true;
  roarmCheck.disabled = true;
  roarmStatus.textContent = 'Checking the USB connection…';
  try {
    const result = await request('/api/roarm/usb');
    roarmStatus.textContent = {
      detected: `Flag controller detected · ${result.port}`,
      missing: 'Connect the flag controller via USB and check again.',
      unidentified: `USB serial ports found · ${result.ports.join(', ')}. Confirm which port belongs to the flag controller.`,
      unavailable: 'USB port discovery is unavailable on this dashboard.',
    }[result.status];
  } catch (error) {
    roarmStatus.textContent = error.message;
  } finally {
    checkingRoArm = false;
    roarmCheck.disabled = !online;
  }
});

function showNotice(message = '', error = false) {
  window.clearTimeout(noticeTimer);
  notice.dataset.tone = error ? 'error' : 'success';
  notice.textContent = message;
  notice.hidden = !message;
  if (message && !error) noticeTimer = window.setTimeout(() => showNotice(), 3500);
}

// Only the Stats page looks at other weeks; everywhere else shows the current one.
const weekQuery = () => (route === 'stats' ? weekOffset : 0);

function playTimerCue({ settings, voice }) {
  const cue = voice.timerCue;
  const previous = lastTimerCue;
  lastTimerCue = cue?.id ?? null;
  if (!cue || voice.localPlayback || !settings.active || settings.silentMode) {
    timerAudio.pause();
    return;
  }
  if (previous !== undefined && cue.id !== previous && !previewJob) {
    timerAudio.src = `/audio/${encodeURIComponent(cue.clip)}.wav`;
    timerAudio.play().catch(() => {});
  }
}

async function refresh(force = false) {
  const browserTiming = state?.voice.localPlayback === false && state.timer.phase !== 'idle';
  if (writing || (!force && (polling || (document.hidden && !browserTiming)))) return;
  const revision = generation;
  const speakerId = previewJob?.speakerId;
  polling = true;
  try {
    const result = await request(`/api/state?week=${weekQuery()}`);
    if (revision !== generation) return;
    if (!online) showNotice();
    state = result;
    if (speakerId && speakerId === previewJob?.speakerId && result.voice.previewId !== speakerId) {
      previewJob = undefined;
    }
    playTimerCue(result);
    cacheSnapshot(result);
    online = true;
    attempted = true;
    render();
  } catch {
    if (revision !== generation) return;
    online = false;
    attempted = true;
    showNotice('Clio is reconnecting. Check that the dashboard server is running.', true);
    render();
  } finally {
    if (revision === generation) polling = false;
  }
}

async function update(path, method, values, onSaved = () => {}) {
  if (writing || !online) return;
  writing = true;
  generation += 1;
  polling = false;
  showNotice();
  render();
  try {
    const result = await request(path, method, values);
    // Writes answer with the current week; the page may be showing another one.
    cacheSnapshot(result);
    state = weekQuery() === 0 ? result : { ...result, stats: state.stats };
    playTimerCue(result);
    onSaved();
  } catch (error) {
    showNotice(error.message, true);
  } finally {
    writing = false;
    render();
    if (weekQuery() !== 0) refresh();
  }
}

for (const input of settingsControls) {
  input.addEventListener('change', () => {
    const value = input.type === 'checkbox' ? input.checked : input.value;
    update('/api/settings', 'PUT', { [input.dataset.setting]: value });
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
    showNotice('Rhythm saved.');
  });
});
for (const field of [personaText, speechVoice]) {
  field.addEventListener('input', () => {
    personaEdited = true;
    stopPhrase();
    renderPersona();
  });
}
personaForm.addEventListener('submit', (event) => {
  event.preventDefault();
  update('/api/settings', 'PUT', { persona: personaText.value, speechVoice: speechVoice.value }, () => {
    personaEdited = false;
    showNotice('Voice and persona saved.');
  });
});
for (const button of phraseButtons) {
  button.addEventListener('click', async () => {
    const sameClip = previewJob?.clip === button.dataset.phrase;
    const stopped = stopPhrase();
    const job = { clip: button.dataset.phrase, persona: personaText.value, speechVoice: speechVoice.value, pending: true };
    if (!sameClip) previewJob = job;
    renderPersona();
    if (sameClip) return;
    try {
      await stopped;
      if (previewJob !== job) return;
      const response = await fetch('/api/preview', {
        method: 'POST', cache: 'no-store', signal: AbortSignal.timeout(60000),
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ clip: job.clip, persona: job.persona, speechVoice: job.speechVoice }),
      });
      if (!response.ok) {
        const error = await response.json().catch(() => ({}));
        throw new Error(error.error ?? 'This preview could not play. Try again.');
      }
      if (response.headers.get('Content-Type')?.startsWith('audio/wav')) {
        const blob = await response.blob();
        if (previewJob !== job) return;
        job.url = URL.createObjectURL(blob);
        phraseAudio.src = job.url;
        await phraseAudio.play();
      } else {
        const prepared = await response.json();
        if (previewJob !== job) return;
        const { previewId } = await request('/api/preview/play', 'POST', prepared);
        if (previewJob !== job) {
          await request('/api/preview/stop', 'POST', { previewId });
          return;
        }
        job.speakerId = previewId;
      }
      job.pending = false;
      renderPersona();
    } catch (error) {
      if (previewJob !== job) return;
      stopPhrase();
      renderPersona();
      showNotice(error.message, true);
    }
  });
}
phraseAudio.addEventListener('ended', () => { stopPhrase(); renderPersona(); });
wakeInput.addEventListener('input', () => {
  phraseEdited = true;
  wakeInput.removeAttribute('aria-invalid');
});
wakeForm.addEventListener('submit', (event) => {
  event.preventDefault();
  const phrase = wakeInput.value.trim().toLowerCase().replace(/\s+/g, ' ');
  if (!/^[a-z']+( [a-z']+){0,3}$/.test(phrase)) {
    wakeInput.setAttribute('aria-invalid', 'true');
    showNotice('The wake phrase can be one to four words, using letters only.', true);
    wakeInput.focus();
    return;
  }
  update('/api/settings', 'PUT', { wakePhrase: phrase }, () => {
    phraseEdited = false;
    showNotice(`Clio now listens for “${phrase}”.`);
  });
});
chips.addEventListener('click', (event) => {
  const chip = event.target.closest('.chip');
  if (!chip) return;
  previewPhase = previewPhase === chip.dataset.phase ? undefined : chip.dataset.phase;
  renderPreview();
});

function changeWeek(change) {
  weekOffset = Math.min(0, weekOffset + change);
  generation += 1;
  polling = false;
  refresh(true);
}
weekPrevious.addEventListener('click', () => changeWeek(-1));
weekNext.addEventListener('click', () => changeWeek(1));
weekCurrent.addEventListener('click', () => changeWeek(-weekOffset));

for (const area of findAll('.model-stage')) {
  area.addEventListener('pointermove', (event) => {
    const bounds = area.getBoundingClientRect();
    const normalize = (coordinate, extent) => Math.min(1, Math.max(-1, coordinate / extent * 2 - 1));
    pointer = { x: normalize(event.clientX - bounds.left, bounds.width), y: normalize(event.clientY - bounds.top, bounds.height) };
    renderGaze();
  });
  area.addEventListener('pointerleave', () => {
    pointer = undefined;
    renderGaze();
  });
}
for (const option of artList.children) option.tabIndex = -1;
artButton.addEventListener('click', () => (artList.hidden ? openArt() : closeArt()));
artButton.addEventListener('keydown', (event) => {
  if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
    event.preventDefault();
    if (artList.hidden) openArt();
  }
});
artList.addEventListener('click', (event) => {
  const option = event.target.closest('[role="option"]');
  if (option) chooseArt(option);
});
artList.addEventListener('keydown', (event) => {
  const options = [...artList.children];
  const index = options.indexOf(document.activeElement);
  const moves = { ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: options.length - 1 };
  if (event.key in moves) {
    event.preventDefault();
    options[Math.min(options.length - 1, Math.max(0, moves[event.key]))].focus();
  } else if (event.key === 'Enter' || event.key === ' ') {
    event.preventDefault();
    if (index >= 0) chooseArt(options[index]);
  } else if (event.key === 'Escape' || event.key === 'Tab') {
    closeArt(event.key === 'Escape');
  }
});
document.addEventListener('pointerdown', (event) => {
  if (!event.target.closest('#art-dropdown')) closeArt();
});

find('.skip-link').addEventListener('click', (event) => {
  event.preventDefault();
  find('#main').focus();
});
window.addEventListener('hashchange', () => showPage(true));
document.addEventListener('visibilitychange', () => {
  if (!document.hidden) refresh();
});
state = readSnapshot();
showPage();
render();
renderPreview();
refresh();
window.setInterval(refresh, 1000);
requestAnimationFrame(() => requestAnimationFrame(() => document.body.classList.add('ready')));
