"""T009: only whitelisted, parameterised, read-only statements, and only with an Authorisation."""
import sqlite3

import pytest

from lanesure.security import sql
from lanesure.security.sql import AuthorisationRequired, NotWhitelisted


def test_connection_cannot_write(ro_conn):
    with pytest.raises(sqlite3.OperationalError):
        ro_conn.execute("INSERT INTO garages(garage_id, name) VALUES ('G-X', 'x')")
    with pytest.raises(sqlite3.OperationalError):
        ro_conn.execute("DELETE FROM claims")
    with pytest.raises(sqlite3.OperationalError):
        ro_conn.execute("CREATE TABLE t(x)")


def test_unknown_template_is_rejected(ro_conn, executive_auth):
    with pytest.raises(NotWhitelisted):
        sql.run(ro_conn, executive_auth, "drop_everything", {})


@pytest.mark.parametrize(
    "statement",
    [
        "SELECT * FROM claims",
        "DELETE FROM claims",
        "UPDATE claims SET status='settled'",
        "INSERT INTO payments(payment_id) VALUES ('x')",
        "DROP TABLE claims",
        "PRAGMA query_only = OFF",
        "ATTACH DATABASE 'x.db' AS x",
        "SELECT 1; DELETE FROM claims",
    ],
)
def test_arbitrary_statements_are_rejected(ro_conn, executive_auth, statement):
    with pytest.raises(NotWhitelisted):
        sql.execute_statement(ro_conn, executive_auth, statement, {})


def test_statement_without_authorisation_is_rejected(ro_conn):
    with pytest.raises(AuthorisationRequired):
        sql.run(ro_conn, None, "claim_by_no", {"claim_no": "CL-26-0001378"})
    with pytest.raises(AuthorisationRequired):
        sql.run(ro_conn, {"role": "claims_manager"}, "claim_by_no", {"claim_no": "CL-26-0001378"})


def test_every_template_applies_the_row_scope():
    for name, tpl in sql.TEMPLATES.items():
        if tpl.scoped:
            assert ":all_rows" in tpl.sql and ":cid" in tpl.sql, name
        assert tpl.sql.lstrip().upper().startswith("SELECT"), name


def test_customer_sees_own_claim_only(ro_conn, customer_auth, known):
    own = sql.run(ro_conn, customer_auth, "claim_by_no", {"claim_no": known["claim_a"]})
    assert len(own.rows) == 1 and own.rows[0]["claim_no"] == known["claim_a"]
    other = sql.run(ro_conn, customer_auth, "claim_by_no", {"claim_no": known["claim_b"]})
    missing = sql.run(ro_conn, customer_auth, "claim_by_no", {"claim_no": "CL-26-9999999"})
    assert other.rows == [] and missing.rows == []  # someone else's claim looks the same as no claim at all


def test_staff_see_any_claim(ro_conn, executive_auth, manager_auth, known):
    for auth in (executive_auth, manager_auth):
        res = sql.run(ro_conn, auth, "claim_by_no", {"claim_no": known["claim_b"]})
        assert len(res.rows) == 1


def test_fraud_flag_only_for_managers(ro_conn, executive_auth, manager_auth, known):
    ex = sql.run(ro_conn, executive_auth, "claim_by_no", {"claim_no": known["fraud_claim"]}).rows[0]
    mg = sql.run(ro_conn, manager_auth, "claim_by_no", {"claim_no": known["fraud_claim"]}).rows[0]
    assert "fraud_flag" not in ex
    assert mg["fraud_flag"] == 1


def test_contact_masking_in_the_data_layer(ro_conn, executive_auth, manager_auth, known):
    ex = sql.run(ro_conn, executive_auth, "customer_contact", {"customer_id": known["phone_owner"]}).rows[0]
    mg = sql.run(ro_conn, manager_auth, "customer_contact", {"customer_id": known["phone_owner"]}).rows[0]
    assert ex["phone"].endswith(known["phone_last4"]) and "05473" not in ex["phone"]
    assert "@" not in ex["email"] and len(ex["email"].replace("*", "")) == 4
    assert "05473" in mg["phone"] and "@" in mg["email"]


def test_customer_cannot_read_other_customers_contact(ro_conn, customer_auth, known):
    res = sql.run(ro_conn, customer_auth, "customer_contact", {"customer_id": known["customer_b"]})
    assert res.rows == []
    own = sql.run(ro_conn, customer_auth, "customer_contact", {"customer_id": known["customer_a"]})
    assert len(own.rows) == 1


def test_free_text_columns_are_flagged_untrusted(ro_conn, manager_auth):
    res = sql.run(ro_conn, manager_auth, "grievances_for_customer", {"customer_id": "CU-10146"})
    assert "text" in res.untrusted_columns


def test_parameters_are_bound_not_interpolated(ro_conn, executive_auth):
    res = sql.run(ro_conn, executive_auth, "claim_by_no", {"claim_no": "x' OR '1'='1"})
    assert res.rows == []


def test_count_respects_scope(ro_conn, customer_auth, executive_auth):
    everyone = sql.run(ro_conn, executive_auth, "count_claims_by_status", {"status": "settled"}).rows[0]["n"]
    mine = sql.run(ro_conn, customer_auth, "count_claims_by_status", {"status": "settled"}).rows[0]["n"]
    assert everyone > mine >= 0
