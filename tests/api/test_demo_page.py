"""T127-T129: the demo page is static, needs no token to load, shows no data, and its script respects the page's CSP."""
import re
from pathlib import Path


def test_root_serves_the_demo_page_without_a_token(api_client):
    r = api_client.get("/")
    assert r.status_code == 200 and "LaneSure Claims Desk Assistant" in r.text
    assert "script-src 'self'" in r.headers["content-security-policy"] and "no-store" in r.headers["cache-control"]
    assert "CL-26-" not in r.text and "Bearer" not in r.text                      # no data and no token in the page itself


def test_the_page_script_is_served_and_is_same_origin(api_client):
    r = api_client.get("/index.js")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/javascript")
    html = api_client.get("/").text
    assert re.findall(r"<script[^>]*src=\"([^\"]+)\"", html) == ["/index.js"] and "<script>" not in html   # inline script would break the CSP


def test_the_script_never_puts_server_text_in_html_or_tokens_in_urls():
    js = (Path(__file__).resolve().parents[2] / "app" / "web" / "index.js").read_text(encoding="utf-8")
    assert "innerHTML" not in js and "outerHTML" not in js and "document.write" not in js
    assert "localStorage" not in js and "?token" not in js and "access_token" not in js     # session storage only, header only


def test_demo_page_has_persona_panel_and_application_act_for_controls(api_client):
    html = api_client.get("/").text
    assert 'id="add-panel"' in html and " open>" in html
    assert 'id="persona-count"' in html and 'id="token-msg"' in html
    assert 'id="act-row"' in html and 'id="act-role"' in html and 'id="act-id"' in html
    assert 'href="/admin/audit"' in html
