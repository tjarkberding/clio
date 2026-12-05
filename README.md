# Clio dashboard

Run the C++ dashboard with Docker Compose on a development machine or a Raspberry Pi 5 running a 64-bit OS.

```sh
docker compose up --build -d
```

Open [Clio on this computer](http://127.0.0.1:8080). The welcome page shows the current week's productivity. The **Companion** tab controls face art, activation, silent mode, face tracking for the eyes, and the animated paper-ball reminder. **Productivity** shows the daily breakdown. **Pomodoro** configures focus sessions and breaks.

The named `clio-data` volume preserves settings and tracked time between container restarts. Stop the dashboard with `docker compose down`.

## Configuration

Place any overrides in a `.env` file next to `compose.yaml`.

| Setting | Default | Effect |
| --- | --- | --- |
| `CLIO_BIND` | `127.0.0.1` | Address on the device running Docker. Set this to the Pi's LAN IP to open Clio from another device on a trusted network. |
| `CLIO_PORT` | `8080` | Host port for the dashboard. |
| `CLIO_DEMO` | `1` | Shows labeled sample statistics for the 10-hour welcome while the current week has zero recorded focus time. Set to `0` for live tracking only. |
| `TZ` | `Europe/Berlin` | Time zone for time tracking and the weekly summary. |

After changing the file, run `docker compose up -d` to apply the settings.

## Raspberry Pi speaker playback

For spoken reminders through a speaker attached to the Pi, use the speaker override on Linux where the speaker is exposed as an ALSA device.

```sh
docker compose -f compose.yaml -f compose.speaker.yaml up --build -d
```

Run `aplay -l` on the Pi to list playback hardware and `aplay -L` to see ALSA device names. To select a specific output, set `CLIO_ALSA_DEVICE` in `.env` to a name from that list. The default is `default`. Use `ls -ln /dev/snd` to check the playback device's numeric group ID and set `CLIO_AUDIO_GID` if it differs from the default of `29`.

Clio plays the bundled **Refocus** and **Return to desk** clips offline. Each starts with a meow and uses an ElevenLabs character voice with a soft purr mixed under the words. You can preview both reminders or the standalone **Meow** from **Voice reminders** in the Companion tab. Silent mode stops both the browser preview and the Pi speaker.

During a focus block, Clio speaks once per distraction when it reaches 20 seconds. A visible face selects “Hey. Back to the task. You’ve got this.” An absent face selects “Come on back. Your focus block is still running.”

## Push-to-talk on Raspberry Pi 5

Connect a momentary button between an unused GPIO and ground. The default is **BCM GPIO 17** (header pin 11) and GND (for example, pin 9). Clio uses the Pi's internal pull-up. Connect a Linux ALSA microphone and speaker. A USB microphone or USB audio adapter is sufficient.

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

## Raspberry Pi integration

Run face detection locally on the Raspberry Pi. Send the normalized face position to move the dashboard eye preview. The dashboard accepts numeric observation data and exposes the current controls for a Pi client.

```sh
curl -X POST http://127.0.0.1:8080/api/observation \
  -H 'Content-Type: application/json' \
  -d '{"x":0.3,"y":-0.2}'
```

Coordinates range from `-1` to `1`, with `0` at the center, positive X to the right, and positive Y downward. Send `{"x":null,"y":null}` when the Pi is online and sees no face. Observations expire after five seconds. The optional `productive` flag carries the Pi client's classification after its distraction tolerance has already been applied. Camera images stay on the Pi.

For `productive:false`, include `distractionSeconds` when the Pi knows the total uninterrupted time since the distraction began, including the first 10 seconds of tolerance. For example, `{"x":0.3,"y":-0.2,"productive":false,"distractionSeconds":20}` can trigger the refocus cue during a focus block. Clients that omit the duration can keep sending classified observations more often than every five seconds. Clio uses 10 seconds as the elapsed time at the first false report and waits for fresh reports to reach 20 seconds.

- `GET /api/state` returns Companion settings, gaze position, timer state, weekly statistics, and the current voice cue.
- `PUT /api/settings` saves only the fields supplied in the JSON body.
- `POST /api/timer` accepts `{"action":"start"}`, `{"action":"stop"}`, or `{"action":"skip"}` from the dashboard or a physical button client.
- `GET /api/health` checks the web server.

The dashboard previews face art and the paper-ball animation in the browser. The Pi client can read the saved activation, face art, gaze, and silent-mode settings to apply them to the Companion hardware.
