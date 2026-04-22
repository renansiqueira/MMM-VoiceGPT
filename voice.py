#!/usr/bin/env python3
"""
voice.py — MMM-VoiceGPT
========================
Responsabilidades:
  • Captura de áudio contínua via microfone (SpeechRecognition + PyAudio)
  • Detecção automática de silêncio (energy_threshold dinâmico)
  • STT: Google Speech Recognition (gratuito, sem chave, funciona no Pi)
  • TTS: gTTS → MP3 reproduzido via mpg123 (leve, disponível no Pi)
  • Comunicação bidirecional com Node via stdin/stdout (JSON-lines)

Protocolo stdout → Node:
  {"type": "status",     "data": "<estado>"}
  {"type": "transcript", "data": "<texto reconhecido>"}
  {"type": "tts_done"}
  {"type": "error",      "data": "<mensagem>"}

Protocolo stdin ← Node:
  {"action": "speak",  "text": "<texto para falar"}
  {"action": "resume"}
  {"action": "stop"}
"""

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

IS_WINDOWS = platform.system() == "Windows"
IS_PI      = platform.system() == "Linux"

sys.stdout.reconfigure(encoding='utf-8')
sys.stderr.reconfigure(encoding='utf-8')

# ─── Importações opcionais com mensagens amigáveis ────────────────────────────
try:
    import speech_recognition as sr
except ImportError:
    sys.stderr.write("[voice.py] ERRO: SpeechRecognition não instalado. "
                     "Execute: pip3 install SpeechRecognition --break-system-packages\n")
    sys.exit(1)

try:
    import pyaudio  # noqa: F401 — valida que PyAudio está disponível
except ImportError:
    sys.stderr.write("[voice.py] ERRO: PyAudio não instalado. "
                     "Execute: sudo apt install portaudio19-dev && "
                     "pip3 install PyAudio --break-system-packages\n")
    sys.exit(1)

try:
    from gtts import gTTS
except ImportError:
    sys.stderr.write("[voice.py] ERRO: gTTS não instalado. "
                     "Execute: pip3 install gTTS --break-system-packages\n")
    sys.exit(1)


# ─── Utilitários de I/O ───────────────────────────────────────────────────────
def send(msg_type: str, data=None):
    """Envia mensagem JSON para o Node via stdout."""
    payload = {"type": msg_type}
    if data is not None:
        payload["data"] = data
    try:
        sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
        sys.stdout.flush()
    except Exception as e:
        sys.stderr.write(f"[voice.py] Erro ao escrever stdout: {e}\n")


def send_status(status: str):
    send("status", status)


def send_error(msg: str):
    sys.stderr.write(f"[voice.py] ERRO: {msg}\n")
    send("error", msg)


# ─── Leitor de stdin em thread separada ──────────────────────────────────────
class StdinReader(threading.Thread):
    """Lê comandos JSON do Node via stdin de forma não-bloqueante."""

    def __init__(self, cmd_queue: queue.Queue):
        super().__init__(daemon=True)
        self.cmd_queue = cmd_queue

    def run(self):
        for raw_line in sys.stdin:
            line = raw_line.strip()
            if not line:
                continue
            try:
                cmd = json.loads(line)
                self.cmd_queue.put(cmd)
            except json.JSONDecodeError:
                sys.stderr.write(f"[voice.py] JSON inválido do Node: {line}\n")


# ─── Text-to-Speech ───────────────────────────────────────────────────────────
def _lang_short(language: str) -> str:
    """Extrai código de 2 letras do idioma (e.g. 'pt-BR' → 'pt')."""
    return language.split("-")[0].lower()


