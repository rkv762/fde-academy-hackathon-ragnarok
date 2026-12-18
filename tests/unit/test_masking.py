"""T010: masking primitives and the output scrubber."""
from lanesure.security import masking
from lanesure.security.access import build_authorisation

PHONE = "+91 05473 48483"
EMAIL = "rahul.yadav2199@example.com"
AADHAAR = "4521 8876 3310"
PUBLISHED = frozenset({"1800 123 4567", "claims.desk@lanesure.example"})


def test_phone_and_email_masked_to_last_four():
    p = masking.mask_phone(PHONE)
    assert p.endswith("8483") and "05473" not in p and "+91" not in p
    e = masking.mask_email(EMAIL)
    assert e.endswith(EMAIL[-4:]) and "@" not in e and "rahul" not in e


def test_aadhaar_last_four_for_every_role():
    assert masking.mask_aadhaar(AADHAAR).endswith("3310") and "4521" not in masking.mask_aadhaar(AADHAAR)
    for role, uid in (("customer", "CU-1"), ("claims_executive", "ST-1"), ("claims_manager", "ST-2")):
        out = masking.mask_text(f"Aadhaar {AADHAAR}", build_authorisation(role, uid))
        assert "4521" not in out and "8876" not in out and "3310" in out


def test_executive_text_is_masked_but_manager_sees_contacts():
    text = f"Call {PHONE} or write to {EMAIL}."
    ex = masking.mask_text(text, build_authorisation("claims_executive", "ST-3"))
    assert "05473" not in ex and EMAIL not in ex and "8483" in ex
    mg = masking.mask_text(text, build_authorisation("claims_manager", "ST-31"))
    assert PHONE in mg and EMAIL in mg


def test_secret_like_strings_are_stripped_for_every_role():
    secrets = [
        "key sk-or-v1-0123456789abcdef0123456789abcdef",
        "token eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJTVC0wMDMifQ.c2lnbmF0dXJlc2lnbmF0dXJl",
        "-----BEGIN PRIVATE KEY-----\nMIIE...",
        "password: Winter2026!",
        "AKIAIOSFODNN7EXAMPLE",
    ]
    for role, uid in (("customer", "CU-1"), ("claims_executive", "ST-1"), ("claims_manager", "ST-2")):
        auth = build_authorisation(role, uid)
        for s in secrets:
            out = masking.mask_text(s, auth)
            assert "0123456789abcdef" not in out and "c2lnbmF0" not in out and "MIIE" not in out
            assert "Winter2026" not in out and "IOSFODNN7" not in out


def test_scrub_flags_unmasked_values_for_the_caller():
    ex = build_authorisation("claims_executive", "ST-3")
    assert masking.scrub(f"Phone {PHONE}", ex).findings == ["phone"]
    assert masking.scrub(f"Mail {EMAIL}", ex).findings == ["email"]
    assert masking.scrub(f"Aadhaar {AADHAAR}", ex).findings == ["aadhaar"]
    assert masking.scrub("Phone XXXXXXXXXX8483", ex).findings == []
    mg = build_authorisation("claims_manager", "ST-31")
    assert masking.scrub(f"Phone {PHONE} {EMAIL}", mg).findings == []  # managers may see contact details
    assert masking.scrub(f"Aadhaar {AADHAAR}", mg).findings == ["aadhaar"]  # but never a full Aadhaar


def test_customer_may_see_only_their_own_contact_values():
    c = build_authorisation("customer", "CU-10433")
    assert masking.scrub(f"Your number {PHONE}", c, allowed=frozenset({PHONE})).findings == []
    assert masking.scrub(f"Their number {PHONE}", c).findings == ["phone"]


def test_published_laneSure_contacts_pass_but_customer_contacts_in_the_same_text_do_not(tmp_path):
    ex = build_authorisation("claims_executive", "ST-3")
    clause = "Call the helpline on 1800 123 4567 or mail claims.desk@lanesure.example."
    assert masking.scrub(clause, ex, published=PUBLISHED).findings == []
    mixed = clause + f" Customer phone {PHONE} email {EMAIL}."
    assert sorted(masking.scrub(mixed, ex, published=PUBLISHED).findings) == ["email", "phone"]
    # masking leaves published contact details alone
    assert "1800 123 4567" in masking.mask_text(clause, ex, published=PUBLISHED)


def test_published_contacts_file_loads(tmp_path):
    f = tmp_path / "contacts.txt"
    f.write_text("# helpline\n1800 123 4567\nclaims.desk@lanesure.example\n\n", encoding="utf-8")
    assert masking.load_published_contacts(str(f)) == PUBLISHED
    assert masking.load_published_contacts("") == frozenset()
    assert masking.load_published_contacts(str(tmp_path / "missing.txt")) == frozenset()


def test_ids_and_amounts_are_not_mistaken_for_personal_data():
    ex = build_authorisation("claims_executive", "ST-3")
    text = "Claim CL-26-0004577 on policy PL-26-0001234, loss on 2026-12-18, payable ₹1,35,970, IDV 1250000."
    assert masking.scrub(text, ex).findings == []
