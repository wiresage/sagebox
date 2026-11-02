from __future__ import annotations

import pytest

from sagebox.secrets import REDACTED, Redactor, redact_text
from sagebox.secrets.redaction import redact_data


@pytest.mark.parametrize(
    ("text", "leaked"),
    [
        ("/ppp secret add name=u1 password=hunter2 service=pptp", "hunter2"),
        ('/ppp secret add name=u1 password="two words" service=pptp', "two words"),
        ('/interface wireguard add name=wg0 private-key="aGVsbG8gd29ybGQ=" listen-port=13231', "aGVsbG8gd29ybGQ="),
        ('/interface wireless security-profiles set wpa2-pre-shared-key="Sup3rSecret!" name=p1', "Sup3rSecret!"),
        ("/ip ipsec identity add peer=p1 secret=abcdef12345 auth-method=pre-shared-key", "abcdef12345"),
        ('/ip ipsec identity add peer=p1 psk="long pre shared value"', "long pre shared value"),
        ('/snmp set contact=me community="public-ro" enabled=yes', "public-ro"),
        ('{"password": "json-secret", "name": "x"}', "json-secret"),
        ("api-key: sk-test-1234567890", "sk-test-1234567890"),
        ("token=ghp_exampleExampleExample", "ghp_exampleExampleExample"),
        ("enc-key=00112233445566778899 auth-key=aabbccddeeff", "00112233445566778899"),
    ],
)
def test_credentials_are_redacted(text: str, leaked: str) -> None:
    result = redact_text(text)
    assert leaked not in result
    assert REDACTED in result


def test_private_key_blocks_are_redacted() -> None:
    pem = "-----BEGIN RSA PRIVATE KEY-----\nMIIEow\nabc\n-----END RSA PRIVATE KEY-----"
    assert redact_text(f"before\n{pem}\nafter") == f"before\n{REDACTED}\nafter"


def test_ordinary_text_is_left_alone() -> None:
    text = '/ip address add address=192.168.88.1/24 interface=bridge comment="LAN gateway" password-protected-note'
    assert redact_text(text) == text


def test_literal_secrets_are_scrubbed_in_any_shape() -> None:
    redactor = Redactor(["my-router-pass", "ab"])
    assert redactor.text("login failed for my-router-pass on host") == f"login failed for {REDACTED} on host"
    # a very short secret is only removed as a whole word
    assert redactor.text("ab cab") == f"{REDACTED} cab"
    redactor.add("later-secret")
    assert "later-secret" not in redactor.text("x later-secret y")


def test_nested_data_is_redacted() -> None:
    data = {"user": "admin", "password": "p4ss", "items": [{"note": "token=abc123"}, ("secret=zzz",)], "n": 3}
    result = redact_data(data)
    assert result["password"] == REDACTED
    assert result["user"] == "admin"
    assert "abc123" not in str(result)
    assert "zzz" not in str(result)
    assert result["n"] == 3


def test_empty_sensitive_values_stay_empty() -> None:
    assert redact_data({"password": ""}) == {"password": ""}
