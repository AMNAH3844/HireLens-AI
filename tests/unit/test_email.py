"""Email providers: practice mode, SMTP (smtplib mocked), address validation, factory fallbacks, and the draft text."""
import smtplib

import pytest

from app.core.config import get_settings
from integrations.email.base import EmailError, clean_address, clean_subject
from integrations.email.factory import build_email
from integrations.email.mock_email import MockEmail
from integrations.email.smtp_email import SmtpEmail


def test_address_validation_blocks_header_injection_and_lists():
    assert clean_address("sana@example.com") == "sana@example.com"
    for bad in ("", "no-at-sign", "a@b", "a@b.com\r\nBcc: x@y.com", "a@b.com, c@d.com", "<a@b.com>"):
        with pytest.raises(EmailError):
            clean_address(bad)
    assert "\n" not in clean_subject("Hi\r\nBcc: x@y.com")


def test_mock_email_records_and_never_sends():
    m = MockEmail()
    r = m.send(to="sana@example.com", subject="Hello", body="Body")
    assert r.simulated and r.reference.startswith("mock-") and m.sent[0]["to"] == "sana@example.com"


class FakeSMTP:
    instances: list = []

    def __init__(self, host, port, timeout=None, context=None):
        self.host, self.port, self.sent, self.logged_in, self.tls = host, port, [], None, False
        FakeSMTP.instances.append(self)

    def __enter__(self): return self
    def __exit__(self, *a): return False
    def ehlo(self): pass
    def starttls(self, context=None): self.tls = True
    def login(self, u, p): self.logged_in = (u, p)
    def send_message(self, msg): self.sent.append(msg)


def test_smtp_sends_with_starttls_login_and_clean_headers(monkeypatch):
    FakeSMTP.instances.clear()
    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    p = SmtpEmail("smtp.example.com", 587, "hr@example.com", "app-pass", "hr@example.com", "HireLens Recruiting")
    res = p.send(to="sana@example.com", subject="Availability", body="Hi there", reply_to="hr@example.com")
    srv = FakeSMTP.instances[0]
    assert srv.tls and srv.logged_in == ("hr@example.com", "app-pass") and not res.simulated
    msg = srv.sent[0]
    assert msg["To"] == "sana@example.com" and "HireLens Recruiting" in msg["From"] and msg["Reply-To"] == "hr@example.com"
    with pytest.raises(EmailError):
        p.send(to="sana@example.com\r\nBcc: spy@x.com", subject="s", body="b")


def test_smtp_errors_are_explained_without_leaking_the_password(monkeypatch):
    class BadLogin(FakeSMTP):
        def login(self, u, p): raise smtplib.SMTPAuthenticationError(535, b"nope")

    monkeypatch.setattr(smtplib, "SMTP", BadLogin)
    p = SmtpEmail("smtp.example.com", 587, "hr@example.com", "SECRET-PASS", "hr@example.com")
    with pytest.raises(EmailError) as e:
        p.send(to="sana@example.com", subject="s", body="b")
    assert "App Password" in str(e.value) and "SECRET-PASS" not in str(e.value)

    class Down(FakeSMTP):
        def __init__(self, *a, **k): raise OSError("no route")

    monkeypatch.setattr(smtplib, "SMTP", Down)
    with pytest.raises(EmailError) as e:
        p.send(to="sana@example.com", subject="s", body="b")
    assert "SMTP_HOST" in str(e.value)


def test_factory_falls_back_to_practice_mode_unless_fully_configured(monkeypatch):
    for k in ("EMAIL_PROVIDER", "SMTP_USER", "SMTP_PASSWORD"):
        monkeypatch.delenv(k, raising=False)
    assert isinstance(build_email(get_settings())[0], MockEmail)
    monkeypatch.setenv("EMAIL_PROVIDER", "smtp")
    prov, note = build_email(get_settings())
    assert isinstance(prov, MockEmail) and "SMTP_PASSWORD" in note
    monkeypatch.setenv("SMTP_USER", "hr@example.com")
    monkeypatch.setenv("SMTP_PASSWORD", "abcd efgh ijkl mnop")  # Gmail shows app passwords with spaces
    prov, _ = build_email(get_settings())
    assert isinstance(prov, SmtpEmail) and prov.password == "abcdefghijklmnop"
    monkeypatch.setenv("EMAIL_PROVIDER", "carrier-pigeon")
    assert isinstance(build_email(get_settings())[0], MockEmail)


def test_availability_draft_differs_by_reason_and_has_no_placeholders():
    pytest.importorskip("sqlalchemy")
    from app.services.outreach_service import clean_phone, draft_availability_email
    s1, b1 = draft_availability_email(candidate_name="Sana Malik", job_title="Web developer", reason="no_phone", sender_name="Amna")
    s2, b2 = draft_availability_email(candidate_name="Sana Malik", job_title="Web developer", reason="no_answer", sender_name="")
    assert "Hello Sana," in b1 and "phone number on your application" in b1 and "could not get through" in b2
    assert "Web developer" in s1 and "{" not in b1 + b2 and b2.rstrip().endswith("The recruiting team")
    assert clean_phone("+92 300 1234567") and clean_phone("") is None
    for bad in ("abc", "123", "1" * 30):
        with pytest.raises(ValueError):
            clean_phone(bad)
    with pytest.raises(ValueError):
        draft_availability_email(candidate_name=None, job_title="x", reason="other", sender_name="")
