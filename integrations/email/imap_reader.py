"""Read replies from the HR mailbox (free: Gmail/Outlook IMAP with the same app password). Read-only: messages are never
marked as read, moved or deleted, and only mail from addresses we already know (candidates, interviewers) is fetched."""
import imaplib
import re
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from email import message_from_bytes, policy
from email.utils import parseaddr, parsedate_to_datetime

from integrations.email.base import ADDRESS_RE, EmailError

MAX_BODY = 1500
QUOTE_CUT = re.compile(r"^(on .{5,120} wrote:|-{2,}\s*original message\s*-{2,}|from:\s.+|_{5,}|sent from my .+)$", re.I)
PHONE_RE = re.compile(r"\+?\d[\d\s\-().]{7,17}\d")


@dataclass
class Reply:
    uid: str
    from_addr: str
    from_name: str
    subject: str
    date: datetime | None
    body: str
    refs: tuple[str, ...] = ()  # Message-IDs this mail answers (In-Reply-To / References)


def clean_body(text: str) -> str:
    """Only what the person wrote: drop quoted lines and everything under 'On ... wrote:' / 'Original message'."""
    keep = []
    for line in (text or "").replace("\r", "").split("\n"):
        stripped = line.strip()
        if QUOTE_CUT.match(stripped) and keep:
            break
        if stripped.startswith(">"):
            continue
        keep.append(line)
    out = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()
    return out[:MAX_BODY] + ("..." if len(out) > MAX_BODY else "")


def extract_phones(text: str) -> list[str]:
    seen, out = set(), []
    for m in PHONE_RE.findall(text or ""):
        digits = re.sub(r"\D", "", m)
        if 9 <= len(digits) <= 15 and digits not in seen:
            seen.add(digits)
            out.append(" ".join(m.split()))
    return out[:3]


def normalise_id(value: str) -> str:
    return value.strip().strip("<>").strip().lower()


def _refs_of(msg) -> tuple[str, ...]:
    raw = f"{msg.get('In-Reply-To', '')} {msg.get('References', '')}"
    return tuple(dict.fromkeys(normalise_id(x) for x in re.findall(r"<[^<>\s]+>", raw)))


def _body_of(msg) -> str:
    part = msg.get_body(preferencelist=("plain", "html"))
    if part is None:
        return ""
    text = part.get_content()
    if part.get_content_type() == "text/html":
        text = re.sub(r"<(script|style).*?</\1>", " ", text, flags=re.S | re.I)
        text = re.sub(r"<br\s*/?>|</p>|</div>", "\n", text, flags=re.I)
        text = re.sub(r"<[^>]+>", " ", text)
    return text


class ImapReader:
    def __init__(self, host: str, port: int, user: str, password: str, timeout: int = 20) -> None:
        self.host, self.port, self.user, self.password, self.timeout = host, int(port), user, password, timeout

    def fetch_from(self, addresses: list[str], days: int = 30, per_sender: int = 5) -> list[Reply]:
        addresses = sorted({a.strip().lower() for a in addresses if a and ADDRESS_RE.fullmatch(a.strip())})[:150]
        if not addresses:
            return []
        since = (datetime.now(timezone.utc) - timedelta(days=days)).strftime("%d-%b-%Y")
        out: list[Reply] = []
        try:
            box = imaplib.IMAP4_SSL(self.host, self.port, timeout=self.timeout)
            try:
                box.login(self.user, self.password)
                box.select("INBOX", readonly=True)
                for addr in addresses:
                    status, data = box.search(None, "FROM", f'"{addr}"', "SINCE", since)
                    ids = (data[0].split() if status == "OK" and data and data[0] else [])[-per_sender:]
                    for uid in ids:
                        status, parts = box.fetch(uid, "(BODY.PEEK[])")
                        if status != "OK" or not parts or not isinstance(parts[0], tuple):
                            continue
                        msg = message_from_bytes(parts[0][1], policy=policy.default)
                        name, sender = parseaddr(str(msg.get("From", "")))
                        if sender.lower() != addr:  # the search is a substring match; keep exact senders only
                            continue
                        try:
                            when = parsedate_to_datetime(str(msg.get("Date"))) if msg.get("Date") else None
                        except (TypeError, ValueError):
                            when = None
                        out.append(Reply(uid=f"{addr}:{uid.decode()}", from_addr=addr, from_name=name,
                                         subject=" ".join(str(msg.get("Subject", "")).split())[:200], date=when,
                                         body=clean_body(_body_of(msg)), refs=_refs_of(msg)))
            finally:
                try:
                    box.logout()
                except Exception:  # noqa: BLE001
                    pass
        except imaplib.IMAP4.error as exc:
            raise EmailError("The mailbox refused the login. Use the same App Password as for sending, and turn IMAP on in Gmail "
                             "settings (Settings, Forwarding and POP/IMAP).") from exc
        except (OSError, TimeoutError) as exc:
            raise EmailError(f"Could not reach the mailbox ({type(exc).__name__}). Check IMAP_HOST and your internet connection.") from exc
        out.sort(key=lambda r: r.date or datetime.min.replace(tzinfo=timezone.utc), reverse=True)
        return out
