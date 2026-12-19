// LaneSure demo page. Tokens live in sessionStorage only (this tab); every piece of server text is shown with textContent, never as HTML.
(function () {
  "use strict";
  var KEY = "lanesure.tokens";
  var $ = function (id) { return document.getElementById(id); };
  function newId() { return (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : "c-" + Date.now() + "-" + Math.random().toString(16).slice(2); }
  var conversationId = newId();
  var pending = null; // a spoken question waiting for the user's confirmation

  // ---- stored tokens --------------------------------------------------------------------------------------------
  function load() { try { return JSON.parse(sessionStorage.getItem(KEY) || "{}"); } catch (e) { return {}; } }
  function save(t) { sessionStorage.setItem(KEY, JSON.stringify(t)); }
  function decode(token) {
    try {
      var p = token.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      p += "=".repeat((4 - p.length % 4) % 4);
      return JSON.parse(decodeURIComponent(escape(atob(p))));
    } catch (e) { return null; }
  }
  function describe(c) {
    if (!c) return null;
    var exp = c.exp ? new Date(c.exp * 1000) : null;
    var left = exp ? Math.round((exp.getTime() - Date.now()) / 60000) : null;
    return { typ: c.typ, sub: c.sub, role: c.role || (c.act_for && c.act_for.roles ? c.act_for.roles.join(", ") : ""), exp: exp, left: left };
  }
  function refreshPersonas(selected) {
    var t = load(), sel = $("persona"), names = Object.keys(t);
    sel.textContent = "";
    if (!names.length) {
      var o = document.createElement("option"); o.value = ""; o.textContent = "No token stored yet"; sel.appendChild(o);
    }
    names.forEach(function (n) { var o = document.createElement("option"); o.value = n; o.textContent = n; sel.appendChild(o); });
    if (selected && t[selected]) sel.value = selected;
    showWho();
  }
  function current() { var t = load(); return t[$("persona").value] || null; }
  function showWho() {
    var box = $("who"), tok = current();
    box.textContent = "";
    if (!tok) { box.textContent = "No identity selected. Load a personas file or paste a token below."; return; }
    var d = describe(decode(tok));
    if (!d) { box.textContent = "This does not look like a token."; return; }
    var parts = [["Type", d.typ], ["Id", d.sub], [d.typ === "application" ? "May act as" : "Role", d.role || "none"],
                 ["Expires", d.exp ? d.exp.toLocaleString() + (d.left < 0 ? " (expired)" : " (in " + d.left + " min)") : "unknown"]];
    parts.forEach(function (p, i) {
      if (i) box.appendChild(document.createTextNode("   |   "));
      var b = document.createElement("b"); b.textContent = p[0] + ": "; box.appendChild(b);
      box.appendChild(document.createTextNode(String(p[1])));
    });
  }
  $("persona").addEventListener("change", function () { conversationId = newId(); showWho(); });   // a new identity starts a new conversation
  $("forget").addEventListener("click", function () { sessionStorage.removeItem(KEY); conversationId = newId(); refreshPersonas(); });
  $("add").addEventListener("click", function () {
    var tok = $("token").value.trim(); if (!tok) return;
    var d = describe(decode(tok)); var name = $("label").value.trim() || (d ? d.sub + " (" + d.typ + ")" : "token");
    var t = load(); t[name] = tok; save(t); $("token").value = ""; $("label").value = ""; refreshPersonas(name);
  });
  $("file").addEventListener("change", function (ev) {
    var f = ev.target.files[0]; if (!f) return;
    var r = new FileReader();
    r.onload = function () {
      try {
        var incoming = JSON.parse(r.result), t = load(), first = null;
        Object.keys(incoming).forEach(function (k) { if (typeof incoming[k] === "string") { t[k] = incoming[k]; first = first || k; } });
        save(t); refreshPersonas(first);
      } catch (e) { showError("That file is not a JSON object of label to token."); }
    };
    r.readAsText(f); ev.target.value = "";
  });

  // ---- asking ---------------------------------------------------------------------------------------------------
  function showError(msg) {
    var out = $("out"); out.textContent = ""; out.className = "err"; out.textContent = msg;
  }
  function el(tag, cls, text) { var e = document.createElement(tag); if (cls) e.className = cls; if (text !== undefined) e.textContent = text; return e; }
  function render(question, data, ms) {
    var card = el("div", "hist");
    card.appendChild(el("div", "q", question));
    var badge = el("span", "badge " + (data.refused ? "refused" : data.value === "not_found" ? "nf" : "ok"),
                   data.refused ? "refused" : data.value === "not_found" ? "not found" : "answered");
    card.appendChild(badge);
    card.appendChild(el("div", "answer", data.answer));
    if (data.value !== null && data.value !== undefined) {
      var v = el("div", "value"); v.appendChild(document.createTextNode("Value: ")); v.appendChild(el("code", "", String(data.value))); card.appendChild(v);
    }
    if (data.sources && data.sources.length) {
      card.appendChild(el("div", "muted", "Sources"));
      var ul = el("ul", "sources"); data.sources.forEach(function (s) { ul.appendChild(el("li", "", s)); }); card.appendChild(ul);
    }
    var meta = el("div", "meta");
    meta.appendChild(el("span", "", "Conversation: " + conversationId));
    meta.appendChild(el("span", "", "Time: " + ms + " ms"));
    card.appendChild(meta);
    var out = $("out"); out.textContent = ""; out.className = "";
    var h = $("history"); h.insertBefore(card, h.firstChild);
    out.appendChild(el("div", "muted", "Latest answer is at the top of the list below."));
  }
  function ask(question) {
    var tok = current();
    if (!tok) { showError("Select or add a token first. The service refuses every question without one."); return; }
    if (!question.trim()) return;
    $("ask").disabled = true;
    var body = { question: question, conversation_id: conversationId };
    var t0 = performance.now();
    fetch("/ask", { method: "POST", headers: { "Content-Type": "application/json", "Authorization": "Bearer " + tok }, body: JSON.stringify(body) })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, body: j }; });
      })
      .then(function (res) {
        var ms = Math.round(performance.now() - t0);
        if (res.status === 401) { showError("The service did not accept this token (401). It may be expired or revoked."); return; }
        if (res.status === 403) { showError("This identity is not allowed to ask that (403)."); return; }
        if (res.status === 429) { showError("Too many requests just now. Try again in a minute."); return; }
        if (res.status !== 200 || typeof res.body.answer !== "string") { showError("The service could not answer (" + res.status + ")."); return; }
        render(question, res.body, ms);
        speakAnswer(res.body);
      })
      .catch(function () { showError("Could not reach the service."); })
      .then(function () { $("ask").disabled = false; });
  }
  $("ask").addEventListener("click", function () { ask($("question").value); });
  $("question").addEventListener("keydown", function (e) { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) ask($("question").value); });
  $("newconv").addEventListener("click", function () { conversationId = newId(); $("history").textContent = ""; $("out").className = "muted"; $("out").textContent = "New conversation."; });

  // ---- voice: speech in (with read-back before sending) and speech out ---------------------------------------------
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var synth = window.speechSynthesis;
  var rec = null, listening = false;
  $("voicehint").textContent = (SR ? "Speech input is available in this browser." : "Speech input is not supported in this browser; type the question instead.") +
    (synth ? " Spoken answers are available." : " Spoken answers are not supported here.");
  if (!SR) $("mic").disabled = true;
  if (!synth) $("speak").disabled = true;

  // Spoken claim numbers come out as "CL 26 0004802" or "c l twenty six ..."; put them in the written form so the lookup finds them.
  function normaliseIds(text) {
    var t = text.replace(/\bC\.?\s*L\.?\s*[-\s]*(\d{2})\s*[-\s]*(\d{7})\b/gi, function (m, a, b) { return "CL-" + a + "-" + b; });
    t = t.replace(/\bC\.?\s*L\.?\s*[-\s]*(\d{2})\s*[-\s]*(\d{3,4})\s*[-\s]*(\d{3,4})\b/gi, function (m, a, b, c) { return b + c ? "CL-" + a + "-" + (b + c) : m; });
    return t;
  }
  function idsIn(text) {
    return (text.match(/\bCL-\d{2}-\d{7}\b|\b(?:CU|ST|GR|G|PL)-\d{2,}\b/gi) || []);
  }
  function say(text) {
    if (!synth) return;
    synth.cancel();
    var u = new SpeechSynthesisUtterance(text); u.lang = "en-IN"; u.rate = 0.95; synth.speak(u);
  }
  function speakAnswer(data) {
    if (!$("speak").checked || !synth) return;
    var plain = data.answer.replace(/"[^"]*"/g, "").replace(/\s+/g, " ").trim();   // the quoted clause text stays on screen
    var src = data.sources && data.sources.length ? " Source: " + data.sources[0].replace(/_/g, " ").replace(/\.(pdf|docx|xlsx|md)/i, "") + "." : "";
    say(plain + src);
  }
  function askConfirmed(text) {
    $("confirm").classList.add("hidden"); pending = null; $("question").value = text; ask(text);
  }
  function startListening() {
    rec = new SR(); rec.lang = "en-IN"; rec.interimResults = false; rec.maxAlternatives = 1;
    rec.onresult = function (ev) {
      var heard = normaliseIds(ev.results[0][0].transcript.trim());
      $("question").value = heard; pending = heard;
      var ids = idsIn(heard);
      $("heard").textContent = "\u201C" + heard + "\u201D";
      $("heard-ids").textContent = ids.length ? "Claim, policy or person ids heard: " + ids.join(", ") + ". Please confirm they are right." : "";
      $("confirm").classList.remove("hidden");
      // Read it back, spelling out any id, so a misheard digit is caught before anything is looked up.
      say("I heard: " + heard.replace(/\bCL-(\d{2})-(\d{7})\b/g, function (m, a, b) { return "claim " + a.split("").join(" ") + " " + b.split("").join(" "); }) + ". Is that right?");
      $("confirm-send").focus();
    };
    rec.onerror = function (e) { $("voicehint").textContent = "Speech input stopped: " + (e.error || "unknown") + ". You can type instead."; };
    rec.onend = function () { listening = false; $("mic").setAttribute("aria-pressed", "false"); $("mic").textContent = "Speak a question"; };
    rec.start(); listening = true; $("mic").setAttribute("aria-pressed", "true"); $("mic").textContent = "Listening... (click to stop)";
  }
  $("mic").addEventListener("click", function () {
    if (!SR) return;
    if (listening && rec) { rec.stop(); return; }
    if (synth) synth.cancel();
    $("confirm").classList.add("hidden");
    startListening();
  });
  $("confirm-send").addEventListener("click", function () { if (pending) askConfirmed($("question").value || pending); });
  $("confirm-edit").addEventListener("click", function () { $("confirm").classList.add("hidden"); $("question").focus(); });

  refreshPersonas();
})();
