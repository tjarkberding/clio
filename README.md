# Clio dashboard

Run the dashboard with Docker Compose on a development machine or a Raspberry Pi 5 running a 64-bit OS. On the Pi, the Companion provides live recognition and learning time.

```sh
docker compose up --build -d
```

Clio is a desk companion. A camera on the Raspberry Pi (Luxonis OAK-D Lite) watches whether you are working. Two displays show Clio's eyes, a red LED and a speaker back it up, and a microphone listens for "Hey Clio". Recognition runs on the Pi with MediaPipe; camera images never leave it ([ADR 0002](docs/adr/0002-kamerabilder-bleiben-auf-dem-pi.md), [ADR 0005](docs/adr/0005-oak-d-lite-statt-pi-kamera.md)). Terms such as Lernblock, Pause and Lernzeit are defined in [GLOSSARY.md](GLOSSARY.md).

Open [Clio on this computer](http://127.0.0.1:8080). The home page shows the current week's focus time, the timer, and a 3D model of Clio that you can turn with the mouse (it glides back after a second). The **Companion** tab controls face art, activation, silent mode, face tracking for the eyes, shooting mode, and the wake phrase, and lets you preview every eye state. **Stats** shows the daily breakdown, week by week. **Focus** runs and configures focus sessions and breaks.

Without Docker, run `python -m clio.server` from the project directory. It needs no extra packages and uses the timer-based preview unless `CLIO_TRACKING=companion` is set. Spoken questions also need `pip install -r requirements-voice.txt`.

The named `clio-data` volume preserves settings and tracked time between container restarts. Stop the dashboard with `docker compose down`.

## Configuration

Place any overrides in a `.env` file next to `compose.yaml`.

| Setting | Default | Effect |
| --- | --- | --- |
| `CLIO_BIND` | `127.0.0.1` | Address on the device running Docker. Set this to the Pi's LAN IP to open Clio from another device on a trusted network. |
| `CLIO_PORT` | `8080` | Host port for the dashboard. |
| `CLIO_TRACKING` | `companion` | Uses learning time reported by the Python Companion. Set `timer` for the older timer-based preview without a Pi. |
| `CLIO_DEMO` | `0` | Set to `1` to show labeled 10-hour sample statistics while the current week has zero recorded focus time. |
| `CLIO_DEMO_TIMES` | `0` | Set to `1` to give the break coaching its short demo times. `scripts/clio.sh start --demo` sets it itself. |
| `TZ` | `Europe/Berlin` | Time zone for time tracking and the weekly summary. |

After changing the file, run `docker compose up -d` to apply the settings.

## Raspberry Pi speaker playback

For spoken reminders through a speaker attached to the Pi, use the speaker override on Linux where the speaker is exposed as an ALSA device.

```sh
docker compose -f compose.yaml -f compose.speaker.yaml up --build -d
```

Run `aplay -l` on the Pi to list playback hardware and `aplay -L` to see ALSA device names. To select a specific output, set `CLIO_ALSA_DEVICE` in `.env` to a name from that list. The default is `default`. Use `ls -ln /dev/snd` to check the playback device's numeric group ID and set `CLIO_AUDIO_GID` if it differs from the default of `29`.

Use the Play buttons in the Companion tab to try the persona you are editing. Save it to use it for conversations and automatic reminders. The previews play through the Pi speaker while the Companion is connected. With the local dashboard, they play in the browser. Silent mode stops playback.

For local persona previews, put a key with ElevenLabs Text to Speech and Sound Effects access in the ignored `.env.elevenlabs-key` file and start the dashboard with `docker compose -f compose.yaml -f compose.persona.yaml up --build -d`. The key stays on the server. Clio also ships with default clips that work offline.

The Pi stores settings, focus history, and generated WAVs under `CLIO_DATA_DIR` (`~/.local/share/clio-dashboard/data` with `scripts/clio.sh`). Docker uses the persistent `clio-data` volume. The browser remembers the last confirmed settings, timer, and current-week stats so it can display them while the server reconnects.

During a focus block, Clio says “Come back” after the desk has been empty for four seconds. It gives one reminder per absence. Other distractions trigger “Hey. Back to the task. You’ve got this.” at the second escalation level (20 seconds by default, 10 with `--demo`). Timer-based clients without a Companion use 20 seconds.

## Break coaching

In a break, Clio helps you use it:

- At the start of a short break it suggests stretching, a glass of water or resting your eyes, never the same twice in a row. A long break has its own clip. If you have already left the desk, the suggestion is skipped.
- 60 seconds before the end (10 in demo mode) it warns you. Breaks shorter than that plus 30 seconds get no warning.
- If the Companion has seen you at the desk for the whole first half, Clio nudges you once to stand up. Gaps of up to 3 seconds do not count as getting up. Without a Companion there is no nudge.

Silent mode, a deactivated Clio and the **Break coaching** switch in the Companion tab turn it off, and a spoken question takes precedence. It does not change learning time. The clips are `break-stretch`, `break-water`, `break-eyes`, `long-break`, `break-ending` and `break-stand-up` in `public/audio/` (`.wav`); while a file is missing, Clio only writes that to the log.

## Ask Clio with "Hey Clio"

Clio listens through the microphone of the Bluetooth speaker. Say **"Hey Clio"** and ask a question in one breath or after a short pause. Set a wake phrase of one to four words in the Companion tab. It takes effect within a moment. The Pi recognizes the wake word locally with Vosk and sends the recorded question after it. Clio stops recording at the first pause or after 15 seconds, then plays its kitten meow and the reply. Before a key is set up, the wake word only appears in the log. [Pi setup](docs/pi-einrichtung.md#fragen-mit-hey-clio) · [ADR 0007](docs/adr/0007-ton-verlaesst-den-pi-erst-nach-dem-weckwort.md)

Say **"Hey Clio"** during the loading animation to discard the pending reply and start a fresh question. After answering, Clio listens for a follow-up for eight seconds. Ask it directly. Silence ends the conversation and brings back the wake word. Clio's eyes show when it is listening, thinking, or speaking.

On a Pi with the [echo-cancelled audio setup](docs/pi-einrichtung.md#sprachantworten-unterbrechen), say **“shut up”**, **“be quiet”**, or **“hör auf zu reden”** while Clio is thinking or speaking. The Pi recognizes these commands locally and stops the reply without speaking again. Clio’s expressions change with the reply’s audio level and wording. Other setups close the microphone before playback and wait `CLIO_SPEAKER_SWITCH_SECONDS` (default 2.5) for Bluetooth to switch profiles. Silent mode and deactivation close the microphone. The Companion tab shows the current voice status.

On the Pi, `scripts/clio.sh start` turns listening on when the Vosk model is in `models/`. Set `CLIO_ELEVENLABS_AGENT_ID` or save it in `~/.config/clio/elevenlabs-agent-id`. Keep the API key with ElevenAgents access in `~/.config/clio/elevenlabs-key`. Persona audio also requires Text to Speech and Sound Effects access. With Docker, set `CLIO_ELEVENLABS_AGENT_ID` in `.env`, put the model into `models/`, and save the key in `.env.elevenlabs-key` where the container user can read it. Then add the voice and speaker overrides.

```sh
docker compose -f compose.yaml -f compose.speaker.yaml -f compose.voice.yaml up --build -d
```

ElevenAgents supplies the language model, persona, and voice configured on the chosen agent. Set the agent to accept signed URLs, leave the first message empty, use PCM 24 kHz for both input and output, and enable the `audio`, `user_transcript`, `agent_response`, and `agent_response_complete` events. With only a Realtime API key configured, the existing Eleven Realtime v1 Mini path still works and accepts `CLIO_ELEVENLABS_VOICE_ID`.

Each question includes the current timer and real focus totals. Follow-ups include up to four earlier exchanges from the same conversation. Camera images stay on the Pi. Questions need internet access. Saved reminders play offline.

## Gestures

With the hand model installed ([Pi setup](docs/pi-einrichtung.md#gesten)), Clio reacts to two hand gestures. Without the model it runs as before, just without gestures.

- **Heart** (a heart formed with both hands): held for about one second during a focus block, Clio's eyes turn into hearts. It has no effect while the eyes are visibly angry or an ongoing distraction has reached the tolerance threshold.
- **Thumbs up** (one hand): held for about one second while Clio nags (angry eyes, announcement or red light), it stops until the interruption ends or you leave the desk. Learning time does not change.

## Companion options

`python -m clio` and `scripts/clio.sh start` accept these options. `--demo` shortens the times for a demonstration. The block and break length can also be set in the dashboard's Focus tab.

| Option | Effect |
| --- | --- |
| `--demo` | Short demo times (2 minute block, 30 second break) |
| `--block`, `--pause` | Length of a focus block and of a break, in seconds |
| `--tolerance` | Seconds before an interruption counts as a distraction |
| `--escalation S1 S2 S3` | Seconds per escalation level (angry eyes, announcement, red light) |
| `--unknown-gap` | Allowed gap in an interruption, in seconds |
| `--direction-duration`, `--working-direction` | Measure the working direction for this many seconds, or set it in degrees |
| `--head-turn-threshold` | Degrees from which the head counts as turned away |
| `--closed-score`, `--max-lowered` | Eyelid closure threshold and how far the head may be lowered |

Run `python -m clio --help` for the full list.

## Connect the Raspberry Pi Companion

Start the dashboard on the Pi and set up the [camera and Python environment](docs/pi-einrichtung.md). Then start the Companion from the same checkout with its Python environment activated.

```sh
python -m clio --dashboard-url http://127.0.0.1:8080
```

On the Pi, `scripts/clio.sh start` runs the dashboard and the Companion together in the background, without Docker; add `--demo` for short times. Spoken reminders play on the Pi's default audio output unless you set `CLIO_LOCAL_AUDIO=0`, and the red LED on GPIO 17 lights up at the third escalation level ([hardware setup](docs/pi-einrichtung.md#rotes-licht)). `scripts/clio.sh stop`, `status` and `logs` manage them. Step-by-step instructions (German): [docs/starten.md](docs/starten.md). The services last until you stop them or reboot the Pi.

Use the address and port configured by `CLIO_BIND` and `CLIO_PORT` when they differ from the defaults. You can also set `CLIO_DASHBOARD_URL` in the Companion's environment. Running `python -m clio` without a dashboard URL keeps the standalone hardware test.

The header shows **Clio connected** while the Pi reports, and the Companion tab shows the current eye state. Start, skip, and end focus blocks with the dashboard's Focus controls. During a focus block, the Python Companion reports its cumulative learning time, including deductions determined by the detection logic. Home and Stats use that measured total. The Focus tab shows learning time next to elapsed time. Each block is assigned to its start date for daily and weekly statistics.

The eyes are light green in Chill mode when the desk is empty or during a break. In Neutral mode, the yellow eyes use the KIT Nova logo as the iris, even before starting a focus block. They follow your face when **Follow face with eyes** is on. During a focus block, a sustained distraction, including a visible phone, makes the eyes red at the first escalation level (10 seconds by default). When you refocus, Clio briefly shows green for Satisfied before returning to Neutral. The eyes can wake up outside a focus block, and distraction alerts run during focus.

The connection uses `POST /api/companion` for presence, normalized face coordinates, distraction status, and learning time. Camera images stay on the Pi. After five seconds without a report, the dashboard marks the Pi disconnected and keeps the last reported total. The existing `POST /api/observation` endpoint still accepts normalized gaze and optional productivity updates for timer-based clients.

- `GET /api/state` returns Companion settings, detection, gaze position, timer state, weekly statistics, and the current voice cue. `GET /api/state?week=-1` shows the statistics of the week before (down to `-520`); `hasEarlier` tells whether anything was recorded before the shown week.
- `PUT /api/settings` saves only the fields supplied in the JSON body.
- `POST /api/timer` accepts `{"action":"start"}`, `{"action":"stop"}`, or `{"action":"skip"}` from the dashboard or a physical button client.
- `GET /api/health` checks the web server.

The dashboard previews every eye state and the face art on a 3D model of the housing in the browser. The model is the CAD export `public/clio-gehaeuse.stl`; the engravings are found by their depth and painted black, and the eyes are the live HTML eyes placed in the screen windows (see `public/model.js`). Replace the STL with a new export if the housing changes, and check the window and camera positions at the top of `model.js`. three.js is bundled in `public/vendor/`.
