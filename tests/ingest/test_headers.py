import pytest

from pigeon.ingest.headers import Headers, parse_headers


def test_reads_subject_sender_and_all_recipients() -> None:
    raw = (
        b"From: Ana Ruiz <ana@example.com>\r\n"
        b"To: bo@example.com\r\n"
        b"Cc: cy@example.com, di@example.com\r\n"
        b"Subject: Launch date\r\n\r\nBody"
    )
    assert parse_headers(raw) == Headers(
        subject="Launch date",
        sender="Ana Ruiz <ana@example.com>",
        recipients="bo@example.com, cy@example.com, di@example.com",
    )


def test_decodes_encoded_and_folded_subject() -> None:
    raw = b"Subject: =?utf-8?B?Q2Fmw6k=?=\r\n budget review\r\n\r\n"
    assert parse_headers(raw).subject == "Caf\u00e9 budget review"


def test_decodes_encoded_sender_name() -> None:
    raw = b"From: =?utf-8?Q?Andr=C3=A9?= <andre@example.com>\r\n\r\n"
    assert parse_headers(raw).sender == "Andr\u00e9 <andre@example.com>"


def test_missing_headers_are_empty() -> None:
    assert parse_headers(b"\r\nBody only") == Headers("", "", "")


@pytest.mark.parametrize(
    "raw",
    [
        b"From: <\r\nTo: ,,;\r\nSubject: =?bad-charset?B?AAAA?=\r\n\r\n",
        b"From: \xff\xfe broken\r\nSubject: raw \xe9 byte\r\n\r\n",
        b"From: a@\r\nTo: undisclosed-recipients:;\r\nSubject: nul\x00byte\r\n\r\n",
        b'From: "unclosed <a@example.com>\r\nTo: @\r\nSubject: ok\r\n\r\n',
        b"From: ]undisclosed-recipients:;:[<.]\r\n\r\n",
        b'To: "\r\nCc: \\:[\r\n\r\n',
        b"From: .\t=?x?b.c@[,?=b.c\r\n\r\n",
        b"",
    ],
)
def test_malformed_headers_become_text_postgres_accepts(raw: bytes) -> None:
    headers = parse_headers(raw)
    for value in (headers.subject, headers.sender, headers.recipients):
        assert "\x00" not in value
        value.encode("utf-8")
