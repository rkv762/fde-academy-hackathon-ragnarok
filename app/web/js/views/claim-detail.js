import { h, icon, clear } from "../dom.js";
import { t } from "../i18n.js";
import { api, submitDecision, ApiError } from "../api.js";
import { current } from "../auth.js";
import { inr, date } from "../format.js";
import { href } from "../router.js";
import { statusChip, skeleton, errorState, emptyState, timeline, payoutBlock, kv, citeButton } from "../ui/components.js";
import { assistantPanel } from "../ui/assistant.js";

/** One claim detail for every role. The server sends only the sections the role may see; this view draws what arrives and nothing else. */
export async function render(container, { params }) {
  const role = current().role, staff = role !== "customer", audience = staff ? "staff" : "customer";
  const no = params.no.toUpperCase();
  const slot = h("div", {}, skeleton(6));
  clear(container).append(h("div", { class: "page" }, slot));
  const load = async () => {
    clear(slot).append(skeleton(6));
    let d;
    try { d = (await api(`/view/claims/${encodeURIComponent(no)}`)).data; }
    catch (e) {
      return clear(slot).append(e instanceof ApiError && e.kind === "not_available"
        ? emptyState({ title: t("common.not_available"), action: h("a", { class: "btn secondary", href: href(staff ? "/queue" : "/claims") }, t("detail.back")) }) : errorState(e, load));
    }
    const s = d.summary;
    const main = h("div", { class: "stack" });
    main.append(
      h("section", { class: "card", "aria-labelledby": "tl-h" }, h("h2", { id: "tl-h" }, t("detail.timeline")), timeline(d.timeline, s.status)),
      h("section", { class: "card", "aria-labelledby": "pay-h" }, h("h2", { id: "pay-h" }, t("detail.payout")),
        d.payout ? payoutBlock(d.payout, d.authority) : h("p", { class: "muted" }, t(`detail.no_payout.${d.payout_reason}`)),
        s.amount_basis && d.payout ? h("p", { class: "xs faint" }, t(`claims.amount_${s.amount_basis}`)) : null),
      h("section", { class: "card", "aria-labelledby": "it-h" }, h("h2", { id: "it-h" }, t("detail.items")),
        d.items.length ? h("div", { class: "table-wrap" }, h("table", { class: "table" }, h("thead", {}, h("tr", {}, ["items.part", "items.material", "items.category", "items.cost", "items.labour"].map((k, i) => h("th", { class: i > 2 ? "r" : "" }, t(k))))),
          h("tbody", {}, d.items.map((i) => h("tr", {}, h("td", { "data-label": t("items.part") }, i.part_name), h("td", { "data-label": t("items.material") }, i.material), h("td", { "data-label": t("items.category") }, i.category),
            h("td", { class: "r num", "data-label": t("items.cost") }, inr(i.part_cost)), h("td", { class: "r num", "data-label": t("items.labour") }, inr(i.labour_cost))))))) : h("p", { class: "muted" }, t("detail.no_items"))));
    if (d.garage) {
      const g = d.garage;
      main.append(h("section", { class: "card", "aria-labelledby": "ga-h" }, h("h2", { id: "ga-h" }, t("detail.garage")),
        h("div", { class: "row" }, h("b", {}, `${g.name}`), h("span", { class: "muted" }, `${g.garage_id} · ${g.city}`),
          g.cashless == null && !staff ? null : h("span", { class: "chip " + (g.cashless ? "ok" : g.cashless === false ? "warn" : "neutral") }, g.cashless ? t("detail.cashless") : g.cashless === false ? t("detail.not_cashless") : t("detail.unknown_network"))),
        g.basis ? h("p", { class: "small muted" }, `${t("detail.basis")}: ${g.basis}`, g.source ? [" · ", citeButton(g.source)] : null) : null));
    }
    main.append(h("section", { class: "card", "aria-labelledby": "gr-h" }, h("h2", { id: "gr-h" }, t("detail.complaints")),
      d.grievances.length ? h("ul", {}, d.grievances.map((g) => h("li", {}, h("b", {}, date(g.raised_on)), ` · ${g.channel} · ${g.status}`, h("div", { class: "small" }, g.text)))) : h("p", { class: "muted" }, t("detail.no_complaints"))));
    if (d.contact) main.append(h("section", { class: "card", "aria-labelledby": "co-h" }, h("h2", { id: "co-h" }, t("detail.contact")),
      kv([[t("detail.name"), d.contact.full_name], ["Phone", h("span", { class: "mono" }, d.contact.phone)], ["Email", h("span", { class: "mono" }, d.contact.email)], [t("detail.city"), d.contact.city]]),
      role === "claims_executive" ? h("p", { class: "xs faint" }, t("detail.contact_note")) : null));
    if (d.survey_remarks && d.survey_remarks.length) main.append(h("section", { class: "card", "aria-labelledby": "sr-h" }, h("h2", { id: "sr-h" }, t("detail.remarks")),
      h("ul", {}, d.survey_remarks.map((r) => h("li", {}, h("b", {}, date(r.date)), ` · ${r.type}`, h("div", { class: "small" }, r.text))))));
    if (d.restricted) main.append(h("section", { class: "restricted-panel", "aria-labelledby": "rs-h" }, h("h2", { id: "rs-h" }, icon("i-lock"), t("detail.restricted")),
      h("p", {}, h("span", { class: "chip restricted" }, d.restricted.fraud_flag ? t("detail.fraud_flag") : t("detail.fraud_none"))),
      h("h3", {}, t("detail.findings")),
      d.restricted.findings.length ? d.restricted.findings.map((f) => h("div", { class: "small" }, h("p", {}, f.text), citeButton(f.source))) : h("p", { class: "muted small" }, t("detail.no_findings"))));

    if (staff) {
      const history = d.decisions || [];
      const closed = s.status === "settled" || s.status === "rejected";
      const canApprove = !!(d.authority && d.authority.can_approve);
      const noteBox = h("textarea", { class: "input", rows: 2, maxlength: 500, placeholder: t("decision.note_ph"), "aria-label": t("decision.note_ph") });
      const msg = h("div", { class: "hint", role: "status", "aria-live": "polite" });
      const btns = [];
      const act = async (action) => {
        btns.forEach((b) => { b.disabled = true; });
        msg.textContent = t("decision.saving");
        try {
          await submitDecision(no, { action, note: noteBox.value.trim() });
          await load();
        } catch (e) {
          msg.textContent = e instanceof ApiError && e.detail ? e.detail : t("decision.err");
          btns.forEach((b) => { b.disabled = b.dataset.locked === "1"; });
        }
      };
      const approveBtn = h("button", { class: "btn", type: "button", disabled: !canApprove, "data-locked": canApprove ? "0" : "1", onclick: () => act("approved") }, t("decision.btn_approve"));
      const escalateBtn = h("button", { class: "btn secondary", type: "button", onclick: () => act("escalated") }, t("decision.btn_escalate"));
      const rejectBtn = h("button", { class: "btn danger", type: "button", onclick: () => act("rejected") }, t("decision.btn_reject"));
      btns.push(approveBtn, escalateBtn, rejectBtn);
      const chipKind = (a) => (a === "approved" ? "ok" : a === "rejected" ? "danger" : "warn");
      main.append(h("section", { class: "card stack", "aria-labelledby": "dec-h" },
        h("h2", { id: "dec-h" }, t("decision.title")),
        h("p", { class: "xs muted" }, t("decision.overlay_note")),
        d.authority ? h("p", { class: "small" }, t("decision.required", { who: d.authority.who })) : null,
        history.length ? h("ul", { class: "stack" }, history.map((ev) => h("li", { class: "small" },
          h("div", { class: "row" }, h("span", { class: "chip " + chipKind(ev.action) }, t(`decision.status.${ev.action}`)),
            h("b", { class: "mono" }, ev.decided_by), h("span", { class: "muted" }, t(`role.${ev.role}`)),
            ev.amount != null ? h("span", { class: "num" }, inr(ev.amount)) : null, h("span", { class: "muted" }, ev.decided_at.slice(0, 16).replace("T", " "))),
          ev.note ? h("div", { class: "muted" }, ev.note) : null))) : h("p", { class: "muted small" }, t("decision.empty")),
        closed ? h("p", { class: "small muted" }, t("decision.closed")) : h("div", { class: "stack" },
          noteBox,
          h("div", { class: "row" }, approveBtn, escalateBtn, rejectBtn),
          !canApprove && d.authority ? h("p", { class: "xs muted" }, t("decision.cannot_approve", { who: d.authority.who })) : null,
          msg)));
    }

    const aside = h("aside", { class: "col-aside", id: "aside" }, h("button", { class: "btn ghost sm sheet-close", type: "button", onclick: () => aside.classList.remove("open") }, icon("i-close"), t("common.close")), assistantPanel({ claimNo: no, suggestions: staff ? ["how_much", "why_less", "who_approves", "status"] : ["how_much", "why_less", "status"] }));
    const fab = h("button", { class: "btn assist-fab", type: "button", onclick: () => aside.classList.toggle("open") }, icon("i-ask"), t("assist.open"));
    const strip = h("div", { class: "strip" }, h("span", {}, t("timeline.loss"), ": ", h("b", {}, date(s.loss_date))), h("span", {}, t("timeline.intimated"), ": ", h("b", {}, date(s.intimation_date))),
      s.loss_city ? h("span", {}, t("detail.city"), ": ", h("b", {}, s.loss_city)) : null, s.policy_no ? h("span", {}, t("detail.policy"), ": ", h("b", { class: "mono" }, s.policy_no)) : null);
    clear(slot).append(
      h("div", { class: "page-head" }, h("a", { class: "btn ghost", href: href(staff ? "/queue" : "/claims") }, icon("i-back"), t("detail.back")),
        h("h1", { id: "page-h", class: "num" }, no), statusChip(s.status, audience), h("span", { class: "spacer" }),
        h("button", { class: "btn secondary no-print", type: "button", onclick: () => window.print() }, icon("i-print"), t("detail.print"))),
      strip, h("div", { class: "detail-grid" }, main, aside), fab,
      staff ? h("p", { class: "staff-note" }, t("staff.footer")) : null);
  };
  await load();
}
