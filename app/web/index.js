// LaneSure demo page. Tokens live in sessionStorage only (this tab); every piece of server text is shown with textContent, never as HTML.
(function () {
  "use strict";
  var KEY = "lanesure.tokens";
  var $ = function (id) { return document.getElementById(id); };
  function newId() { return (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : "c-" + Date.now() + "-" + Math.random().toString(16).slice(2); }
  var conversationId = newId();
  var pending = null; // a spoken question waiting for the user's confirmation

  // ---- stored tokens --------------------------------------------------------------------------------------------
  var JWT_RE = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/;
  function load() { try { var raw = JSON.parse(sessionStorage.getItem(KEY) || "{}"); return raw && typeof raw === "object" && !Array.isArray(raw) ? raw : {}; } catch (e) { return {}; } }
  function save(t) {
    try { sessionStorage.setItem(KEY, JSON.stringify(t)); return true; }
    catch (e) { showTokenMsg("Could not store tokens in this tab's session storage.", "err"); return false; }
  }
  function showTokenMsg(msg, cls) {
    var box = $("token-msg");
    if (!box) return;
    box.textContent = msg || "";
    box.className = msg ? (cls || "muted") : "";
  }
  function decode(token) {
    if (typeof token !== "string") return null;
    var trimmed = token.trim();
    if (!JWT_RE.test(trimmed)) return null;
    try {
      var p = trimmed.split(".")[1].replace(/-/g, "+").replace(/_/g, "/");
      p += "=".repeat((4 - p.length % 4) % 4);
      var obj = JSON.parse(decodeURIComponent(escape(atob(p))));
      return obj && typeof obj === "object" && !Array.isArray(obj) ? obj : null;
    } catch (e) { return null; }
  }
  function describe(c) {
    if (!c) return null;
    var exp = c.exp ? new Date(c.exp * 1000) : null;
    var left = exp ? Math.round((exp.getTime() - Date.now()) / 60000) : null;
    var actRoles = c.act_for && Array.isArray(c.act_for.roles) ? c.act_for.roles.slice() : [];
    var actIds = c.act_for && Array.isArray(c.act_for.ids) ? c.act_for.ids.slice() : [];
    return { typ: c.typ, sub: c.sub, role: c.role || "", scope: c.scope || "", actRoles: actRoles, actIds: actIds, exp: exp, left: left };
  }
  function defaultLabel(d) {
    if (!d) return "token";
    var tag = d.role || (d.typ === "administrator" ? "administrator" : d.typ) || "token";
    return d.sub ? d.sub + " (" + tag + ")" : tag;
  }
  function uniqueLabel(map, base, tok) {
    if (!Object.prototype.hasOwnProperty.call(map, base) || map[base] === tok) return base;
    var i = 2;
    while (Object.prototype.hasOwnProperty.call(map, base + " #" + i) && map[base + " #" + i] !== tok) i++;
    return base + " #" + i;
  }
  function optionLabel(name, tok) {
    var d = describe(decode(tok));
    if (!d) return name + " (not a valid token)";
    var parts = [];
    if (d.sub && name.indexOf(d.sub) === -1) parts.push(d.sub);
    var roleText = d.typ === "application" ? "application" : (d.role || d.typ || "");
    if (roleText && name.toLowerCase().indexOf(roleText.toLowerCase()) === -1) parts.push(roleText);
    var text = parts.length ? name + " \u2014 " + parts.join(", ") : name;
    if (d.left !== null && d.left < 0) text += " [expired]";
    return text;
  }
  function tokenFromEntry(val) {
    if (typeof val === "string") return val.trim();
    if (val && typeof val === "object" && !Array.isArray(val)) {
      if (typeof val.token === "string") return val.token.trim();
      if (typeof val.jwt === "string") return val.jwt.trim();
    }
    return null;
  }
  function unwrapPersonas(data) {
    if (!data || typeof data !== "object" || Array.isArray(data)) return data;
    var wrappers = ["personas", "tokens", "identities"];
    for (var i = 0; i < wrappers.length; i++) {
      var w = wrappers[i];
      if (Object.prototype.hasOwnProperty.call(data, w) && data[w] && typeof data[w] === "object") return data[w];
    }
    return data;
  }
  function extractPersonas(raw) {
    var data = unwrapPersonas(raw), entries = [], skipped = 0;
    if (Array.isArray(data)) {
      data.forEach(function (item) {
        var tok = tokenFromEntry(item);
        var d = describe(decode(tok));
        if (!d) { skipped++; return; }
        var label = (item && typeof item === "object" && (item.label || item.name)) ? String(item.label || item.name).trim() : defaultLabel(d);
        entries.push({ label: label || defaultLabel(d), token: tok });
      });
      return { entries: entries, skipped: skipped };
    }
    if (!data || typeof data !== "object") return null;
    Object.keys(data).forEach(function (k) {
      var tok = tokenFromEntry(data[k]);
      if (!decode(tok)) { skipped++; return; }
      var item = data[k];
      var label = (item && typeof item === "object" && (item.label || item.name)) ? String(item.label || item.name).trim() : k.trim();
      entries.push({ label: label || defaultLabel(describe(decode(tok))), token: tok });
    });
    return { entries: entries, skipped: skipped };
  }
  function syncRoleForId(actId, roles) {
    var sel = $("act-role");
    if (!sel || !roles.length || !actId) return;
    if (/^CU-/i.test(actId) && roles.indexOf("customer") !== -1) { sel.value = "customer"; return; }
    if (/^ST-/i.test(actId) && sel.value === "customer") {
      var staff = roles.filter(function (r) { return r !== "customer"; });
      if (staff.length) sel.value = staff[0];
    }
  }
  function syncActFor(d) {
    var row = $("act-row");
    if (!d || d.typ !== "application") { row.classList.add("hidden"); return; }
    row.classList.remove("hidden");
    var rSel = $("act-role"), prevRole = rSel.value;
    rSel.textContent = "";
    d.actRoles.forEach(function (r) { var o = document.createElement("option"); o.value = r; o.textContent = r; rSel.appendChild(o); });
    if (prevRole && d.actRoles.indexOf(prevRole) !== -1) rSel.value = prevRole;
    var idSelWrap = $("act-id-select-wrap"), idInpWrap = $("act-id-input-wrap"), iSel = $("act-id"), prevId = iSel.value;
    if (d.actIds.length) {
      idSelWrap.classList.remove("hidden"); idInpWrap.classList.add("hidden");
      iSel.textContent = "";
      d.actIds.forEach(function (id) { var o = document.createElement("option"); o.value = id; o.textContent = id; iSel.appendChild(o); });
      if (prevId && d.actIds.indexOf(prevId) !== -1) iSel.value = prevId;
      syncRoleForId(iSel.value, d.actRoles);
    } else {
      idSelWrap.classList.add("hidden"); idInpWrap.classList.remove("hidden");
    }
  }
  function actingUser() {
    var d = describe(decode(current()));
    if (!d || d.typ !== "application") return null;
    var role = $("act-role").value;
    var id = d.actIds.length ? $("act-id").value : $("act-id-input").value.trim();
    return { id: id, role: role };
  }
  function refreshPersonas(selected) {
    var t = load(), sel = $("persona"), names = Object.keys(t), prev = sel.value;
    sel.textContent = "";
    $("persona-count").textContent = names.length ? "(" + names.length + ")" : "";
    if (!names.length) {
      var o = document.createElement("option"); o.value = ""; o.textContent = "No token stored yet"; sel.appendChild(o);
      $("add-panel").open = true;
    } else {
      names.forEach(function (n) {
        var o = document.createElement("option");
        o.value = n;
        o.textContent = optionLabel(n, t[n]);
        sel.appendChild(o);
      });
      if (selected && Object.prototype.hasOwnProperty.call(t, selected)) sel.value = selected;
      else if (prev && Object.prototype.hasOwnProperty.call(t, prev)) sel.value = prev;
      else sel.value = names[0];
    }
    showWho();
  }
  function current() { var t = load(); return t[$("persona").value] || null; }
  function showWho() {
    var box = $("who"), tok = current(), adminLink = $("admin-link");
    box.textContent = "";
    adminLink.classList.add("hidden");
    if (!tok) {
      syncActFor(null);
      box.textContent = "No identity selected. Load a personas file or paste a token below.";
      return;
    }
    var d = describe(decode(tok));
    if (!d) { syncActFor(null); box.textContent = "This does not look like a signed token."; return; }
    syncActFor(d);
    if (d.typ === "administrator") adminLink.classList.remove("hidden");
    var roleField = d.typ === "application"
      ? ["May act as", (d.actRoles.join(", ") || "none") + (d.actIds.length ? " (" + d.actIds.length + " user ids)" : "")]
      : d.typ === "administrator"
        ? ["Scope", d.scope || "audit:read"]
        : ["Role", d.role || "none"];
    var parts = [["Type", d.typ], ["Id", d.sub], roleField,
                 ["Expires", d.exp ? d.exp.toLocaleString() + (d.left < 0 ? " (expired)" : " (in " + d.left + " min)") : "unknown"]];
    parts.forEach(function (p, i) {
      if (i) box.appendChild(document.createTextNode("   |   "));
      var b = document.createElement("b"); b.textContent = p[0] + ": "; box.appendChild(b);
      box.appendChild(document.createTextNode(String(p[1])));
    });
  }
  $("persona").addEventListener("change", function () { conversationId = newId(); showWho(); });   // a new identity starts a new conversation
  $("act-role").addEventListener("change", function () { conversationId = newId(); });
  $("act-id").addEventListener("change", function () {
    var d = describe(decode(current()));
    if (d && d.typ === "application") syncRoleForId($("act-id").value, d.actRoles);
    conversationId = newId();
  });
  $("act-id-input").addEventListener("change", function () { conversationId = newId(); });
  $("forget").addEventListener("click", function () {
    sessionStorage.removeItem(KEY); conversationId = newId(); showTokenMsg("Cleared stored tokens.", "muted"); refreshPersonas();
  });
  $("add").addEventListener("click", function () {
    var tok = $("token").value.trim(); if (!tok) return;
    var d = describe(decode(tok));
    if (!d) { showTokenMsg("That does not look like a signed JWT token.", "err"); return; }
    var t = load();
    var name = uniqueLabel(t, $("label").value.trim() || defaultLabel(d), tok);
    t[name] = tok;
    if (!save(t)) return;
    $("token").value = ""; $("label").value = "";
    showTokenMsg("Added identity: " + name + ".", "ok-msg");
    refreshPersonas(name);
  });
  $("file").addEventListener("change", function (ev) {
    var f = ev.target.files[0]; if (!f) return;
    var r = new FileReader();
    r.onerror = function () { showTokenMsg("Could not read that file.", "err"); };
    r.onload = function () {
      try {
        var parsed = extractPersonas(JSON.parse(r.result));
        if (!parsed) { showTokenMsg("That file is not a valid personas JSON file.", "err"); return; }
        if (!parsed.entries.length) {
          showTokenMsg("No valid signed tokens found in that file" + (parsed.skipped ? " (" + parsed.skipped + " entry/entries skipped)." : "."), "err");
          return;
        }
        var t = load(), first = null;
        parsed.entries.forEach(function (e) {
          var key = uniqueLabel(t, e.label, e.token);
          t[key] = e.token;
          first = first || key;
        });
        if (!save(t)) return;
        $("add-panel").open = false;
        showTokenMsg("Loaded " + parsed.entries.length + " persona" + (parsed.entries.length === 1 ? "" : "s") +
          (parsed.skipped ? " (skipped " + parsed.skipped + " non-token entry/entries)." : "."), parsed.skipped ? "warn-msg" : "ok-msg");
        refreshPersonas(first);
      } catch (e) { showTokenMsg("That file is not valid JSON.", "err"); }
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
    var d = describe(decode(tok));
    if (d && d.typ === "administrator") { showError("Administrator tokens are for the audit view (/admin/audit), not for asking questions."); return; }
    var body = { question: question, conversation_id: conversationId };
    if (d && d.typ === "application") {
      var u = actingUser();
      if (!u || !u.id || !u.role) { showError("Choose the acting role and user id for this application token first."); return; }
      body.user = u;
    }
    $("ask").disabled = true;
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