def play_tts(text: str, language: str, api_key: str, voice: str, speed: float):
    """Gera áudio via OpenAI TTS e reproduz com pygame."""
    send_status("speaking")
    tmp_path = None
    try:
        import urllib.request
        import urllib.error

        body = json.dumps({
            "model": "tts-1-hd",
            "input": text,
            "voice": voice,
            "speed": speed,
            "instructions": "Fale em português do Brasil, com sotaque brasileiro natural, seja claro e não pule palavras.",
        }).encode("utf-8")

        req = urllib.request.Request(
            "https://api.openai.com/v1/audio/speech",
            data=body,
            headers={
                "Authorization": f"Bearer {api_key}",
                "Content-Type": "application/json",
            },
            method="POST"
        )

        with tempfile.NamedTemporaryFile(suffix=".mp3", delete=False) as f:
            tmp_path = f.name

        with urllib.request.urlopen(req, timeout=30) as resp:
            with open(tmp_path, "wb") as f:
                f.write(resp.read())

        sys.stderr.write(f"[voice.py] TTS OpenAI gerado: {tmp_path}\n")

        if IS_WINDOWS:
            # Windows — pygame
            os.environ["PYGAME_HIDE_SUPPORT_PROMPT"] = "1"
            import pygame
            pygame.mixer.init()
            pygame.mixer.music.load(tmp_path)
            pygame.mixer.music.play()
            while pygame.mixer.music.get_busy():
                pygame.time.Clock().tick(10)
            pygame.mixer.music.stop()
            pygame.mixer.quit()
        else:
            # Raspberry Pi — mpg123 via ALSA
            subprocess.run(
                ["mpg123", "-q", tmp_path],
                timeout=120
            )

    except Exception as e:
        send_error(f"Erro no TTS: {e}")
    finally:
        if tmp_path and os.path.exists(tmp_path):
            try:
                os.unlink(tmp_path)
            except Exception:
                pass

    send("tts_done")


def _fallback_play(mp3_path: str):
    """Fallback: converte MP3 → WAV com ffmpeg e toca com aplay."""
    wav_path = mp3_path.replace(".mp3", ".wav")
    try:
        subprocess.run(
            ["ffmpeg", "-y", "-i", mp3_path, wav_path],
            capture_output=True, timeout=30
        )
        subprocess.run(["aplay", "-q", wav_path], capture_output=True, timeout=120)
    except Exception as e:
        sys.stderr.write(f"[voice.py] Fallback falhou: {e}\n")
    finally:
        if os.path.exists(wav_path):
            try:
                os.unlink(wav_path)
            except Exception:
                pass


# ─── Reconhecimento de fala ───────────────────────────────────────────────────
def recognize_audio(recognizer: sr.Recognizer, audio: sr.AudioData, language: str) -> str | None:
    """Envia áudio ao Google STT e retorna texto ou None."""
    try:
        text = recognizer.recognize_google(audio, language=language)
        return text.strip() if text and text.strip() else None
    except sr.UnknownValueError:
        return None   # silêncio ou fala ininteligível
    except sr.RequestError as e:
        send_error(f"Erro no serviço STT: {e}")
        return None


