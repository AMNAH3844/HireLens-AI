"""Reading replies from the mailbox (IMAP faked) and cleaning them."""
import imaplib
from email.message import EmailMessage

import pytest

from integrations.email.base import EmailError
from integrations.email.imap_reader import ImapReader, clean_body, extract_phones


def raw(sender: str, subject: str, body: str, reply_to: str | None = None) -> bytes:
    m = EmailMessage()
    if reply_to:
        m["In-Reply-To"] = reply_to
        m["References"] = "<older@x> " + reply_to
    m["From"], m["To"], m["Subject"], m["Date"] = sender, "hr@example.com", subject, "Sun, 08 Nov 2026 10:00:00 +0500"
    m.set_content(body)
    return m.as_bytes()


class FakeBox:
    messages = {b"1": raw("Sana Malik <sana@example.com>", "Re: Your application", "My number is +92 300 1234567.\nFree Tuesday.\n\n"
                                                                                  "On Sat, 7 Nov 2026 HR wrote:\n> old quoted text", reply_to="<sent-1@hirelens>"),
                b"2": raw("Spam <sana@example.com.evil.net>", "Hi", "buy now")}
    selected_readonly = None
    opened: list = []

    def __init__(self, host, port, timeout=None): FakeBox.opened.append((host, port))
    def login(self, u, p):
        if p != "good": raise imaplib.IMAP4.error("bad login")
    def select(self, name, readonly=False): FakeBox.selected_readonly = readonly; return "OK", [b"2"]
    def search(self, *args): return "OK", [b"1 2" if "sana@example.com" in args[2] else b""]
    def fetch(self, uid, spec):
        assert "PEEK" in spec  # never marks mail as read
        return "OK", [(b"1 (BODY[] {0}", self.messages[uid]), b")"]
    def logout(self): pass


def test_clean_body_keeps_only_what_the_person_wrote():
    out = clean_body("Hello\nI am free Tuesday.\n\nOn Sat, 7 Nov 2026 at 10:00, HR <hr@x.com> wrote:\n> quoted\n> more")
    assert out == "Hello\nI am free Tuesday."
    assert clean_body("Line\n> quoted\nNext") == "Line\nNext"
    assert len(clean_body("x" * 5000)) <= 1503


def test_phone_numbers_are_found_in_replies():
    assert extract_phones("Call me on +92 300 1234567 or 0321-7654321.") == ["+92 300 1234567", "0321-7654321"]
    assert extract_phones("I have 3 years and 45 minutes") == []


def test_reader_fetches_exact_senders_read_only(monkeypatch):
    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeBox)
    got = ImapReader("imap.example.com", 993, "hr@example.com", "good").fetch_from(["Sana@Example.com", "not-an-address"])
    assert FakeBox.selected_readonly is True and FakeBox.opened[-1] == ("imap.example.com", 993)
    assert len(got) == 1 and got[0].from_addr == "sana@example.com" and got[0].from_name == "Sana Malik"
    assert "1234567" in got[0].body and "quoted" not in got[0].body and got[0].date is not None
    assert "sent-1@hirelens" in got[0].refs


def test_login_and_network_errors_are_explained_without_the_password(monkeypatch):
    monkeypatch.setattr(imaplib, "IMAP4_SSL", FakeBox)
    with pytest.raises(EmailError) as e:
        ImapReader("h", 993, "u", "SECRET").fetch_from(["sana@example.com"])
    assert "App Password" in str(e.value) and "SECRET" not in str(e.value)

    def down(*a, **k): raise OSError("no route")

    monkeypatch.setattr(imaplib, "IMAP4_SSL", down)
    with pytest.raises(EmailError, match="IMAP_HOST"):
        ImapReader("h", 993, "u", "good").fetch_from(["sana@example.com"])
    assert ImapReader("h", 993, "u", "good").fetch_from([]) == []


def test_only_replies_to_emails_hirelens_sent_are_kept():
    pytest.importorskip("sqlalchemy")
    from datetime import datetime as dt

    from app.services.reply_service import match_replies
    from integrations.email.imap_reader import Reply
    senders = {"sana@example.com": {"kind": "candidate", "name": "Sana", "job": "Dev", "candidate_id": "c1"}}
    mk = lambda refs, body="hi": Reply(uid=str(refs), from_addr="sana@example.com", from_name="", subject="s", date=dt.now(), body=body, refs=refs)  # noqa: E731
    got = match_replies([mk(("sent-1@hirelens",)), mk(()), mk(("someone-elses@mail",), ""), mk(("older", "sent-2@hirelens"))], senders,
                        {"sent-1@hirelens", "sent-2@hirelens"})
    assert [r["reply"].refs for r in got] == [("sent-1@hirelens",), ("older", "sent-2@hirelens")]
