"""Practice mode: nothing leaves the computer. The message is kept in memory so tests and the UI can show it."""
from itertools import count

from integrations.email.base import EmailProvider, SendResult, clean_address, clean_subject

_ids = count(1)


class MockEmail(EmailProvider):
    simulated = True

    def __init__(self) -> None:
        self.sent: list[dict] = []

    def send(self, *, to: str, subject: str, body: str, reply_to: str | None = None) -> SendResult:
        msg = {"to": clean_address(to, "recipient address"), "subject": clean_subject(subject), "body": body, "reply_to": reply_to}
        self.sent.append(msg)
        return SendResult(reference=f"mock-{next(_ids)}", simulated=True)