# ─── Loop principal ───────────────────────────────────────────────────────────
def main():
    language  = sys.argv[1] if len(sys.argv) > 1 else "pt-BR"
    api_key   = sys.argv[2] if len(sys.argv) > 2 else ""
    voice     = sys.argv[3] if len(sys.argv) > 3 else "nova"
    speed     = float(sys.argv[4]) if len(sys.argv) > 4 else 1.0
    wake_word = sys.argv[5].strip().lower() if len(sys.argv) > 5 else ""

    sys.stderr.write(f"[voice.py] Iniciando — idioma: {language}, wake word: '{wake_word}'\n")

    cmd_queue: queue.Queue = queue.Queue()
    stdin_reader = StdinReader(cmd_queue)
    stdin_reader.start()

    recognizer = sr.Recognizer()
    recognizer.energy_threshold       = 400
    recognizer.dynamic_energy_threshold = False
    recognizer.pause_threshold         = 0.9
    recognizer.non_speaking_duration   = 0.5
    recognizer.phrase_threshold        = 0.3

    # Se wake word definida, começa no modo passivo
    is_passive = bool(wake_word)
    is_waiting = False

    send_status("initializing")

    try:
        with sr.Microphone() as source:
            sys.stderr.write("[voice.py] Calibrando ruído ambiente (2 s)...\n")
            #recognizer.adjust_for_ambient_noise(source, duration=2)
            sys.stderr.write(f"[voice.py] Energy threshold fixo: {recognizer.energy_threshold}\n")
            
            # Status inicial
            send_status("passive" if is_passive else "listening")

            while True:

                # ── Verifica comandos do Node ──────────────────────────────────
                while not cmd_queue.empty():
                    try:
                        cmd = cmd_queue.get_nowait()
                        action = cmd.get("action", "")

                        if action == "stop":
                            sys.stderr.write("[voice.py] Recebido 'stop'. Encerrando.\n")
                            return

                        elif action == "speak":
                            text = cmd.get("text", "")
                            if text:
                                is_waiting = False
                                play_tts(text, language, api_key, voice, speed)
                                
                                # Áudio terminou — agora inicia a janela
                                active_window = 7
                                is_passive = False
                                send_status("listening")
                                sys.stderr.write(f"[voice.py] Janela ativa por {active_window}s\n")
                                
                                def _return_passive():
                                    nonlocal is_passive
                                    time.sleep(active_window)
                                    if not is_waiting:
                                        is_passive = bool(wake_word)
                                        sys.stderr.write(f"[voice.py] Janela ativa encerrada — voltando ao modo passivo\n")
                                        send_status("passive" if is_passive else "listening")
                                
                                threading.Thread(target=_return_passive, daemon=True).start()

                        elif action == "resume":
                            is_waiting = False
                            is_passive = bool(wake_word)
                            send_status("passive" if is_passive else "listening")

                    except queue.Empty:
                        break

                # ── Aguarda Node responder ─────────────────────────────────────
                if is_waiting:
                    time.sleep(0.05)
                    continue

                # ── Captura áudio ──────────────────────────────────────────────
                try:
                    audio = recognizer.listen(
                        source,
                        timeout=1.5,
                        phrase_time_limit=20
                    )
                except sr.WaitTimeoutError:
                    continue
                except OSError as e:
                    send_error(f"Erro no microfone: {e}")
                    time.sleep(2)
                    continue

                # ── Transcrição ────────────────────────────────────────────────
                #send_status("processing")
                transcript = recognize_audio(recognizer, audio, language)

                if not transcript:
                    send_status("passive" if is_passive else "listening")
                    continue

                # ── Modo passivo: só reage à wake word ────────────────────────
                if is_passive:
                    if _wake_word_detected(transcript, wake_word):
                        sys.stderr.write(f"[voice.py] Wake word detectada: {transcript}\n")
                        send("wake", transcript)
                        is_passive = False

                        # Extrai o comando que veio junto com a wake word
                        transcript_lower = transcript.lower()
                        wake_idx = transcript_lower.find(wake_word)
                        if wake_idx != -1:
                            # Wake word encontrada exatamente — pega o que vem depois
                            command = transcript[wake_idx + len(wake_word):].strip()
                        else:
                            # Wake word fuzzy — remove as primeiras N palavras (quantidade da wake word)
                            wake_parts_count = len(wake_word.split())
                            command = " ".join(transcript.split()[wake_parts_count:]).strip()

                        if command:
                            # Já tem comando junto — processa direto sem esperar nova fala
                            sys.stderr.write(f"[voice.py] Comando extraído da wake word: {command}\n")
                            send("transcript", command)
                            is_waiting = True
                        else:
                            # Só a wake word — aguarda o comando na próxima fala
                            send_status("listening")

                    else:
                        sys.stderr.write(f"[voice.py] Ignorado (passivo): {transcript}\n")
                        send_status("passive")      # continua aguardando

                # ── Modo ativo: processa o comando normalmente ─────────────────
                else:
                    sys.stderr.write(f"[voice.py] Transcrição: {transcript}\n")
                    send("transcript", transcript)
                    is_waiting = True

    except KeyboardInterrupt:
        sys.stderr.write("[voice.py] Interrompido pelo usuário.\n")
    except Exception as e:
        send_error(f"Erro fatal: {e}")
        sys.exit(1)

def _wake_word_detected(transcript: str, wake_word: str) -> bool:
    """Detecta wake word com tolerância a erros de transcrição."""
    transcript_lower = transcript.lower()
    
    # Verificação exata primeiro
    if wake_word in transcript_lower:
        return True
    
    # Verificação fuzzy — divide em palavras e compara cada uma
    wake_parts = wake_word.split()
    transcript_parts = transcript_lower.split()
    
    for wake_part in wake_parts:
        best = difflib.get_close_matches(wake_part, transcript_parts, n=1, cutoff=0.7)
        if not best:
            return False
    return True


if __name__ == "__main__":
    main()
