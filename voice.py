#!/usr/bin/env python3

import sys
import os
import json
import time
import queue
import threading
import tempfile
import subprocess
import difflib
import platform
from typing import Optional

IS_WINDOWS = platform.system() == "Windows"
IS_PI = platform.system() == "Linux"

# Compatibilidade stdout encoding

try:
sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')
except Exception:
pass

try:
import speech_recognition as sr
except ImportError:
sys.stderr.write("SpeechRecognition não instalado\n")
sys.exit(1)

try:
import pyaudio  # noqa
except ImportError:
sys.stderr.write("PyAudio não instalado\n")
sys.exit(1)

def send(msg_type: str, data=None):
payload = {"type": msg_type}
if data is not None:
payload["data"] = data
try:
sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
sys.stdout.flush()
except Exception as e:
sys.stderr.write(f"stdout error: {e}\n")

def send_status(status: str):
send("status", status)

def send_error(msg: str):
sys.stderr.write(f"ERRO: {msg}\n")
send("error", msg)

class StdinReader(threading.Thread):
def **init**(self, cmd_queue: queue.Queue):
super().**init**(daemon=True)
self.cmd_queue = cmd_queue

```
def run(self):
    for raw_line in sys.stdin:
        line = raw_line.strip()
        if not line:
            continue
        try:
            self.cmd_queue.put(json.loads(line))
        except Exception:
            pass
```

def play_tts(text: str, language: str, api_key: str, voice: str, speed: float):
send_status("speaking")
tmp_path = None

```
try:
    import urllib.request

    body = json.dumps({
        "model": "tts-1",
        "input": text,
        "voice": voice,
    }).encode("utf-8")

    req = urllib.request.Request(
        "https://api.openai.com/v1/audio/speech",
        data=body,
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        }
    )

    with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
        tmp_path = f.name

    with urllib.request.urlopen(req, timeout=30) as resp:
        with open(tmp_path, "wb") as f:
            f.write(resp.read())

    if IS_WINDOWS:
        try:
            os.startfile(tmp_path)
            time.sleep(3)
        except Exception:
            subprocess.run(["powershell", "-c", f"(New-Object Media.SoundPlayer '{tmp_path}').PlaySync();"])
    else:
        subprocess.run(["mpg123", "-q", tmp_path])

except Exception as e:
    send_error(f"TTS erro: {e}")
finally:
    if tmp_path and os.path.exists(tmp_path):
        try:
            os.unlink(tmp_path)
        except Exception:
            pass

send("tts_done")
```

def recognize_audio(recognizer, audio, language) -> Optional[str]:
if audio is None:
return None
try:
text = recognizer.recognize_google(audio, language=language)
return text.strip() if text else None
except Exception:
return None

def _wake_word_detected(transcript: str, wake_word: str) -> bool:
transcript_lower = transcript.lower()

```
if wake_word in transcript_lower:
    return True

wake_parts = wake_word.split()
transcript_parts = transcript_lower.split()

for part in wake_parts:
    if not difflib.get_close_matches(part, transcript_parts, n=1, cutoff=0.7):
        return False
return True
```

def main():
language = sys.argv[1] if len(sys.argv) > 1 else "pt-BR"
api_key = sys.argv[2] if len(sys.argv) > 2 else ""
voice = sys.argv[3] if len(sys.argv) > 3 else "nova"
speed = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
wake_word = sys.argv[5].lower() if len(sys.argv) > 5 else ""

```
cmd_queue = queue.Queue()
StdinReader(cmd_queue).start()

recognizer = sr.Recognizer()
recognizer.energy_threshold = 400

is_passive = bool(wake_word)
is_waiting = False

send_status("initializing")

try:
    with sr.Microphone() as source:
        send_status("listening")

        while True:
            while not cmd_queue.empty():
                cmd = cmd_queue.get()
                action = cmd.get("action")

                if action == "stop":
                    return

                if action == "speak":
                    play_tts(cmd.get("text", ""), language, api_key, voice, speed)
                    is_waiting = False

            if is_waiting:
                time.sleep(0.1)
                continue

            try:
                audio = recognizer.listen(source, timeout=2, phrase_time_limit=15)
            except Exception:
                continue

            transcript = recognize_audio(recognizer, audio, language)

            if not transcript:
                continue

            if is_passive:
                if _wake_word_detected(transcript, wake_word):
                    send("wake", transcript)
                    is_passive = False
            else:
                send("transcript", transcript)
                is_waiting = True

except Exception as e:
    send_error(str(e))
```

if **name** == "**main**":
main()
