import { h, icon, clear } from "../dom.js";
import { t } from "../i18n.js";
import { api, ApiError } from "../api.js";
import { citeButton } from "./components.js";

/** The assistant panel. With a claim number it asks with that claim already in context (a hint the server re-checks; it is never identity). */
export function assistantPanel({ claimNo, suggestions = [] } = {}) {
  const convo = `ws-${claimNo || "general"}-${Math.random().toString(36).slice(2, 8)}`;
  const log = h("div", { class: "assist-log", "aria-live": "polite", "aria-label": t("assist.title") });
  const box = h("textarea", { class: "input", rows: 2, placeholder: t("assist.ph"), "aria-label": t("assist.ph"), maxlength: 2000 });
  const send = h("button", { class: "btn", type: "button" }, t("assist.send"));
  const speak = h("input", { type: "checkbox", id: "speak-" + convo });
  const rec = window.SpeechRecognition || window.webkitSpeechRecognition;
  const mic = rec ? h("button", { class: "iconbtn", type: "button", "aria-label": t("assist.mic"), title: t("assist.mic") }, icon("i-mic")) : null;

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
      if (speak.checked && "speechSynthesis" in window) speechSynthesis.speak(new SpeechSynthesisUtterance(data.answer));
    } catch (e) {
      wait.className = "bubble bot refused";
      wait.textContent = e instanceof ApiError && e.kind === "rate" ? t("signin.err_rate") : t("assist.error");
    } finally { send.disabled = false; log.scrollTop = log.scrollHeight; }
  }
  send.addEventListener("click", () => ask());
  box.addEventListener("keydown", (e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); ask(); } });
  if (mic) mic.addEventListener("click", () => {
    const r = new rec(); r.lang = "en-IN"; r.onresult = (ev) => { box.value = ev.results[0][0].transcript; }; r.start();
  });
  return h("section", { class: "card assist", "aria-labelledby": "assist-h" },
    h("h2", { id: "assist-h" }, claimNo ? t("assist.title") : t("assist.title_general")),
    suggestions.length ? h("div", { class: "suggest" }, suggestions.map((s) => h("button", { type: "button", onclick: () => ask(t(`assist.suggest.${s}`)) }, t(`assist.suggest.${s}`)))) : null,
    log, box, h("div", { class: "row" }, send, mic, h("label", { class: "small row", for: "speak-" + convo }, speak, t("assist.speak"))));
}
