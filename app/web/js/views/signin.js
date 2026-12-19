import { h, icon, clear } from "../dom.js";
import { t } from "../i18n.js";
import { login, loginWithToken } from "../auth.js";

/** The sign-in screen: ID and password, with the access-token route kept as a fallback. Failure messages are the same for an unknown ID and a wrong password. */
export function renderSignin(container, { reason, onSuccess, onLanguage, lang }) {
  const err = h("div", { class: "alert err hidden", role: "alert" });
  const note = h("div", { class: "alert info" + (reason ? "" : " hidden"), role: "status" }, reason ? t(reason === "expired" ? "signin.expired" : "signin.signed_out") : "");
  const id = h("input", { class: "input", id: "user-id", name: "user_id", type: "text", autocomplete: "username", spellcheck: "false", placeholder: t("signin.id_ph"), required: true });
  const pw = h("input", { class: "input", id: "password", name: "password", type: "password", autocomplete: "current-password", placeholder: t("signin.password_ph"), required: true });
  const show = h("button", { class: "btn ghost sm", type: "button", "aria-pressed": "false", onclick: () => {
    const on = pw.type === "password"; pw.type = on ? "text" : "password"; show.textContent = on ? t("signin.hide") : t("signin.show"); show.setAttribute("aria-pressed", String(on));
  } }, t("signin.show"));
  const submit = h("button", { class: "btn block", type: "submit" }, t("signin.submit"));
  const fail = (kind) => { err.textContent = t(`signin.err_${kind}`); err.classList.remove("hidden"); id.focus(); };
  const form = h("form", { novalidate: true, class: "stack", onsubmit: async (e) => {
    e.preventDefault(); err.classList.add("hidden");
    if (!id.value.trim() || !pw.value) return fail("missing");
    submit.disabled = true; submit.textContent = t("signin.busy");
    const r = await login(id.value.trim(), pw.value);
    pw.value = "";
    submit.disabled = false; submit.textContent = t("signin.submit");
    if (!r.ok) return r.kind === "disabled" ? (err.textContent = t("signin.disabled"), err.classList.remove("hidden")) : fail(r.kind);
    onSuccess();
  } }, h("div", { class: "field" }, h("label", { for: "user-id" }, t("signin.id")), id),
     h("div", { class: "field" }, h("label", { for: "password" }, t("signin.password")), h("div", { class: "pw" }, pw, show)), submit);

  const tok = h("input", { class: "input", id: "access-token", type: "password", autocomplete: "off", spellcheck: "false", placeholder: t("signin.token_ph") });
  const tokErr = h("div", { class: "alert err hidden", role: "alert" }, t("signin.err_token"));
  const tokForm = h("form", { class: "stack", onsubmit: (e) => { e.preventDefault(); const r = loginWithToken(tok.value.trim()); tok.value = ""; if (r.ok) onSuccess(); else tokErr.classList.remove("hidden"); } },
    h("div", { class: "field" }, h("label", { for: "access-token" }, t("signin.token_label")), tok), tokErr, h("button", { class: "btn secondary block", type: "submit" }, t("signin.token_submit")));

  const langs = h("div", { class: "lang-switch row", role: "group", "aria-label": t("top.language") },
    ["en", "hi"].map((l) => h("button", { type: "button", "aria-pressed": String(lang === l), onclick: () => onLanguage(l) }, l.toUpperCase())));
  clear(container).append(h("main", { class: "auth-shell", id: "main" }, h("div", { class: "auth-wrap" },
    h("div", { class: "auth-card stack" },
      h("div", { class: "row" }, h("span", { class: "logo", "aria-hidden": "true" }, "LS"), h("div", { class: "grow" }, h("b", {}, "LaneSure Insurance"), h("div", { class: "muted small" }, t("app.title"))), langs),
      h("h1", {}, t("signin.title")), h("p", { class: "muted" }, t("signin.subtitle")), note, err, form,
      h("details", {}, h("summary", { class: "small" }, t("signin.token_toggle")), h("div", { class: "stack" }, tokForm))),
    h("p", { class: "muted small", }, t("signin.footer")))));
  id.focus();
}
