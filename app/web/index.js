// LaneSure Claims Desk UI.
// Security model: authenticates via POST /auth/login (or a single signed access token).
// The active signed token is kept in sessionStorage for this tab only (cleared on Sign out or tab close).
// Passwords and conversation answers are never persisted to storage, and all dynamic text uses textContent.
(function () {
  "use strict";
  var SESSION_KEY = "lanesure.session";
  var $ = function (id) { return document.getElementById(id); };
  function newId() {
    return (window.crypto && crypto.randomUUID) ? crypto.randomUUID() : "c-" + Date.now() + "-" + Math.random().toString(16).slice(2);
  }

  var JWT_RE = /^[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+\.[A-Za-z0-9_-]+$/;
  var ROLE_LABELS = {
    customer: "Customer",
    claims_executive: "Claims Executive",
    claims_manager: "Claims Manager",
    administrator: "Administrator",
    application: "Application"
  };

  var sessionToken = null;
  var sessionInfo = null;
  var conversationId = newId();
  var historyEntries = [];
  var sessionEpoch = 0;
  var pending = null;
  var inflight = null;  // AbortController of the question being answered, so a new conversation or a sign-out discards it

  // ---- token decoding & session storage -------------------------------------------------------------------------
  function decodeJwt(token) {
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

  function describeSession(token) {
    var c = decodeJwt(token);
    if (!c || !c.sub || !c.typ) return null;
    var expMs = typeof c.exp === "number" ? c.exp * 1000 : null;
    if (expMs !== null && expMs <= Date.now()) return null;
    return {
      sub: String(c.sub),
      typ: String(c.typ),
      role: c.role ? String(c.role) : "",
      scope: c.scope ? String(c.scope) : "",
      exp: expMs ? new Date(expMs) : null
    };
  }

  function saveSession(token) {
    try { sessionStorage.setItem(SESSION_KEY, token); } catch (e) { /* keep in memory only */ }
  }
  function loadSession() {
    try { return sessionStorage.getItem(SESSION_KEY) || null; } catch (e) { return null; }
  }
  function clearStoredSession() {
    try { sessionStorage.removeItem(SESSION_KEY); } catch (e) { /* ignore */ }
  }

  function showLoginAlert(id, msg) {
    var el = $(id);
    if (!el) return;
    el.textContent = msg || "";
    if (msg) el.classList.remove("hidden");
    else el.classList.add("hidden");
  }

  function formatExpiry(exp) {
    if (!exp) return "";
    var mins = Math.max(0, Math.round((exp.getTime() - Date.now()) / 60000));
    if (mins < 60) return "Expires in " + mins + " min";
    var hrs = Math.floor(mins / 60);
    var rem = mins % 60;
    return "Expires in " + hrs + "h" + (rem ? " " + rem + "m" : "");
  }

  function resetConversation() {
    if (inflight) { try { inflight.abort(); } catch (e) { /* already finished */ } inflight = null; }
    $("ask").disabled = false;
    conversationId = newId();
    historyEntries = [];
    resetPendingVoice();
    $("history").textContent = "";
    var out = $("out");
    out.className = "muted";
    out.textContent = "Nothing asked yet.";
  }

  function resetPendingVoice() {
    pending = null;
    $("confirm").classList.add("hidden");
  }

  function setView(authenticated) {
    if (authenticated) {
      $("login-view").classList.add("hidden");
      $("app-view").classList.remove("hidden");
      document.title = "LaneSure Claims Desk Assistant";
    } else {
      $("app-view").classList.add("hidden");
      $("login-view").classList.remove("hidden");
      document.title = "LaneSure Claims Desk — Sign In";
    }
  }

  function activateSession(token, opts) {
    var info = describeSession(token);
    if (!info) {
      showLoginAlert("login-error", "This session token is invalid or has expired.");
      return false;
    }
    if (info.typ === "application") {
      // an application token must say whom it acts for, and this page sends no acting user: the server would answer 403 to every question
      showLoginAlert("login-error", "Application tokens can't be used on this page. Sign in with your own ID and password, or paste a user token.");
      return false;
    }
    sessionEpoch++;
    sessionToken = token.trim();
    sessionInfo = info;
    saveSession(sessionToken);
    resetConversation();

    $("acct-id").textContent = info.sub;
    var roleKey = info.role || info.typ;
    $("acct-role").textContent = ROLE_LABELS[roleKey] || roleKey;
    $("acct-exp").textContent = formatExpiry(info.exp);

    var isAdmin = info.typ === "administrator";
    $("admin-card").classList.toggle("hidden", !isAdmin);
    $("ask-card").classList.toggle("hidden", isAdmin);
    $("answers-card").classList.toggle("hidden", isAdmin);

    showLoginAlert("login-error", "");
    showLoginAlert("login-notice", "");
    $("password").value = "";
    $("access-token").value = "";
    setView(true);
    if (!isAdmin && !(opts && opts.silent)) $("question").focus();
    return true;
  }

  function signOut(reason) {
    if (synth) synth.cancel();
    sessionEpoch++;
    sessionToken = null;
    sessionInfo = null;
    clearStoredSession();
    resetConversation();
    $("question").value = "";
    $("password").value = "";
    $("access-token").value = "";
    setView(false);
    showLoginAlert("login-error", reason || "");
    if (!reason) showLoginAlert("login-notice", "");
    $("user-id").focus();
  }

  // ---- login flows ----------------------------------------------------------------------------------------------
  $("toggle-pw").addEventListener("click", function () {
    var input = $("password");
    var showing = input.type === "text";
    input.type = showing ? "password" : "text";
    $("toggle-pw").textContent = showing ? "Show" : "Hide";
    $("toggle-pw").setAttribute("aria-label", showing ? "Show password" : "Hide password");
    $("toggle-pw").setAttribute("aria-pressed", String(!showing));
    input.focus();
  });

  $("login-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var userId = $("user-id").value.trim();
    var password = $("password").value;
    showLoginAlert("login-notice", "");
    if (!userId || !password) {
      showLoginAlert("login-error", "Please enter both your ID and password.");
      return;
    }
    var btn = $("login-submit");
    btn.disabled = true;
    btn.textContent = "Signing in\u2026";
    showLoginAlert("login-error", "");
    fetch("/auth/login", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ user_id: userId, password: password })
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, body: j }; });
      })
      .then(function (res) {
        if (res.status === 200 && res.body && typeof res.body.token === "string") {
          activateSession(res.body.token);
          return;
        }
        if (res.status === 404) {
          $("token-fallback").open = true;
          showLoginAlert("login-error", "Password sign-in is disabled on this server. Sign in with an access token below.");
          return;
        }
        if (res.status === 429) {
          showLoginAlert("login-error", (res.body && res.body.detail) || "Too many failed sign-in attempts. Please wait a minute and try again.");
          return;
        }
        if (res.status === 401 || res.status === 422) {
          showLoginAlert("login-error", (res.body && res.body.detail) || "Invalid ID or password.");
          $("password").value = "";
          $("password").focus();
          return;
        }
        showLoginAlert("login-error", "Could not sign in right now (" + res.status + "). Please try again.");
      })
      .catch(function () {
        showLoginAlert("login-error", "Could not reach the authentication service.");
      })
      .then(function () {
        btn.disabled = false;
        btn.textContent = "Sign in";
      });
  });

  $("token-form").addEventListener("submit", function (ev) {
    ev.preventDefault();
    var tok = $("access-token").value.trim();
    if (!tok) {
      showLoginAlert("login-error", "Paste a signed access token to continue.");
      return;
    }
    activateSession(tok);
  });

  $("signout").addEventListener("click", function () { signOut(""); });

  // ---- asking ---------------------------------------------------------------------------------------------------
  function el(tag, cls, text) {
    var e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text !== undefined) e.textContent = text;
    return e;
  }

  function showError(msg) {
    var out = $("out");
    out.textContent = "";
    out.className = "err";
    out.textContent = msg;
  }

  // The server says what kind of reply this is (X-Answer-Status); a clarifying question, a partial answer, a time-out or a failure
  // must not be shown as a plain "Answered". Without the header the old rules apply.
  var STATUS_LABELS = {
    answered: ["ok", "Answered"], clarify: ["clar", "Needs more detail"], partial: ["clar", "Partly answered"],
    not_found: ["nf", "Not found"], refused: ["refused", "Refused"], unavailable: ["err", "Unavailable"], error: ["err", "Error"]
  };
  function statusOf(entry) {
    var st = entry.status || (entry.data.refused ? "refused" : entry.data.value === "not_found" ? "not_found" : "answered");
    var hit = STATUS_LABELS[st] || STATUS_LABELS.answered;
    return { cls: hit[0], label: hit[1] };
  }

  function showSource(label, host) {
    host.textContent = "Loading…";
    fetch("/source?source=" + encodeURIComponent(label), {
      method: "GET",
      headers: { "Authorization": "Bearer " + sessionToken }
    })
      .then(function (r) { return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, body: j }; }); })
      .then(function (res) {
        host.textContent = "";
        if (res.status === 200 && typeof res.body.text === "string") {
          host.appendChild(el("div", "muted", res.body.file + " \u00b7 " + res.body.locator));
          host.appendChild(el("pre", "srctext", res.body.text));
        } else {
          host.textContent = "This source can't be shown (it may be a database record or not available to you).";
        }
      })
      .catch(function () { host.textContent = "Could not load this source."; });
  }

  function buildCard(entry) {
    var data = entry.data;
    var card = el("div", "hist");
    var head = el("div", "hist-head");
    head.appendChild(el("div", "q", entry.question));
    var kind = statusOf(entry);
    var badge = el("span", "badge " + kind.cls, kind.label);
    head.appendChild(badge);
    card.appendChild(head);
    card.appendChild(el("div", "answer", data.answer));
    if (data.value !== null && data.value !== undefined) {
      var v = el("div", "value");
      v.appendChild(document.createTextNode("Value: "));
      v.appendChild(el("code", "", String(data.value)));
      card.appendChild(v);
    }
    if (data.sources && data.sources.length) {
      card.appendChild(el("div", "muted", "Sources"));
      var ul = el("ul", "sources");
      data.sources.forEach(function (s) {
        var li = el("li", "");
        if (/^database/i.test(s)) { li.textContent = s; ul.appendChild(li); return; }
        var b = el("button", "linkbtn", s);
        b.type = "button";
        b.setAttribute("aria-expanded", "false");
        var host = el("div", "srcview hidden");
        b.addEventListener("click", function () {
          var open = !host.classList.contains("hidden");
          host.classList.toggle("hidden", open);
          b.setAttribute("aria-expanded", String(!open));
          if (!open && !host.firstChild) showSource(s, host);
        });
        li.appendChild(b);
        li.appendChild(host);
        ul.appendChild(li);
      });
      card.appendChild(ul);
    }
    var meta = el("div", "meta");
    meta.appendChild(el("span", "", "Conversation: " + entry.conversationId));
    meta.appendChild(el("span", "", "Time: " + entry.ms + " ms"));
    card.appendChild(meta);
    return card;
  }

  function ask(question) {
    if (!sessionToken || !sessionInfo) {
      signOut("Please sign in to ask a question.");
      return;
    }
    if (!question.trim()) return;
    if (sessionInfo.typ === "administrator") {
      showError("Administrator accounts cannot ask questions. Open the audit view instead.");
      return;
    }
    var reqEpoch = sessionEpoch;
    var reqConvId = conversationId;
    var body = { question: question, conversation_id: reqConvId };
    $("ask").disabled = true;
    var t0 = performance.now();
    var ctl = (typeof AbortController === "function") ? new AbortController() : null;
    inflight = ctl;
    // a response may be shown only if the sign-in and the conversation it was asked in are still the current ones
    function stale() { return reqEpoch !== sessionEpoch || reqConvId !== conversationId; }
    fetch("/ask", {
      method: "POST",
      headers: { "Content-Type": "application/json", "Authorization": "Bearer " + sessionToken },
      body: JSON.stringify(body),
      signal: ctl ? ctl.signal : undefined
    })
      .then(function (r) {
        return r.json().catch(function () { return {}; }).then(function (j) { return { status: r.status, body: j, answerStatus: r.headers.get("X-Answer-Status") || "" }; });
      })
      .then(function (res) {
        if (stale()) return;
        var ms = Math.round(performance.now() - t0);
        if (res.status === 401) {
          signOut("Your session has expired. Please sign in again.");
          return;
        }
        if (res.status === 403) { showError("Your account is not allowed to access that information (403)."); return; }
        if (res.status === 429) { showError("Too many requests just now. Please wait a moment and try again."); return; }
        if (res.status !== 200 || typeof res.body.answer !== "string") { showError("The service could not answer (" + res.status + ")."); return; }
        var entry = { question: question, data: res.body, ms: ms, conversationId: reqConvId, status: res.answerStatus };
        historyEntries.unshift(entry);
        var out = $("out");
        out.textContent = "";
        out.className = "";
        out.appendChild(el("div", "muted", "Latest answer is shown first."));
        var h = $("history");
        h.insertBefore(buildCard(entry), h.firstChild);
        if (sessionInfo) $("acct-exp").textContent = formatExpiry(sessionInfo.exp);
        speakAnswer(res.body);
      })
      .catch(function () {
        if (!stale()) showError("Could not reach the service.");
      })
      .then(function () {
        if (inflight === ctl) { inflight = null; $("ask").disabled = false; }
      });
  }

  $("ask").addEventListener("click", function () { ask($("question").value); });
  $("question").addEventListener("keydown", function (e) {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) ask($("question").value);
  });
  $("newconv").addEventListener("click", function () {
    resetConversation();
    $("out").textContent = "Started a new conversation.";
  });

  // ---- voice: speech in (with read-back confirmation) and speech out --------------------------------------------
  var SR = window.SpeechRecognition || window.webkitSpeechRecognition;
  var synth = window.speechSynthesis;
  var rec = null, listening = false;
  $("voicehint").textContent = (SR ? "Speech input is available in this browser." : "Speech input is not supported in this browser; type the question instead.") +
    (synth ? " Spoken answers are available." : " Spoken answers are not supported here.");
  if (!SR) $("mic").disabled = true;
  if (!synth) $("speak").disabled = true;

  var DIGIT_WORDS = { zero: "0", oh: "0", o: "0", one: "1", two: "2", three: "3", four: "4", for: "4", five: "5", six: "6", seven: "7", eight: "8", nine: "9" };
  // "one two three four" -> "1234"; "double five" -> "55"; "triple zero" -> "000". Only runs of four or more spoken digits are joined,
  // so ordinary words ("one claim", "for me") are left alone.
  function spokenDigits(text) {
    var word = "(?:(?:double|triple)\\s+)?(?:zero|oh|one|two|three|four|five|six|seven|eight|nine)";
    var run = new RegExp("\\b" + word + "(?:[\\s,.-]+" + word + "){3,}\\b", "gi");
    return text.replace(run, function (m) {
      var out = "", toks = m.toLowerCase().split(/[\s,.-]+/), mult = 1;
      toks.forEach(function (t) {
        if (t === "double") { mult = 2; return; }
        if (t === "triple") { mult = 3; return; }
        out += new Array(mult + 1).join(DIGIT_WORDS[t]);
        mult = 1;
      });
      return out;
    });
  }
  // A claim number is exactly CL-YY-NNNNNNN (two digits, then seven). Heard digits are accepted only when they make exactly nine.
  function normaliseIds(text) {
    var t = spokenDigits(text);
    t = t.replace(/\bC\.?\s*L\.?[\s-]*((?:\d[\s-]*){9})(?!\d)/gi, function (m, digits) {
      var d = digits.replace(/\D/g, "");
      return "CL-" + d.slice(0, 2) + "-" + d.slice(2);
    });
    return t;
  }
  function incompleteClaimId(text) {
    return /\bC\.?\s*L\.?[\s-]*\d/i.test(text) && !/\bCL-\d{2}-\d{7}\b/.test(text);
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
    var plain = data.answer.replace(/"[^"]*"/g, "").replace(/\s+/g, " ").trim();
    var src = data.sources && data.sources.length ? " Source: " + data.sources[0].replace(/_/g, " ").replace(/\.(pdf|docx|xlsx|md)/i, "") + "." : "";
    say(plain + src);
  }
  function askConfirmed(text) {
    resetPendingVoice();
    $("question").value = text;
    ask(text);
  }
  function startListening() {
    rec = new SR(); rec.lang = "en-IN"; rec.interimResults = false; rec.maxAlternatives = 1;
    rec.onresult = function (ev) {
      var heard = normaliseIds(ev.results[0][0].transcript.trim());
      $("question").value = heard; pending = heard;
      var ids = idsIn(heard);
      $("heard").textContent = "\u201C" + heard + "\u201D";
      $("heard-ids").textContent = ids.length ? "Claim, policy or person ids heard: " + ids.join(", ") + ". Please confirm they are right."
        : (incompleteClaimId(heard) ? "I heard part of a claim number, but not the full CL-YY-NNNNNNN (two digits, then seven). Please correct it before sending." : "");
      $("confirm").classList.remove("hidden");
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

  // ---- startup --------------------------------------------------------------------------------------------------
  fetch("/auth/config")
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (cfg) {
      if (cfg && cfg.login_enabled === false) {
        $("login-form").classList.add("hidden");
        $("token-fallback").open = true;
        showLoginAlert("login-notice", "Password sign-in is disabled on this server. Paste your signed access token below.");
      }
    })
    .catch(function () { /* leave form visible */ });

  var saved = loadSession();
  if (saved && describeSession(saved)) {
    activateSession(saved, { silent: true });
  } else {
    clearStoredSession();
    setView(false);
    $("user-id").focus();
  }
})();
