// Indian digit grouping for rupees (₹1,50,000), short dates, claim numbers. Formatting only: no figure is ever computed here.
const nf = new Intl.NumberFormat("en-IN");
export const inr = (n) => (n == null ? "" : `₹${nf.format(n)}`);
export function date(iso) {
  if (!iso) return "";
  const d = new Date(String(iso).slice(0, 10) + "T00:00:00");
  return Number.isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString("en-IN", { day: "2-digit", month: "short", year: "numeric" });
}
export const CLAIM_RE = /^CL-\d{2}-\d{7}$/i;
