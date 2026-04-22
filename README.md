# MMM-VoiceGPT

Módulo de assistente de voz com IA para [MagicMirror²](https://magicmirror.builders/).  
Fale com o espelho e receba respostas em voz e texto, com suporte a wake word.

---

## Fluxo de funcionamento

```
Microfone
   │
   ▼
voice.py — detecção de wake word + STT (Google Speech Recognition)
   │  {"type":"transcript","data":"..."}
   ▼
node_helper.js — envia para OpenAI via HTTPS
   │  POST api.openai.com/v1/chat/completions
   ▼
OpenAI API (gpt-4.1 / gpt-4o / gpt-4.1-mini...)
   │  {"action":"speak","text":"..."}
   ▼
voice.py — OpenAI TTS → MP3 → reprodução de áudio
   │
   ▼
MagicMirror — exibe status em tempo real
```

---

## Compatibilidade

| Plataforma | Suporte |
|---|---|
| Raspberry Pi OS Buster (10) | ✅ (via repositórios de arquivo) |
| Raspberry Pi OS Bullseye (11) | ✅ |
| Raspberry Pi OS Bookworm (12) | ✅ |
| Windows 10/11 | ✅ |

| Requisito | Versão mínima |
|---|---|
| Node.js | 18+ |
| Python | 3.7+ |
| MagicMirror² | 2.25+ |
| Microfone | USB ou integrado |

---

## Instalação — Raspberry Pi

### 1 — Clonar o módulo

```bash
cd ~/MagicMirror/modules
git clone https://github.com/renansiqueira/MMM-VoiceGPT.git
cd MMM-VoiceGPT
```

### 2 — Dependências do sistema

```bash
sudo apt install -y portaudio19-dev mpg123 alsa-utils python3-venv
```

> **Raspberry Pi OS Buster:** se o `apt` falhar com erro 404, corrija os repositórios primeiro:
> ```bash
> echo "deb http://archive.debian.org/debian buster main contrib non-free
> deb http://archive.debian.org/debian-security buster/updates main" | sudo tee /etc/apt/sources.list
> sudo apt-get update -o Acquire::Check-Valid-Until=false
> sudo apt install -y --allow-unauthenticated portaudio19-dev mpg123 python3-venv
> ```

### 3 — Instalar dependências Python

Use o script de instalação automático:

```bash
chmod +x install.sh
./install.sh
```

O script cria um virtualenv em `.venv` e instala todas as dependências. Ao final exibe o `pythonPath` correto para usar no `config.js`.

Ou manualmente:
```bash
python3 -m venv .venv
source .venv/bin/activate
pip install SpeechRecognition PyAudio requests
deactivate
```

### 4 — Configurar áudio (se necessário)

Verifique os dispositivos:
```bash
arecord -l   # lista microfones
aplay -l     # lista alto-falantes
```

Se o microfone não for o dispositivo padrão, edite `~/.asoundrc`:

```
pcm.!default {
    type asym
    playback.pcm "plughw:0,0"   # ajuste conforme aplay -l
    capture.pcm  "plughw:1,0"   # ajuste conforme arecord -l
}
ctl.!default {
    type hw
    card 0
}
```

Teste:
```bash
arecord -d 3 -f cd /tmp/test.wav && aplay /tmp/test.wav
```

### 5 — Iniciar o MagicMirror

```bash
cd ~/MagicMirror
npm start

# Modo headless (sem interface gráfica):
node serveronly
```

---

## Instalação — Windows

### 1 — Instalar Python 3.12

Baixe em **https://www.python.org/downloads/** e marque **"Add Python to PATH"** durante a instalação.

### 2 — Dependências Python

```powershell
cd C:\MagicMirror\modules\MMM-VoiceGPT
pip install SpeechRecognition PyAudio pygame requests
```

> Se o PyAudio falhar, instale o **Microsoft C++ Build Tools**:  
> https://visualstudio.microsoft.com/visual-cpp-build-tools/

### 3 — Iniciar o MagicMirror

```powershell
cd C:\MagicMirror
npm start
```

---

## Configuração — config.js

Adicione dentro do array `modules` no `config.js` do MagicMirror:

```javascript
{
  module: "MMM-VoiceGPT",
  position: "top_right",
  config: {
    apiKey: "sk-...",                 // Sua OpenAI API Key
    language: "pt-BR",               // Idioma do STT e TTS
    model: "gpt-4.1-mini",           // Modelo OpenAI
    systemPrompt: "Você é um assistente pessoal inteligente e conciso. Responda em no máximo 3 frases.",
    maxTokens: 400,
    historySize: 4,                  // Pares de mensagens no histórico
    ttsVoice: "nova",                // alloy | ash | coral | echo | fable | onyx | nova | sage | shimmer
    ttsSpeed: 1.0,                   // 0.25 até 4.0
    wakeWordEnabled: true,
    wakeWord: "GPT",                 // Palavra para ativar o assistente
    welcomeEnabled: true,
    welcomeMessage: "Olá! Estou pronto para te ajudar.",
    showTranscript: false,           // Exibir o que o usuário disse
    showResponse: false,             // Exibir resposta em texto
    fadeTimeout: 30000,              // ms para limpar UI (0 = desativado)
    pythonPath: "python3",           // Windows: "python" | Pi com venv: "/home/pi/MagicMirror/modules/MMM-VoiceGPT/.venv/bin/python3"
  }
},
```

---

## Opções de configuração

| Opção | Tipo | Padrão | Descrição |
|---|---|---|---|
| `apiKey` | string | `""` | OpenAI API Key — obrigatório |
| `language` | string | `"pt-BR"` | Idioma do STT e TTS |
| `model` | string | `"gpt-4o-mini"` | Modelo OpenAI |
| `systemPrompt` | string | — | Personalidade do assistente |
| `maxTokens` | number | `400` | Limite de tokens por resposta |
| `historySize` | number | `4` | Pares de mensagens no contexto |
| `ttsVoice` | string | `"nova"` | Voz do TTS |
| `ttsSpeed` | number | `1.0` | Velocidade da fala |
| `wakeWordEnabled` | bool | `false` | Ativa modo wake word |
| `wakeWord` | string | `"hey mirror"` | Palavra de ativação |
| `welcomeEnabled` | bool | `true` | Fala mensagem ao iniciar |
| `welcomeMessage` | string | — | Texto da boas-vindas |
| `showTranscript` | bool | `true` | Exibe fala do usuário |
| `showResponse` | bool | `true` | Exibe resposta em texto |
| `fadeTimeout` | number | `30000` | ms para limpar UI |
| `pythonPath` | string | `"python3"` | Caminho do executável Python |

---

## Vozes disponíveis (OpenAI TTS)

Ouça as vozes em: **https://platform.openai.com/playground/tts**

| Voz | Característica |
|---|---|
| `alloy` | Neutra e clara |
| `ash` | Masculina moderna |
| `coral` | Feminina expressiva |
| `echo` | Masculina suave |
| `fable` | Expressiva e dramática |
| `nova` | Feminina natural |
| `onyx` | Masculina profunda |
| `sage` | Neutra suave |
| `shimmer` | Feminina delicada |

---

## Modelos OpenAI disponíveis

| Modelo | Inteligência | Velocidade | Custo |
|---|---|---|---|
| `gpt-4o-mini` | ⭐⭐⭐ | ⚡⚡⚡ | $ |
| `gpt-4.1-mini` | ⭐⭐⭐⭐ | ⚡⚡⚡ | $$ |
| `gpt-4o` | ⭐⭐⭐⭐⭐ | ⚡⚡ | $$$ |
| `gpt-4.1` | ⭐⭐⭐⭐⭐ | ⚡⚡ | $$$$ |

---

## Solução de Problemas

### PyAudio não instala (Windows)
Instale o Microsoft C++ Build Tools:  
**https://visualstudio.microsoft.com/visual-cpp-build-tools/**

### PyAudio não instala (Pi)
```bash
sudo apt install portaudio19-dev python3-dev
source ~/MagicMirror/modules/MMM-VoiceGPT/.venv/bin/activate
pip install --force-reinstall PyAudio
deactivate
```

Teste se carregou corretamente:
```bash
~/MagicMirror/modules/MMM-VoiceGPT/.venv/bin/python3 -c "import pyaudio; print('PyAudio OK')"
```

### Microfone não detectado (Pi)
```bash
lsusb       # verifica se o USB foi reconhecido
arecord -l  # lista dispositivos de gravação
```

### Erro de porta em uso ao iniciar
```bash
# Linux/Pi
pkill -f "node serveronly" && npm start

# Windows
for /f "tokens=5" %a in ('netstat -ano ^| findstr :8080') do taskkill /PID %a /F
```

### Verificar conectividade com a OpenAI
```bash
curl -s https://api.openai.com/v1/models \
  -H "Authorization: Bearer SUA_CHAVE" | head -c 200
```

### Volume baixo (Pi)
```bash
alsamixer
amixer set Master 80%
```

---

## Estrutura do projeto

```
MMM-VoiceGPT/
├── MMM-VoiceGPT.js     Frontend — DOM, status, animações
├── MMM-VoiceGPT.css    Estilos do módulo
├── node_helper.js      Backend Node — OpenAI API + processo Python
├── voice.py            Python — STT, wake word, TTS, comunicação
├── requirements.txt    Dependências Python
├── install.sh          Script de instalação automático (Pi)
├── .gitignore
└── README.md           Este arquivo
```

---

## Licença

MIT — Livre para uso pessoal e comercial.