"""Deterministic outbound evidence redaction; no model-stage policy."""
import re

SECRET_FIELD = re.compile(
    r"api[_ -]?key|password|secret|authorization|(?:access|read)[_ -]?token|"
    r"finance_core_(?:plugin_read|access)_token|frag_extension_token", re.IGNORECASE)
SECRET = re.compile(
    rf'''(?:{SECRET_FIELD.pattern})["']?\s*[:=]\s*(?:bearer\s+)?'''
    r'''(?:"(?:\\.|[^"\\\r\n])*"|'(?:\\.|[^'\\\r\n])*'|\S+)''', re.IGNORECASE)
BEARER = re.compile(r"\bbearer[ \t]+[A-Za-z0-9._~+/-]{12,}=*", re.IGNORECASE)
EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}\b")
KEY = re.compile(r"\bsk-[A-Za-z0-9_-]{8,}\b")
BIDI = re.compile(r"[\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069]")


def ordered_secrets(*values: str) -> tuple[str, ...]:
    # A rotated token can share a prefix with the previous value.
    return tuple(sorted(dict.fromkeys(values), key=len, reverse=True))


def redact(text: str, secrets: tuple[str, ...] = ()) -> str:
    # A known credential may itself contain an email or a key-like substring.
    # Remove the whole value before pattern redaction could leave a suffix.
    value = text
    for secret in secrets:
        if secret:
            value = value.replace(secret, "[REDACTED_SECRET]")
    for pattern in (SECRET, BEARER, KEY):
        value = pattern.sub("[REDACTED_SECRET]", value)
    value = EMAIL.sub("[REDACTED_EMAIL]", value)
    return BIDI.sub("[REDACTED_CONTROL]", value)


def redact_value(value, secrets: tuple[str, ...] = ()):
    if isinstance(value, str):
        return redact(value, secrets)
    if isinstance(value, dict):
        return {key: "[REDACTED_SECRET]" if SECRET_FIELD.fullmatch(key)
                else redact_value(item, secrets) for key, item in value.items()}
    if isinstance(value, (tuple, list)):
        return [redact_value(item, secrets) for item in value]
    return value
