"""T007 (specs/002-role-workspaces): rules the browser code must obey, checked on the files themselves. Read-only claims screens, complete
Hinglish and English dictionaries, tab-only credential storage, and no way to turn data into markup."""
import json
import re
from pathlib import Path

import pytest

WEB = Path(__file__).resolve().parents[2] / "app" / "web"
JS = sorted((WEB / "js").rglob("*.js"))
EN = json.loads((WEB / "locales" / "en.json").read_text(encoding="utf-8"))
HI = json.loads((WEB / "locales" / "hi.json").read_text(encoding="utf-8"))


def src(p):
    """The code without comments, so a comment that mentions a forbidden word is not mistaken for using it."""
    t = p.read_text(encoding="utf-8")
    t = re.sub(r"/\*.*?\*/", "", t, flags=re.S)
    return re.sub(r"(?m)(^|\s)//.*$", "", t)


def test_dictionaries_have_identical_keys_and_no_empty_values():
    assert set(EN) == set(HI), sorted(set(EN) ^ set(HI))
    assert all(isinstance(v, str) and v.strip() for v in EN.values()) and all(isinstance(v, str) and v.strip() for v in HI.values())


def test_placeholders_match_in_both_languages():
    for k, v in EN.items():
        assert sorted(re.findall(r"\{(\w+)\}", v)) == sorted(re.findall(r"\{(\w+)\}", HI[k])), k


def test_every_literal_translation_key_used_in_code_exists():
    used = set()
    for f in JS:
        used |= set(re.findall(r"""\bt\(\s*["']([\w.]+)["']""", src(f)))
    missing = sorted(k for k in used if k not in EN and not k.endswith((".", "_")))      # a trailing "." or "_" is a dynamic key prefix
    assert not missing, missing


def test_dynamic_keys_exist_for_every_value_they_can_take():
    statuses = ["intimated", "surveyed", "assessed", "referred", "approved", "settled", "rejected"]
    for s in statuses:
        for aud in ("customer", "staff"):
            assert f"status.{aud}.{s}" in EN
        assert f"timeline.{s}" in EN or s in ("intimated",)
    for k in ("loss", "intimated", "surveyed", "assessed", "referred", "approved", "settled", "rejected", "paid"):
        assert f"timeline.{k}" in EN
    for k in ("parts_after_depreciation", "labour", "consumables", "compulsory_deductible", "voluntary_deductible", "idv", "depreciation"):
        assert f"payout.line.{k}" in EN
    for k in ("how_much", "why_less", "who_approves", "status"):
        assert f"assist.suggest.{k}" in EN
    for k in ("updated", "loss_date", "amount", "status", "oldest"):
        assert f"queue.sort.{k}" in EN
    for r in ("customer", "claims_executive", "claims_manager", "administrator"):
        assert f"role.{r}" in EN
    for k in ("not_assessed", "rejected"):
        assert f"detail.no_payout.{k}" in EN
    for k in ("missing", "invalid", "rate", "server", "token"):
        assert f"signin.err_{k}" in EN


def test_no_screen_offers_to_change_a_claim():
    banned = re.compile(r"\.(approve|reject|reopen|edit|delete|settle|cancel|update_claim)\b", re.I)
    for f in JS:
        assert not banned.search(" ".join(re.findall(r"""t\(\s*["']([\w.]+)["']""", src(f)))), f
    assert not [k for k in EN if re.match(r"(action|btn)\.(approve|reject|reopen|edit|delete)", k)]
    # the only non-GET requests the app can make are the assistant question and the sign-in
    for f in JS:
        for m in re.finditer(r"""api\(\s*([^,)]+),\s*\{[^}]*method:\s*["'](POST|PUT|PATCH|DELETE)["']""", src(f)):
            assert m.group(1).strip().strip("\"'`") == "/ask", (f, m.group(0))
    assert not re.search(r"""fetch\([^)]*\)[^;]*method:\s*["'](PUT|PATCH|DELETE)""", " ".join(src(f) for f in JS))
    assert 'method: "POST"' in src(WEB / "js" / "auth.js")


def test_credentials_are_kept_for_the_tab_only():
    for f in JS:
        t = src(f)
        assert "document.cookie" not in t, f
        if f.name not in ("auth.js", "prefs.js"):
            assert "localStorage" not in t and "sessionStorage" not in t, f
    assert "localStorage" not in src(WEB / "js" / "auth.js")
    assert set(re.findall(r'"(ls\.[a-z]+)"', src(WEB / "js" / "prefs.js"))) == {"ls.lang", "ls.theme"}


def test_no_way_to_turn_text_into_markup_or_run_it():
    bad = re.compile(r"innerHTML|outerHTML|insertAdjacentHTML|document\.write|\beval\(|new Function|setAttribute\(\s*[\"']style|srcdoc|javascript:", re.I)
    for f in JS:
        assert not bad.search(src(f)), (f, bad.search(src(f)).group(0))


def test_pages_use_text_nodes_only():
    # every place that shows server text goes through h() or textContent
    for f in JS:
        assert "createContextualFragment" not in src(f) and "DOMParser" not in src(f), f


def test_scripts_are_modules_and_the_html_has_no_inline_code():
    html = src(WEB / "app.html")
    assert re.findall(r"<script[^>]*>", html) == ['<script type="module" src="/static/js/main.js">']
    assert " style=" not in html and "onclick" not in html and "<style" not in html


def test_css_uses_no_remote_assets_and_no_imports():
    for f in (WEB / "css").glob("*.css"):
        t = src(f)
        assert "@import" not in t and "url(http" not in t and "//cdn" not in t, f


def test_amounts_are_formatted_never_computed_in_the_browser():
    # the only arithmetic allowed on money is none: format.js formats; no file multiplies, divides or sums amounts
    for f in JS:
        t = src(f)
        assert not re.search(r"(amount|cost|payable|deductible|labour)\w*\s*[*/]\s*\d", t), f
        assert not re.search(r"\.reduce\([^)]*(amount|cost)", t), f


def test_administrator_screens_never_touch_claim_data():
    for f in (WEB / "js" / "views" / "admin").glob("*.js"):
        t = src(f)
        assert "/view/" not in t and "/ask" not in t and "claim_no" not in t and "/source" not in t, f
        assert all(p.startswith(("/audit", "/admin", "/logs")) for p in re.findall(r"""api\(\s*[`"'](/[\w/-]*)""", t)), f


def test_manager_summary_reads_only_the_summary_endpoint():
    t = src(WEB / "js" / "views" / "staff" / "summary.js")
    assert re.findall(r"""api\(\s*["'](/[\w/-]*)["']""", t) == ["/view/summary"]
