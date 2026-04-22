/* eslint-disable prettier/prettier */
/* MMM-VoiceGPT.js
 * MagicMirror Module — Voice assistant via OpenAI GPT-4o-mini
 * Fluxo: Microfone → Python STT → Node → OpenAI → Python TTS → Áudio + UI
 */

Module.register("MMM-VoiceGPT", {

  defaults: {
    apiKey: "",                              // Obrigatório: sua OpenAI API key
    language: "pt-BR",                       // Idioma para reconhecimento de voz
    model: "gpt-4o-mini",                    // Modelo OpenAI
    systemPrompt: "Você é um assistente pessoal inteligente, conciso e prestativo. " +
                  "Responda em no máximo 3 frases diretas.",
    maxTokens: 400,                          // Limite de tokens da resposta
    showTranscript: true,                    // Mostrar o que o usuário disse
    showResponse: true,                      // Mostrar resposta em texto
    historySize: 6,                          // Mensagens no histórico (pares user/assistant)
    fadeTimeout: 30000,                      // ms para limpar UI (0 = desativado)
    pythonPath: "python3",                   // Caminho do executável Python
  },

  // ─── Estado interno ────────────────────────────────────────────────
  status: "initializing",
  transcript: "",
  response: "",
  errorMsg: "",
  conversationHistory: [],
  fadeTimer: null,

  // ─── Ciclo de vida ─────────────────────────────────────────────────
  start() {
    Log.info(`[MMM-VoiceGPT] Starting module — language: ${this.config.language}`);
    this.status = "initializing";
  },

  getStyles() {
    return ["MMM-VoiceGPT.css"];
  },

  notificationReceived(notification) {
    if (notification === "ALL_MODULES_STARTED") {
      this.sendSocketNotification("START", this.config);
    }
  },

  socketNotificationReceived(notification, payload) {
    switch (notification) {

      case "STATUS":
        this.status   = payload.status;
        this.errorMsg = "";
        break;

      case "TRANSCRIPT":
        this.transcript = payload.text;
        this.response   = "";
        this.clearFadeTimer();
        break;

      case "RESPONSE":
        this.response = payload.text;
        this.startFadeTimer();
        break;

      case "ERROR":
        this.errorMsg = payload.message;
        Log.error("[MMM-VoiceGPT] Error:", payload.message);
        break;
    }

    this.updateDom(300);
  },

  // ─── DOM ───────────────────────────────────────────────────────────
  getDom() {
    const wrap = document.createElement("div");
    wrap.className = "voicegpt-wrap";

    // Cabeçalho com ícone animado
    wrap.appendChild(this._buildHeader());

    // Fala do usuário
    if (this.config.showTranscript && this.transcript) {
      wrap.appendChild(this._buildBubble("user", this.transcript));
    }

    // Resposta do assistente
    if (this.config.showResponse && this.response) {
      wrap.appendChild(this._buildBubble("assistant", this.response));
    }

    // Mensagem de erro
    if (this.errorMsg) {
      const err = document.createElement("div");
      err.className = "voicegpt-error";
      err.textContent = "⚠ " + this.errorMsg;
      wrap.appendChild(err);
    }

    return wrap;
  },

  _buildHeader() {
    const header = document.createElement("div");
    header.className = `voicegpt-status voicegpt-status--${this.status}`;

    const icon = document.createElement("span");
    icon.className = "voicegpt-status__icon";
    icon.textContent = this._statusIcon();

    const label = document.createElement("span");
    label.className = "voicegpt-status__label";
    label.textContent = this._statusLabel();

    // Ondas animadas (apenas quando ouvindo ou falando)
    if (["listening", "speaking"].includes(this.status)) {
      const waves = document.createElement("span");
      waves.className = "voicegpt-waves";
      for (let i = 0; i < 4; i++) {
        const bar = document.createElement("span");
        bar.className = "voicegpt-waves__bar";
        waves.appendChild(bar);
      }
      header.appendChild(waves);
    }

    header.appendChild(icon);
    header.appendChild(label);
    return header;
  },

_buildBubble(role, text) {
    const bubble = document.createElement("div");
    bubble.className = `voicegpt-bubble voicegpt-bubble--${role}`;

    const ico = document.createElement("span");
    ico.className = "voicegpt-bubble__icon";
    ico.innerHTML = role === "user"
      ? `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><circle cx="12" cy="8" r="4"/><path d="M4 20c0-4 3.6-7 8-7s8 3 8 7"/></svg>`
      : `<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round"><path d="M12 2a8 8 0 0 1 8 8c0 5-8 13-8 13S4 15 4 10a8 8 0 0 1 8-8z"/><circle cx="12" cy="10" r="2.5"/></svg>`;

    const body = document.createElement("span");
    body.className = "voicegpt-bubble__text";
    body.textContent = text;

    bubble.appendChild(ico);
    bubble.appendChild(body);
    return bubble;
  },

  // ─── Helpers ───────────────────────────────────────────────────────
  _statusIcon() {
    return {
      initializing: "⏳",
      passive:      "👁",
      ready:        "🎤",
      listening:    "🎤",
      processing:   "⚙",
      //thinking:     "🧠",
      speaking:     "🔊",
      wake:         "✨",
      offline:      "📵",
    }[this.status] ?? "❓";
  },

  _statusLabel() {
    return {
      initializing: "Inicializando...",
      passive:      `Diga "${this.config.wakeWord || 'hey mirror'}"...`,
      ready:        "Pronto",
      listening:    "Ouvindo...",
      processing:   "Processando fala...",
      //thinking:     "Consultando IA...",
      speaking:     "Respondendo...",
      wake:         "Wake word detectada!",
      offline:      "Offline",
    }[this.status] ?? this.status;
  },

  startFadeTimer() {
    if (!this.config.fadeTimeout) return;
    this.clearFadeTimer();
    this.fadeTimer = setTimeout(() => {
      this.transcript = "";
      this.response   = "";
      this.updateDom(800);
    }, this.config.fadeTimeout);
  },

  clearFadeTimer() {
    if (this.fadeTimer) {
      clearTimeout(this.fadeTimer);
      this.fadeTimer = null;
    }
  },
});
