#!/usr/bin/env bash
# Startet Dashboard und Companion auf dem Pi als Hintergrunddienste.
#
#   scripts/clio.sh start [Optionen für den Companion, z. B. --demo]
#   scripts/clio.sh stop | status | logs
#
# Die Dienste gelten bis zum Stoppen oder Neustart des Pi.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${CLIO_PORT:-8080}"
DATA="${CLIO_DATA_DIR:-$HOME/.local/share/clio-dashboard/data}"
PYTHON="$ROOT/.venv/bin/python"
[ -x "$PYTHON" ] || PYTHON="$HOME/clio/.venv/bin/python"
UNITS=(clio-companion clio-dashboard)
KEY="${CLIO_ELEVENLABS_KEY_FILE:-$HOME/.config/clio/elevenlabs-key}"
AGENT="${CLIO_ELEVENLABS_AGENT_ID:-$(cat "$HOME/.config/clio/elevenlabs-agent-id" 2>/dev/null || true)}"
MODEL="${CLIO_VOSK_MODEL:-$ROOT/models/vosk-model-small-en-us-0.15}"
# Mit vorhandenem Modell hört Clio auf „Hey Clio“; CLIO_WAKE_WORD=0 schaltet das ab.
WAKE_WORD="${CLIO_WAKE_WORD:-$([ -d "$MODEL" ] && echo 1 || echo 0)}"

detect_duplex() {
    local nodes attempt
    for attempt in 1 2 3 4; do
        nodes=$(pw-cli ls Node 2>/dev/null || true)
        if [[ "$nodes" == *'node.name = "clio_echo_source"'* && "$nodes" == *'node.name = "clio_echo_sink"'* ]]; then
            echo "${CLIO_VOICE_DUPLEX:-1}"
            return
        fi
        systemctl --user is-active --quiet clio-echo-cancel || break
        sleep .25
    done
    echo 0
}

stop() {
    for unit in "${UNITS[@]}"; do
        systemctl --user stop "$unit" 2>/dev/null || true
        systemctl --user reset-failed "$unit" 2>/dev/null || true
    done
}

run() {  # Name, dann der Befehl
    local unit="$1"
    shift
    systemd-run --user --quiet --unit="$unit" --working-directory="$ROOT" \
        -p Restart=on-failure -p RestartSec=3s -E PYTHONUNBUFFERED=1 -E TZ=Europe/Berlin \
        -E CLIO_HOST=127.0.0.1 -E CLIO_PORT="$PORT" -E CLIO_TRACKING=companion \
        -E CLIO_PUBLIC_DIR="$ROOT/public" \
        -E CLIO_DATA_DIR="$DATA" -E CLIO_LOCAL_AUDIO="${CLIO_LOCAL_AUDIO:-1}" \
        -E CLIO_ALSA_DEVICE="${CLIO_ALSA_DEVICE:-default}" -E CLIO_ALSA_MIC="${CLIO_ALSA_MIC:-default}" \
        -E CLIO_WAKE_WORD="$WAKE_WORD" -E CLIO_ELEVENLABS_KEY_FILE="$KEY" -E CLIO_VOSK_MODEL="$MODEL" \
        -E CLIO_ELEVENLABS_AGENT_ID="$AGENT" -E CLIO_VOICE_DUPLEX="$DUPLEX" "$@"
}

case "${1:-}" in
    start)
        shift
        [ -x "$PYTHON" ] || { echo "Python-Umgebung fehlt, siehe docs/pi-einrichtung.md"; exit 1; }
        [ -d "$ROOT/models" ] || { echo "Modelle fehlen in $ROOT/models, siehe docs/pi-einrichtung.md"; exit 1; }
        stop
        DUPLEX=$(detect_duplex)
        # Auch das Dashboard braucht im Demo-Modus verkürzte Zeiten.
        DEMO_TIMES=0
        [[ " $* " == *" --demo "* ]] && DEMO_TIMES=1
        run clio-dashboard -E CLIO_DEMO_TIMES="$DEMO_TIMES" "$PYTHON" -m clio.server
        run clio-companion "$PYTHON" -m clio --dashboard-url "http://127.0.0.1:$PORT" "$@"
        sleep 3
        systemctl --user is-active "${UNITS[@]}" || { echo "Fehler, siehe: $0 logs"; exit 1; }
        echo "Clio läuft aus $ROOT, Dashboard auf Port $PORT."
        [ "$WAKE_WORD" = 1 ] && echo "Clio hört auf „Hey Clio“." || echo "Ohne Weckwort."
        ;;
    stop)
        stop
        echo "Clio ist gestoppt."
        ;;
    status)
        systemctl --user list-units --all "clio-*" --no-pager
        ;;
    logs)
        journalctl -f -n 50 --user-unit clio-dashboard --user-unit clio-companion
        ;;
    *)
        echo "Aufruf: $0 start [--demo] | stop | status | logs"
        exit 2
        ;;
esac
