import { h, clear } from "../../dom.js";
import { t } from "../../i18n.js";
import { api } from "../../api.js";
import { dataTable, kv, emptyState } from "../../ui/components.js";
import { adminPage, loadInto } from "./common.js";

export async function render(container) {
  const body = adminPage(container, "admin.register.title", "admin.register.subtitle");
  await loadInto(body, async (b) => {
    const { data: g } = await api("/audit/register");
    clear(b).append(h("section", { class: "card" }, kv([[t("admin.reg.fingerprint"), h("span", { class: "mono" }, g.config_fingerprint)], [t("admin.reg.as_of"), g.as_of_date],
      [t("admin.reg.data"), h("span", { class: "mono" }, g.data_version)], [t("admin.reg.commit"), h("span", { class: "mono" }, g.commit_id)], [t("admin.tile.cost"), `$${g.daily_cap_usd}`]])),
      h("h2", { class: "small muted" }, t("admin.reg.models")),
      g.models.length ? dataTable([{ label: t("admin.col.id") }, { label: t("admin.col.provider") }, { label: t("admin.col.role") }], g.models.map((m) => [m.id, m.provider, m.role_in_chain])) : emptyState({ title: t("admin.reg.no_models") }),
      h("h2", { class: "small muted" }, t("admin.reg.prompts")),
      dataTable([{ label: t("admin.col.id") }, { label: t("admin.col.version") }, { label: t("admin.col.hash") }, { label: t("admin.col.purpose") }], g.prompts.map((p) => [p.id, p.version, h("span", { class: "mono" }, p.hash), p.purpose])));
  });
}
