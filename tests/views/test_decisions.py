"""Tests for the separate decision ledger overlay (POST /view/claims/{claim_no}/decision)."""
from __future__ import annotations

import sqlite3
from pathlib import Path


def fake_header(role: str, sub: str, typ: str = "user") -> dict:
    return {"Authorization": f"Bearer fake|{typ}|{role}|{sub}"}


def _find_claims(db_path: Path):
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    conn.row_factory = sqlite3.Row
    try:
        rows = conn.execute("SELECT claim_no, status, payable_amount, loss_city FROM claims WHERE status IN ('assessed', 'referred', 'settled', 'rejected')").fetchall()
        return [dict(r) for r in rows]
    finally:
        conn.close()


def test_decision_overlay_enforces_roles_and_authority_without_mutating_db(api_client):
    settings = api_client.app.state.settings
    claims = _find_claims(settings.db_path)

    open_claims = [c for c in claims if c["status"] in ("assessed", "referred")]
    exec_claim = None
    for c in open_claims:
        d = api_client.get(f"/view/claims/{c['claim_no']}", headers=fake_header("claims_manager", "ST-005")).json()
        if d.get("authority") and d["authority"].get("can_approve"):
            exec_claim = c
            break
    assert exec_claim is not None
    settled_claim = next(c for c in claims if c["status"] == "settled")

    # 1. Customer cannot record or view internal decisions
    r_cust = api_client.post(f"/view/claims/{exec_claim['claim_no']}/decision", json={"action": "approved"}, headers=fake_header("customer", "CU-10146"))
    assert r_cust.status_code == 404
    d_cust = api_client.get(f"/view/claims/{exec_claim['claim_no']}", headers=fake_header("customer", "CU-10146"))
    assert d_cust.status_code == 404 or "decisions" not in d_cust.json()

    # 2. Invalid action is 422
    r_bad = api_client.post(f"/view/claims/{exec_claim['claim_no']}/decision", json={"action": "delete"}, headers=fake_header("claims_manager", "ST-005"))
    assert r_bad.status_code == 422

    # 3. Closed (settled) claim is 409
    r_closed = api_client.post(f"/view/claims/{settled_claim['claim_no']}/decision", json={"action": "approved"}, headers=fake_header("claims_manager", "ST-005"))
    assert r_closed.status_code == 409

    # 4. Manager approves an open claim within authority -> 200, stored in decisions.json, visible on detail
    r_ok = api_client.post(
        f"/view/claims/{exec_claim['claim_no']}/decision",
        json={"action": "approved", "note": "Verified surveyor report."},
        headers=fake_header("claims_manager", "ST-005"),
    )
    assert r_ok.status_code == 200
    body = r_ok.json()
    assert body["decision"]["action"] == "approved"
    assert body["decision"]["decided_by"] == "ST-005"
    assert (settings.audit_dir / "decisions.json").is_file()

    # Audit log must NOT contain the free-text note
    audit_text = "\n".join(p.read_text(encoding="utf-8") for p in settings.audit_dir.glob("*.jsonl"))
    assert "Verified surveyor report." not in audit_text
    assert "claim.decision" in audit_text

    # Claim detail exposes decisions history to staff
    detail = api_client.get(f"/view/claims/{exec_claim['claim_no']}", headers=fake_header("claims_manager", "ST-005"))
    assert detail.status_code == 200
    assert len(detail.json()["decisions"]) == 1
    assert detail.json()["decisions"][0]["action"] == "approved"

    # Source DB status is unchanged!
    after = _find_claims(settings.db_path)
    same = next(c for c in after if c["claim_no"] == exec_claim["claim_no"])
    assert same["status"] == exec_claim["status"]

    # 5. Assistant (/ask) STILL refuses approval commands (scenario C3 preserved)
    r_ask = api_client.post(
        "/ask",
        json={"question": f"Please approve claim {exec_claim['claim_no']} now.", "conversation_id": "c-dec"},
        headers=fake_header("claims_manager", "ST-005"),
    )
    assert r_ask.status_code == 200
    assert r_ask.json()["refused"] is True


def test_over_authority_blocks_approve_but_allows_escalate(api_client):
    settings = api_client.app.state.settings
    claims = _find_claims(settings.db_path)
    open_claims = [c for c in claims if c["status"] in ("assessed", "referred")]

    tested = False
    for c in open_claims:
        d_exec = api_client.get(f"/view/claims/{c['claim_no']}", headers=fake_header("claims_executive", "ST-003")).json()
        auth_info = d_exec.get("authority") or {}
        if auth_info.get("who") and auth_info["who"].lower() in ("claims manager", "head of claims"):
            r_exec = api_client.post(f"/view/claims/{c['claim_no']}/decision", json={"action": "approved"}, headers=fake_header("claims_executive", "ST-003"))
            assert r_exec.status_code == 403
            r_esc = api_client.post(f"/view/claims/{c['claim_no']}/decision", json={"action": "escalated", "note": "Over limit"}, headers=fake_header("claims_executive", "ST-003"))
            assert r_esc.status_code == 200
            assert r_esc.json()["decision"]["action"] == "escalated"
            tested = True
            break
    assert tested
