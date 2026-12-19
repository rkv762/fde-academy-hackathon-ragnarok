import { h, icon, clear } from "../dom.js";
import { t, language } from "../i18n.js";
import { api, uploadAudio, ApiError } from "../api.js";
import { citeButton } from "./components.js";

const MAX_REC_MS = 30000;
const SILENCE_STOP_MS = 2000;
const NO_SPEECH_STOP_MS = 7000;
const SILENCE_RMS_THRESHOLD = 0.012;
const VAD_POLL_MS = 100;
const DEVANAGARI_RE = /[\u0900-\u097F]/;

function pickAudioMime() {
  if (typeof MediaRecorder === "undefined" || typeof MediaRecorder.isTypeSupported !== "function") return "";
  for (const m of ["audio/webm;codecs=opus", "audio/webm", "audio/ogg;codecs=opus", "audio/mp4"]) {
    if (MediaRecorder.isTypeSupported(m)) return m;
  }
  return "";
}

/** The assistant panel. With a claim number it asks with that claim already in context (a hint the server re-checks; it is never identity). */
export function assistantPanel({ claimNo, suggestions = [] } = {}) {
  const convo = `ws-${claimNo || "general"}-${Math.random().toString(36).slice(2, 8)}`;
  const log = h("div", { class: "assist-log", "aria-live": "polite", "aria-label": t("assist.title") });
  const box = h("textarea", { class: "input", rows: 2, placeholder: t("assist.ph"), "aria-label": t("assist.ph"), maxlength: 2000 });
  const send = h("button", { class: "btn", type: "button" }, t("assist.send"));
  const speak = h("input", { type: "checkbox", id: "speak-" + convo });
  const SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  const canRecord = typeof MediaRecorder !== "undefined" && !!(navigator.mediaDevices && navigator.mediaDevices.getUserMedia);
  const mic = (canRecord || SR) ? h("button", { class: "iconbtn", type: "button", "aria-pressed": "false", "aria-label": t("assist.mic"), title: t("assist.mic") }, icon("i-mic")) : null;
  const micStatus = h("div", { class: "hint", "aria-live": "polite" });
  let activeRec = null;
  let activeMedia = null;
  let activeStream = null;
  let activeAudioCtx = null;
  let vadTimer = null;
  let recTimer = null;
  let listening = false;
  let preferBrowserStt = false;
  const setMicState = (on, msg = "") => {
    listening = on;
    if (mic) {
      mic.setAttribute("aria-pressed", String(on));
      mic.setAttribute("aria-label", t(on ? "assist.mic_stop" : "assist.mic"));
      mic.title = t(on ? "assist.mic_stop" : "assist.mic");
    }
    micStatus.textContent = msg;
  };
  const stopTracks = () => {
    if (recTimer) { clearTimeout(recTimer); recTimer = null; }
    if (vadTimer) { clearInterval(vadTimer); vadTimer = null; }
    if (activeAudioCtx) { activeAudioCtx.close().catch(() => {}); activeAudioCtx = null; }
    if (activeStream) { activeStream.getTracks().forEach((tr) => tr.stop()); activeStream = null; }
  };

  async function ask(q) {
    q = (q || box.value).trim();
    if (!q) return;
    box.value = "";
    log.append(h("div", { class: "bubble me" }, q));
    const wait = h("div", { class: "bubble bot" }, t("assist.thinking"));
    log.append(wait);
    log.scrollTop = log.scrollHeight;
    send.disabled = true;
    try {
      const { data } = await api("/ask", { method: "POST", body: { question: q, conversation_id: convo, context: claimNo ? { claim_no: claimNo } : undefined } });
      const srcs = (data.sources || []).filter((s) => !s.startsWith("database"));
      const dbs = (data.sources || []).filter((s) => s.startsWith("database"));
      wait.className = "bubble bot" + (data.refused ? " refused" : "");
      clear(wait).append(data.answer, srcs.length || dbs.length ? h("div", { class: "sources" }, h("span", { class: "xs muted" }, t("assist.sources") + ": "),
        dbs.map((s) => h("span", { class: "chip neutral" }, s)), srcs.map((s) => citeButton(s))) : null);
      if (speak.checked && "speechSynthesis" in window) {
        const u = new SpeechSynthesisUtterance(data.answer);
        u.lang = DEVANAGARI_RE.test(data.answer) ? "hi-IN" : "en-IN";
        speechSynthesis.speak(u);
      }
    } catch (e) {
      wait.className = "bubble bot refused";
      wait.textContent = e instanceof ApiError && e.kind === "rate" ? t("signin.err_rate") : t("assist.error");
    } finally { send.disabled = false; log.scrollTop = log.scrollHeight; }
  }
  send.addEventListener("click", () => ask());
  box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } });

  function startBrowserStt() {
    if (!SR) { setMicState(false, t("assist.mic_unavailable")); return; }
    const r = new SR();
    let hasError = false;
    activeRec = r;
    r.lang = language() === "hi" ? "hi-IN" : "en-IN";
    r.interimResults = false;
    r.maxAlternatives = 1;
    r.onstart = () => { hasError = false; setMicState(true, t("assist.mic_listening")); };
    r.onresult = (ev) => {
      const text = ev.results?.[0]?.[0]?.transcript?.trim();
      if (text) box.value = text;
      setMicState(false, "");
    };
    r.onerror = (ev) => {
      hasError = true;
      const code = ev.error || "unknown";
      const key = code === "not-allowed" || code === "service-not-allowed"
        ? "assist.mic_denied"
        : code === "no-speech"
          ? "assist.mic_no_speech"
          : code === "network"
            ? "assist.mic_network"
            : "assist.mic_error";
      setMicState(false, t(key, { code }));
    };
    r.onend = () => {
      activeRec = null;
      setMicState(false, hasError ? micStatus.textContent : "");
    };
    try {
      r.start();
    } catch (e) {
      activeRec = null;
      setMicState(false, t("assist.mic_error", { code: e?.name || "start_failed" }));
    }
  }

  async function startWhisperRecording() {
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch (e) {
      const name = e?.name || "unknown";
      const key = name === "NotAllowedError" || name === "PermissionDeniedError" ? "assist.mic_denied" : "assist.mic_error";
      setMicState(false, t(key, { code: name }));
      return;
    }
    activeStream = stream;
    const mime = pickAudioMime();
    let recorder;
    try {
      recorder = mime ? new MediaRecorder(stream, { mimeType: mime }) : new MediaRecorder(stream);
    } catch (e) {
      stopTracks();
      setMicState(false, t("assist.mic_error", { code: e?.name || "recorder_failed" }));
      return;
    }
    activeMedia = recorder;
    const chunks = [];
    let skippedNoSpeech = false;
    recorder.ondataavailable = (ev) => { if (ev.data && ev.data.size > 0) chunks.push(ev.data); };
    recorder.onerror = (ev) => {
      stopTracks();
      activeMedia = null;
      setMicState(false, t("assist.mic_error", { code: ev.error?.name || "recorder_error" }));
    };
    recorder.onstop = async () => {
      stopTracks();
      activeMedia = null;
      if (skippedNoSpeech || !chunks.length) { setMicState(false, t("assist.mic_no_speech")); return; }
      const blob = new Blob(chunks, { type: recorder.mimeType || mime || "audio/webm" });
      if (mic) mic.disabled = true;
      setMicState(false, t("assist.mic_transcribing"));
      try {
        const { data } = await uploadAudio("/transcribe", blob);
        const text = (data.text || "").trim();
        if (!text) {
          setMicState(false, t("assist.mic_no_speech"));
          return;
        }
        box.value = text;
        const langCode = (data.language || "").toLowerCase();
        const langLabel = langCode === "hi" ? t("assist.mic_lang_hi") : langCode === "en" ? t("assist.mic_lang_en") : (langCode || "auto");
        setMicState(false, t("assist.mic_detected", { lang: langLabel }));
      } catch (e) {
        if (e instanceof ApiError && e.kind === "unavailable") {
          preferBrowserStt = true;
          setMicState(false, t("assist.mic_unavailable"));
        } else if (e instanceof ApiError && e.kind === "rate") {
          setMicState(false, t("signin.err_rate"));
        } else {
          setMicState(false, t("assist.mic_error", { code: e instanceof ApiError ? e.kind : "upload_failed" }));
        }
      } finally {
        if (mic) mic.disabled = false;
      }
    };
    recorder.start();
    setMicState(true, t("assist.mic_listening"));
    recTimer = setTimeout(() => { if (activeMedia && activeMedia.state === "recording") activeMedia.stop(); }, MAX_REC_MS);
    try {
      const AC = window.AudioContext || window.webkitAudioContext;
      if (AC) {
        const ctx = new AC();
        if (ctx.state === "suspended") ctx.resume().catch(() => {});
        const src = ctx.createMediaStreamSource(stream);
        const analyser = ctx.createAnalyser();
        analyser.fftSize = 1024;
        src.connect(analyser);
        const data = new Uint8Array(analyser.fftSize);
        const startedAt = Date.now();
        let lastSpeechAt = startedAt;
        let heardSpeech = false;
        activeAudioCtx = ctx;
        vadTimer = setInterval(() => {
          if (!activeMedia || activeMedia.state !== "recording") return;
          analyser.getByteTimeDomainData(data);
          let sum = 0;
          for (let i = 0; i < data.length; i++) {
            const v = (data[i] - 128) / 128;
            sum += v * v;
          }
          const rms = Math.sqrt(sum / data.length);
          const now = Date.now();
          if (rms > SILENCE_RMS_THRESHOLD) {
            heardSpeech = true;
            lastSpeechAt = now;
          } else if (heardSpeech && now - lastSpeechAt >= SILENCE_STOP_MS) {
            activeMedia.stop();
          } else if (!heardSpeech && now - startedAt >= NO_SPEECH_STOP_MS) {
            skippedNoSpeech = true;
            activeMedia.stop();
          }
        }, VAD_POLL_MS);
      }
    } catch { /* fall back to manual stop and MAX_REC_MS if Web Audio is unavailable */ }
  }

  if (mic) mic.addEventListener("click", () => {
    if (listening) {
      if (activeMedia && activeMedia.state === "recording") { activeMedia.stop(); return; }
      if (activeRec) { activeRec.stop(); return; }
    }
    if ("speechSynthesis" in window) speechSynthesis.cancel();
    if (canRecord && !preferBrowserStt) startWhisperRecording();
    else startBrowserStt();
  });
  return h("section", { class: "card assist", "aria-labelledby": "assist-h" },
    h("h2", { id: "assist-h" }, claimNo ? t("assist.title") : t("assist.title_general")),
    suggestions.length ? h("div", { class: "suggest" }, suggestions.map((s) => h("button", { type: "button", onclick: () => ask(t(`assist.suggest.${s}`)) }, t(`assist.suggest.${s}`)))) : null,
    log, box, h("div", { class: "row" }, send, mic, h("label", { class: "small row", for: "speak-" + convo }, speak, t("assist.speak"))), micStatus);
}
