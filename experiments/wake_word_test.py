"""Hörtest: Wird „Hey Clio“ über das Bose-Mikrofon erkannt, und löst anderes Reden aus?

Läuft auf dem Pi, braucht vosk und das Modell vosk-model-small-en-us-0.15.
Es wird nichts gespeichert und nichts ins Netz geschickt.

    python wake_word_test.py MODELLORDNER
"""

import array
import json
import subprocess
import sys
import time

import vosk

RATE = 16000
CHUNK = RATE // 5 * 2  # 200 ms
PHASES = (("Sage 10-mal 'Hey Clio', jeweils mit ein paar Sekunden Pause.", 50),
          ("Jetzt normal reden, OHNE 'Hey Clio'.", 60))
# Ohne "hey cleo": Es klingt gleich und halbiert die Sicherheit. [unk] fängt alles andere auf.
GRAMMAR = ["hey clio", "[unk]"]


def listen(model, stream, seconds):
    recognizer = vosk.KaldiRecognizer(model, RATE, json.dumps(GRAMMAR))
    recognizer.SetWords(True)
    hits, peak, start = 0, 0, time.monotonic()
    recent, shown = 0, start
    while time.monotonic() - start < seconds:
        chunk = stream.read(CHUNK)
        if not chunk:
            sys.exit("arecord hat die Aufnahme beendet. Ist die Bose verbunden?")
        level = max(map(abs, array.array("h", chunk[:len(chunk) // 2 * 2])), default=0)
        peak, recent = max(peak, level), max(recent, level)
        if time.monotonic() - shown >= 5:  # zeigt, ob das Mikro gerade etwas hört
            print(f"  {time.monotonic() - start:5.1f} s  Pegel {recent}", flush=True)
            recent, shown = 0, time.monotonic()
        if recognizer.AcceptWaveform(chunk):
            hits += report(recognizer.Result(), time.monotonic() - start)
    hits += report(recognizer.FinalResult(), time.monotonic() - start)
    return hits, peak


def report(result, at):
    words = json.loads(result).get("result", [])
    hits = 0
    for first, second in zip(words, words[1:]):
        if first["word"] == "hey" and second["word"] == "clio":
            hits += 1
            print(f"  {at:5.1f} s  erkannt  (Sicherheit {first['conf']:.2f} / {second['conf']:.2f})",
                  flush=True)
    return hits


def main():
    vosk.SetLogLevel(-1)
    model = vosk.Model(sys.argv[1])
    recorder = subprocess.Popen(
        ["arecord", "--quiet", "--device=default", "--file-type=raw", "--format=S16_LE",
         f"--rate={RATE}", "--channels=1"], stdout=subprocess.PIPE)
    try:
        recorder.stdout.read(RATE * 2 * 2)  # 2 s, bis die Bose umgeschaltet hat
        summary = []
        for text, seconds in PHASES:
            print(f"\n>>> {text} ({seconds} s)", flush=True)
            summary.append(listen(model, recorder.stdout, seconds))
        (spoken, peak), (false, _) = summary
        print(f"\nErgebnis: {spoken} von 10 erkannt, {false} Fehlauslösungen beim Reden. "
              f"Spitzenpegel {peak} von 32767.")
    finally:
        recorder.terminate()
        recorder.wait()


if __name__ == "__main__":
    main()
