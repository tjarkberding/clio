# Clio dashboard

Run the dashboard with Docker Compose on a development machine or a Raspberry Pi 5 running a 64-bit OS. On the Pi, the Companion provides live recognition and learning time.

```sh
docker compose up --build -d
```

Open [Clio on this computer](http://127.0.0.1:8080). The welcome page shows the current week's productivity. The **Companion** tab controls face art, activation, silent mode, face tracking for the eyes, and the animated paper-ball reminder. **Productivity** shows the daily breakdown. **Pomodoro** configures focus sessions and breaks.

Without Docker, run `python -m clio.server` from the project directory. It needs no extra packages and uses the timer-based preview unless `CLIO_TRACKING=companion` is set. Push-to-talk also needs `pip install -r requirements-voice.txt`.

The named `clio-data` volume preserves settings and tracked time between container restarts. Stop the dashboard with `docker compose down`.

## Configuration

Place any overrides in a `.env` file next to `compose.yaml`.

| Setting | Default | Effect |
| --- | --- | --- |
| `CLIO_BIND` | `127.0.0.1` | Address on the device running Docker. Set this to the Pi's LAN IP to open Clio from another device on a trusted network. |
| `CLIO_PORT` | `8080` | Host port for the dashboard. |
| `CLIO_TRACKING` | `companion` | Uses learning time reported by the Python Companion. Set `timer` for the older timer-based preview without a Pi. |
| `CLIO_DEMO` | `0` | Set to `1` to show labeled 10-hour sample statistics while the current week has zero recorded focus time. |
| `TZ` | `Europe/Berlin` | Time zone for time tracking and the weekly summary. |

After changing the file, run `docker compose up -d` to apply the settings.

## Raspberry Pi speaker playback

For spoken reminders through a speaker attached to the Pi, use the speaker override on Linux where the speaker is exposed as an ALSA device.

```sh
docker compose -f compose.yaml -f compose.speaker.yaml up --build -d
```

Run `aplay -l` on the Pi to list playback hardware and `aplay -L` to see ALSA device names. To select a specific output, set `CLIO_ALSA_DEVICE` in `.env` to a name from that list. The default is `default`. Use `ls -ln /dev/snd` to check the playback device's numeric group ID and set `CLIO_AUDIO_GID` if it differs from the default of `29`.

Clio plays the bundled **Refocus** and **Return to desk** clips offline. Each starts with a meow and uses an ElevenLabs character voice with a soft purr mixed under the words. You can preview both reminders or the standalone **Meow** from **Voice reminders** in the Companion tab. Silent mode stops both the browser preview and the Pi speaker.

During a focus block, Clio speaks once per distraction when it reaches the second escalation level (20 seconds by default, 10 with `--demo`). Timer-based clients without a Companion use 20 seconds. A visible face selects “Hey. Back to the task. You’ve got this.” An absent face selects “Come on back. Your focus block is still running.”

## Push-to-talk on Raspberry Pi 5

Connect a momentary button between an unused GPIO and ground. The default is **BCM GPIO 17** (header pin 11) and GND (for example, pin 9). The Companion's red LED also uses GPIO 17, so wire the button elsewhere and set `CLIO_PTT_GPIO` when you use both. Clio uses the Pi's internal pull-up. Connect a Linux ALSA microphone and speaker. A USB microphone or USB audio adapter is sufficient.

On the Pi, use `gpiodetect` to find the header GPIO chip labeled `pinctrl-rp1`. Set `CLIO_GPIO_CHIP` in `.env` if it differs from `/dev/gpiochip0`. Use `stat -c '%g' /dev/gpiochip0` with that device path to get the numeric group for `CLIO_GPIO_GID`. Set `CLIO_PTT_GPIO` if you wired another BCM pin. Use `arecord -L` to find the ALSA input name for `CLIO_ALSA_MIC`. Try `default` or a `plughw:` device so ALSA can convert the recording to 24 kHz. Playback uses the speaker settings above.

From the project directory on the Pi, run the following in Bash. When prompted, enter an ElevenLabs API key with access to the Realtime API. Compose mounts the key as a file for the Clio process.

```bash
clio_compose() {
  docker compose -f compose.yaml -f compose.speaker.yaml -f compose.ptt.yaml "$@"
}

(
  umask 077
  read -rsp 'ElevenLabs API key: ' clio_key
  printf '\n'
  printf '%s\n' "$clio_key" > .env.elevenlabs-key
)

clio_compose build
clio_image=$(clio_compose config --images)
clio_uid=$(docker run --rm --entrypoint id "$clio_image" -u)
sudo chown "$clio_uid" .env.elevenlabs-key
sudo chmod 0400 .env.elevenlabs-key
clio_compose up -d --wait
```

In the Companion tab, activate Clio and turn off Silent mode. Hold the button while asking a question, then release it to send. Clio listens for up to 15 seconds per press, then plays its kitten meow and the reply through the Pi speaker. The Companion tab shows the current voice status. Silent mode or deactivation cancels an active question.

Eleven Realtime v1 Mini generates the reply. The default voice is Peanut, the same character voice used for the reminders. Set `CLIO_ELEVENLABS_VOICE_ID` in `.env` to select another ElevenLabs voice from your account. The request sends the question audio and a snapshot of the active timer and real focus totals. When ElevenLabs returns transcripts, Clio can include the last exchange for follow-up questions within two minutes. Camera images stay on the Pi. Internet access is required for questions. The saved reminders play offline.

If voice is unavailable, run `clio_compose logs -f clio` and check the Pi's GPIO and ALSA device names and permissions. The `voice.question` field in `GET /api/state` reports the status for a Pi display client that wants to show listening, thinking, and speaking indicators.

## Connect the Raspberry Pi Companion

Start the dashboard on the Pi and set up the [camera and Python environment](docs/pi-einrichtung.md). Then start the Companion from the same checkout with its Python environment activated.

```sh
python -m clio --dashboard-url http://127.0.0.1:8080
```

On the Pi, `scripts/clio.sh start` runs the dashboard and the Companion together in the background, without Docker; add `--demo` for short times. Spoken reminders play on the Pi's default audio output unless you set `CLIO_LOCAL_AUDIO=0`, and the red LED on GPIO 17 lights up at the third escalation level ([hardware setup](docs/pi-einrichtung.md#rotes-licht)). `scripts/clio.sh stop`, `status` and `logs` manage them. Step-by-step instructions (German): [docs/starten.md](docs/starten.md). The services last until you stop them or reboot the Pi.

Use the address and port configured by `CLIO_BIND` and `CLIO_PORT` when they differ from the defaults. You can also set `CLIO_DASHBOARD_URL` in the Companion's environment. Running `python -m clio` without a dashboard URL keeps the standalone hardware test.

The Companion tab shows **Pi connected** and the current detection. Start, skip, and end focus blocks with the dashboard's Pomodoro controls. During a focus block, the Python Companion reports its cumulative learning time, including deductions determined by the detection logic. Home and Productivity use that measured total. The Pomodoro tab shows learning time next to elapsed time. Each block is assigned to its start date for daily and weekly statistics.

The eyes are light green in Chill mode when the desk is empty or during a break. In Neutral mode, the yellow eyes use the KIT Nova logo as the iris, even before starting a focus block. They follow your face when **Follow face with eyes** is on. During a focus block, a sustained distraction, including a visible phone, makes the eyes red at the first escalation level (10 seconds by default). When you refocus, Clio briefly shows green for Satisfied before returning to Neutral. The eyes can wake up outside a focus block, and distraction alerts run during focus.

The connection uses `POST /api/companion` for presence, normalized face coordinates, distraction status, and learning time. Camera images stay on the Pi. After five seconds without a report, the dashboard marks the Pi disconnected and keeps the last reported total. The existing `POST /api/observation` endpoint still accepts normalized gaze and optional productivity updates for timer-based clients.

- `GET /api/state` returns Companion settings, detection, gaze position, timer state, weekly statistics, and the current voice cue.
- `PUT /api/settings` saves only the fields supplied in the JSON body.
- `POST /api/timer` accepts `{"action":"start"}`, `{"action":"stop"}`, or `{"action":"skip"}` from the dashboard or a physical button client.
- `GET /api/health` checks the web server.

The dashboard previews face art and the paper-ball animation in the browser.
