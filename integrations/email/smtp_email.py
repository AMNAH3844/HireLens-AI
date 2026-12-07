"""Real email through any SMTP server (Gmail, Outlook, a company server). Free for normal volumes; standard library only."""
import smtplib
import ssl
from email.message import EmailMessage
from email.utils import formataddr, make_msgid

from integrations.email.base import EmailError, EmailProvider, SendResult, clean_address, clean_subject


class SmtpEmail(EmailProvider):
    def __init__(self, host: str, port: int, user: str, password: str, from_address: str, from_name: str = "", timeout: int = 20) -> None:
        self.host, self.port, self.user, self.password = host, int(port), user, password
        self.from_address = clean_address(from_address, "sender address (EMAIL_FROM / SMTP_USER)")
        self.from_name = (from_name or "").replace("\r", " ").replace("\n", " ").strip()
        self.timeout = timeout

    def _connect(self) -> smtplib.SMTP:
        ctx = ssl.create_default_context()
        if self.port == 465:
            return smtplib.SMTP_SSL(self.host, self.port, timeout=self.timeout, context=ctx)
        server = smtplib.SMTP(self.host, self.port, timeout=self.timeout)
        server.ehlo()
        server.starttls(context=ctx)
        server.ehlo()
        return server

    def send(self, *, to: str, subject: str, body: str, reply_to: str | None = None) -> SendResult:
        msg = EmailMessage()
        msg["To"] = clean_address(to, "recipient address")
        msg["From"] = formataddr((self.from_name, self.from_address)) if self.from_name else self.from_address
        msg["Subject"] = clean_subject(subject)
        msg["Message-ID"] = make_msgid()
        if reply_to:
            msg["Reply-To"] = clean_address(reply_to, "reply-to address")
        msg.set_content(body)
        try:
            with self._connect() as server:
                if self.user:
                    server.login(self.user, self.password)
                server.send_message(msg)
        except smtplib.SMTPAuthenticationError as exc:
            raise EmailError("The email server refused the login. For Gmail, turn on 2-step verification and use an "
                             "App Password (not your normal password) as SMTP_PASSWORD.") from exc
        except smtplib.SMTPRecipientsRefused as exc:
            raise EmailError("The email server rejected the candidate's address. Check it for typos.") from exc
        except (smtplib.SMTPException, OSError) as exc:  # includes timeouts and DNS/connection problems
            raise EmailError(f"Could not send the email ({type(exc).__name__}). Check SMTP_HOST, SMTP_PORT and your internet connection.") from exc
        return SendResult(reference=msg["Message-ID"], simulated=False)
