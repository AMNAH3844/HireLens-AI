from app.core.config import Settings
from integrations.email.base import EmailError, EmailProvider
from integrations.email.mock_email import MockEmail
from integrations.email.smtp_email import SmtpEmail


def build_email(settings: Settings) -> tuple[EmailProvider, str]:
    """Return (provider, note for the UI). Falls back to practice mode when SMTP is not fully set up."""
    provider = settings.email_provider
    if provider in ("", "mock", "off", "none"):
        return MockEmail(), "Email is not connected: EMAIL_PROVIDER in .env is not 'smtp', so nothing is really sent."
    if provider == "smtp":
        if not (settings.smtp_user and settings.smtp_password):
            return MockEmail(), "EMAIL_PROVIDER=smtp but SMTP_USER or SMTP_PASSWORD is empty in .env. Nothing is really sent until this is fixed."
        try:
            return (SmtpEmail(settings.smtp_host, settings.smtp_port, settings.smtp_user, settings.smtp_password,
                              settings.email_from or settings.smtp_user, settings.email_from_name), "")
        except EmailError as exc:
            return MockEmail(), f"{exc} Nothing is really sent until this is fixed."
    return MockEmail(), f"Unknown EMAIL_PROVIDER '{provider}'. Nothing is really sent until this is fixed."


def build_imap(settings: Settings):
    """(reader or None, note). Uses the same Gmail address and App Password as sending unless IMAP_* is set."""
    from integrations.email.imap_reader import ImapReader
    if not (settings.imap_user and settings.imap_password):
        return None, "Set SMTP_USER and SMTP_PASSWORD (or IMAP_USER and IMAP_PASSWORD) in .env to read replies."
    return ImapReader(settings.imap_host, settings.imap_port, settings.imap_user, settings.imap_password), ""
