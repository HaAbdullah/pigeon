from dataclasses import dataclass
from email.headerregistry import HeaderRegistry
from email.message import EmailMessage
from email.parser import BytesHeaderParser
from email.policy import default

# Python's address parser crashes on some malformed addresses, so every header
# is read as plain text instead.
PLAIN_TEXT = default.clone(header_factory=HeaderRegistry(use_default_map=False))


@dataclass(frozen=True)
class Headers:
    subject: str
    sender: str
    recipients: str


def parse_headers(raw: bytes) -> Headers:
    message = BytesHeaderParser(policy=PLAIN_TEXT).parsebytes(raw)
    recipients = [_text(message, name) for name in ("To", "Cc", "Bcc")]
    return Headers(
        subject=_text(message, "Subject"),
        sender=_text(message, "From"),
        recipients=", ".join(value for value in recipients if value),
    )


def _text(message: EmailMessage, name: str) -> str:
    # Postgres text columns reject NUL characters.
    return str(message[name] or "").replace("\x00", "")
