"""Email provider contract. Providers only deliver a message HR has already approved; they never decide what to send."""
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass

ADDRESS_RE = re.compile(r"[^@\s<>,;\"']+@[^@\s<>,;\"']+\.[A-Za-z]{2,}")


class EmailError(Exception):
    """A delivery problem, written so HR can act on it. Never contains passwords or keys."""


@dataclass
class SendResult:
    reference: str
    simulated: bool = False


def clean_address(value: str | None, label: str = "email address") -> str:
    """One plain address only. Rejects line breaks (header injection), lists and display names."""
    v = (value or "").strip()
    if not v or "\r" in v or "\n" in v or not ADDRESS_RE.fullmatch(v):
        raise EmailError(f"The {label} does not look valid.")
    return v


def clean_subject(value: str | None) -> str:
    v = re.sub(r"\s+", " ", (value or "").replace("\r", " ").replace("\n", " ")).strip()
    if not v:
        raise EmailError("The email needs a subject.")
    return v[:200]


class EmailProvider(ABC):
    simulated: bool = False

    @abstractmethod
    def send(self, *, to: str, subject: str, body: str, reply_to: str | None = None) -> SendResult: ...
