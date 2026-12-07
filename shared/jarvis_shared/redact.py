"""Remove one-time codes, keys and passwords from text before it is stored or sent."""
import re

REDACTED = "[redacted]"

# keyword, up to 25 non-digit characters, then 4-8 digits optionally split by '-' or ' '
_CODE = re.compile(
    r"(\b(?:code|otp|verification|passcode|pin|2fa)\b[^\d\n]{0,25}?)(?<!\d)(\d(?:[- ]?\d){3,7})(?!\d)",
    re.IGNORECASE,
)
_KEYS = re.compile(
    r"\bnvapi-[A-Za-z0-9_\-]+"
    r"|\bsk-[A-Za-z0-9_\-]{6,}"
    r"|\bghp_[A-Za-z0-9]+"
    r"|(?<![A-Za-z0-9+/=])[A-Za-z0-9+/=]{32,}"
)
_PASSWORD = re.compile(
    r"""(\b(?:password|pass|pwd)\s*(?::|\bis\b\s*:?)\s*)(?:"[^"]*"|'[^']*'|\S+)""",
    re.IGNORECASE,
)


def redact(text: str) -> str:
    text = _CODE.sub(lambda m: m.group(1) + REDACTED, text)
    text = _PASSWORD.sub(lambda m: m.group(1) + REDACTED, text)
    return _KEYS.sub(REDACTED, text)
