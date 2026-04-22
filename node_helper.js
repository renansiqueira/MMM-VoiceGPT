/* eslint-disable prettier/prettier */
/* node_helper.js
 * MMM-VoiceGPT — Backend Node.js
 * Gerencia processo Python, chama OpenAI via HTTPS nativo e retransmite eventos ao frontend.
 */

"use strict";

const NodeHelper = require("node_helper");
const { spawn }  = require("child_process");
const https      = require("https");
const path       = require("path");

// ─── Constantes ──────────────────────────────────────────────────────────────
const OPENAI_HOST = "api.openai.com";
const OPENAI_PATH = "/v1/chat/completions";

// ─── Helper principal ─────────────────────────────────────────────────────────
module.exports = NodeHelper.create({

  // ── Estado ──────────────────────────────────────────────────────────────────
  pythonProcess: null,
  config: null,
  lineBuffer: "",
  conversationHistory: [],   // Array de {role, content}

  // ── Inicialização ────────────────────────────────────────────────────────────
  start() {
    console.log("[MMM-VoiceGPT] node_helper started");
    this._welcomePlayed = false;
  },

  stop() {
    this._killPython();
  },

  // ── Recebe mensagens do frontend ─────────────────────────────────────────────
  socketNotificationReceived(notification, payload) {
    switch (notification) {

      case "START":
        this.config = payload;
        this.conversationHistory = [];
        this._startPython();
        break;

      case "STOP":
        this._killPython();
        break;
    }
  },

  // ── Inicia processo Python ───────────────────────────────────────────────────
  _startPython() {
    if (this.pythonProcess) {
      console.log("[MMM-VoiceGPT] Python já está rodando, reiniciando...");
      this._killPython();
    }

    const scriptPath = path.join(__dirname, "voice.py");
    const pythonBin  = (this.config && this.config.pythonPath) ? this.config.pythonPath : "python3";
    const language   = (this.config && this.config.language)   ? this.config.language   : "pt-BR";
    const voice     = this.config.ttsVoice || "nova";
    const apiKey   = this.config.apiKey   || "";
    const wakeWord        = this.config.wakeWordEnabled ? (this.config.wakeWord || "hey mirror") : "";
    const speed     = parseFloat(this.config.ttsSpeed) || 1.0;

    console.log(`[MMM-VoiceGPT] Iniciando Python: ${pythonBin} ${scriptPath} ${language}`);

    try {
      this.pythonProcess = spawn(pythonBin, [scriptPath, language, apiKey, voice, speed, wakeWord], {
        env: { 
          ...process.env, 
          PYTHONUNBUFFERED: "1", 
          PYTHONUTF8: "1",        
          PYTHONIOENCODING: "utf-8"
        },
      });
      this.pythonProcess.stdout.setEncoding("utf8");
      this.pythonProcess.stderr.setEncoding("utf8");
    } catch (err) {
      console.error("[MMM-VoiceGPT] Falha ao iniciar Python:", err.message);
      this.sendSocketNotification("ERROR", { message: "Falha ao iniciar Python: " + err.message });
      return;
    }

    this.lineBuffer = "";

    // ── stdout: mensagens JSON do Python ──────────────────────────────────────
    this.pythonProcess.stdout.on("data", (data) => {
      this.lineBuffer += data.toString();
      const lines = this.lineBuffer.split("\n");
      this.lineBuffer = lines.pop();           // guarda linha incompleta

      lines.forEach((line) => {
        const trimmed = line.trim();
        if (!trimmed) return;
        try {
          const msg = JSON.parse(trimmed);
          this._handlePythonMessage(msg);
        } catch (e) {
          console.warn("[MMM-VoiceGPT] JSON inválido do Python:", trimmed);
        }
      });
    });

    // ── stderr: logs de debug do Python ───────────────────────────────────────
    this.pythonProcess.stderr.on("data", (data) => {
      const lines = data.toString().split("\n").filter(l => l.trim());
      lines.forEach(line => {
        if (line.includes("pygame") || line.includes("SDL")) return;
        console.log("[MMM-VoiceGPT][Python]", line.trim());
      });
    });

    // ── Processo encerrado ────────────────────────────────────────────────────
    this.pythonProcess.on("close", (code, signal) => {
      console.warn(`[MMM-VoiceGPT] Python encerrou — código: ${code}, sinal: ${signal}`);
      this.pythonProcess = null;
      this.sendSocketNotification("STATUS", { status: "offline" });

      // Reinicia automaticamente após 5 s (exceto se encerrou voluntariamente)
      if (code !== 0 && signal !== "SIGTERM") {
        console.log("[MMM-VoiceGPT] Reiniciando Python em 5 s...");
        setTimeout(() => this._startPython(), 5000);
      }
    });

    this.pythonProcess.on("error", (err) => {
      console.error("[MMM-VoiceGPT] Erro no processo Python:", err.message);
      this.sendSocketNotification("ERROR", { message: "Erro no processo Python: " + err.message });
    });
  },

  _killPython() {
    if (this.pythonProcess) {
      try { this.pythonProcess.kill("SIGTERM"); } catch (_) {}
      this.pythonProcess = null;
    }
  },

  // ── Processa mensagens recebidas do Python ───────────────────────────────────
  _handlePythonMessage(msg) {
    switch (msg.type) {

      case "status":
        this.sendSocketNotification("STATUS", { status: msg.data });
        if (msg.data === "listening" || msg.data === "passive") {
          if (!this._welcomePlayed && this.config.welcomeEnabled !== false) {
            this._welcomePlayed = true;
            const welcome = this.config.welcomeMessage || "Olá! Estou pronto para te ajudar.";
            setTimeout(() => {
              this.sendSocketNotification("RESPONSE", { text: welcome });
              this._sendToPython({ action: "speak", text: welcome });
            }, 1000);
          }
        }
        break;

      case "wake":
        this.sendSocketNotification("STATUS", { status: "wake" });
        break;

      case "transcript":
        this.sendSocketNotification("TRANSCRIPT", { text: msg.data });
        this._callOpenAI(msg.data);
        break;

      case "tts_done":
        // TTS concluído — Python voltará a ouvir por conta própria
        break;

      case "error":
        this.sendSocketNotification("ERROR", { message: msg.data });
        break;

      default:
        console.log("[MMM-VoiceGPT] Mensagem Python desconhecida:", msg);
    }
  },

  // ── Envia comando JSON ao Python via stdin ───────────────────────────────────
  _sendToPython(cmd) {
    if (!this.pythonProcess || !this.pythonProcess.stdin.writable) {
      console.warn("[MMM-VoiceGPT] Python não está disponível para receber comando");
      return;
    }
    try {
      this.pythonProcess.stdin.write(JSON.stringify(cmd) + "\n");
    } catch (err) {
      console.error("[MMM-VoiceGPT] Erro ao escrever no stdin do Python:", err.message);
    }
  },

  // ── Chamada HTTP direta à API da OpenAI ─────────────────────────────────────
  _callOpenAI(userText) {
    if (!this.config || !this.config.apiKey) {
      this.sendSocketNotification("ERROR", { message: "API Key da OpenAI não configurada." });
      this._sendToPython({ action: "resume" });
      return;
    }

    //this.sendSocketNotification("STATUS", { status: "thinking" });

    // ── Monta histórico ──────────────────────────────────────────────────────
    const systemMsg = {
      role: "system",
      content: this.config.systemPrompt || "Você é um assistente útil e conciso.",
    };

    // Adiciona mensagem do usuário
    this.conversationHistory.push({ role: "user", content: userText });

    // Trunca histórico conforme historySize (pares de mensagens)
    const maxPairs = (this.config.historySize || 6);
    if (this.conversationHistory.length > maxPairs * 2) {
      this.conversationHistory = this.conversationHistory.slice(-maxPairs * 2);
    }

    const messages = [systemMsg, ...this.conversationHistory];

    // ── Body da requisição ────────────────────────────────────────────────────
    const requestBody = JSON.stringify({
      model:      this.config.model || "gpt-4o-mini",
      messages,
      max_tokens: this.config.maxTokens || 400,
      temperature: 0.7,
    });

    const options = {
      hostname: OPENAI_HOST,
      path:     OPENAI_PATH,
      method:   "POST",
      headers: {
        "Content-Type":   "application/json",
        "Authorization":  `Bearer ${this.config.apiKey}`,
        "Content-Length": Buffer.byteLength(requestBody),
      },
    };

    let rawData = "";

    const req = https.request(options, (res) => {
      res.setEncoding("utf8");
      res.on("data", (chunk) => { rawData += chunk; });
      res.on("end", () => {
        try {
          const parsed = JSON.parse(rawData);

          if (parsed.error) {
            console.error("[MMM-VoiceGPT] OpenAI API Error:", parsed.error);
            this.sendSocketNotification("ERROR", { message: parsed.error.message });
            this._sendToPython({ action: "resume" });
            return;
          }

          const assistantText = parsed.choices?.[0]?.message?.content?.trim();
          if (!assistantText) {
            throw new Error("Resposta vazia da API");
          }

          // Guarda resposta no histórico
          this.conversationHistory.push({ role: "assistant", content: assistantText });

          // Envia para o frontend exibir
          this.sendSocketNotification("RESPONSE", { text: assistantText });

          // Envia para Python sintetizar a voz
          this._sendToPython({ action: "speak", text: assistantText });

        } catch (err) {
          console.error("[MMM-VoiceGPT] Erro ao processar resposta da OpenAI:", err.message, rawData.slice(0, 200));
          this.sendSocketNotification("ERROR", { message: "Falha ao processar resposta: " + err.message });
          this._sendToPython({ action: "resume" });
        }
      });
    });

    req.on("error", (err) => {
      console.error("[MMM-VoiceGPT] Erro HTTP:", err.message);
      this.sendSocketNotification("ERROR", { message: "Erro de rede: " + err.message });
      this._sendToPython({ action: "resume" });
    });

    req.setTimeout(20000, () => {
      req.destroy();
      console.error("[MMM-VoiceGPT] Timeout na chamada à OpenAI");
      this.sendSocketNotification("ERROR", { message: "Timeout na API OpenAI" });
      this._sendToPython({ action: "resume" });
    });

    req.write(requestBody);
    req.end();
  },
});