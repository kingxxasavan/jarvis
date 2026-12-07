"""Turn assistant text into something a TTS voice can say naturally."""
import re

from num2words import num2words

_LIST_ITEM = re.compile(r"^\s*(?:[-*\u2022]|\d+\.)\s+(.+?)\s*$")
_URL = re.compile(r"https?://[^\s)\]]*[^\s.,;:!?)\]]")
_PATH = re.compile(
    r"(?:\b(?:to|in)\s+)?(?<![^\s(])(?:[A-Za-z]:\\[^\s]*[^\s.,;:!?]|~?\.{0,2}/[^\s]*[^\s.,;:!?])"
)
_AMOUNT = r"\d{1,3}(?:,\d{3})+|\d+"
_MONEY = re.compile(rf"\$({_AMOUNT})(?:\.(\d+))?(?:\s+(thousand|million|billion|trillion)\b)?")
_TIME = re.compile(r"\b(\d{1,2}):(\d{2})\b")
_ORDINAL = re.compile(r"\b(\d+)(?:st|nd|rd|th)\b")
_DECIMAL = re.compile(r"\b(\d+)\.(\d+)\b")
_INTEGER = re.compile(rf"\b(?:{_AMOUNT})\b")


def _words(n: int) -> str:
    return num2words(n)


def _strip_markdown(text: str) -> str:
    text = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"\*\*(.+?)\*\*|__(.+?)__", lambda m: m.group(1) or m.group(2), text)
    text = re.sub(r"^\s*#+\s*", "", text, flags=re.MULTILINE)
    return text.replace("`", "")


def _lists_to_sentences(text: str) -> str:
    out: list[str] = []
    items: list[str] = []

    def flush() -> None:
        if not items:
            return
        if len(items) == 1:
            body = items[0]
        elif len(items) == 2:
            body = f"{items[0]} and {items[1]}"
        else:
            body = ", ".join(items[:-1]) + f", and {items[-1]}"
        out.append(body[0].upper() + body[1:] + ".")
        items.clear()

    for line in text.split("\n"):
        m = _LIST_ITEM.match(line)
        if m:
            item = m.group(1).rstrip(".;,").strip()
            if item:
                items.append(item)
        else:
            flush()
            out.append(line)
    flush()
    return "\n".join(out)


def _money(m: re.Match) -> str:
    dollars = int(m.group(1).replace(",", ""))
    frac, scale = m.group(2), m.group(3)
    if scale or (frac and len(frac) != 2):
        number = _decimal_words(dollars, frac) if frac else _words(dollars)
        return f"{number} {scale + ' ' if scale else ''}dollars"
    cents = int(frac) if frac else 0
    parts = []
    if dollars or not cents:
        parts.append(f"{_words(dollars)} {'dollar' if dollars == 1 else 'dollars'}")
    if cents:
        parts.append(f"{_words(cents)} {'cent' if cents == 1 else 'cents'}")
    return " and ".join(parts)


def _decimal_words(whole: int, frac: str) -> str:
    digits = " ".join(_words(int(d)) for d in frac)
    return f"{_words(whole)} point {digits}"


def _time(m: re.Match) -> str:
    hour, minute = int(m.group(1)), int(m.group(2))
    if minute == 0:
        return f"{_words(hour)} o'clock"
    if minute < 10:
        return f"{_words(hour)} oh {_words(minute)}"
    return f"{_words(hour)} {_words(minute)}"


def _decimal(m: re.Match) -> str:
    return _decimal_words(int(m.group(1)), m.group(2))


def to_speech(text: str) -> str:
    text = _strip_markdown(text)
    text = text.replace("%", " percent")
    text = _URL.sub("the link", text)
    text = _PATH.sub("", text)
    text = _lists_to_sentences(text)
    text = _MONEY.sub(_money, text)
    text = _TIME.sub(_time, text)
    text = _ORDINAL.sub(lambda m: num2words(int(m.group(1)), to="ordinal"), text)
    text = _DECIMAL.sub(_decimal, text)
    text = _INTEGER.sub(lambda m: _words(int(m.group(0).replace(",", ""))), text)
    text = re.sub(r"[/\\`*#]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


_ABBREVIATIONS = {"mr", "mrs", "ms", "dr", "st", "e.g", "i.e"}
_BOUNDARY = re.compile(r"[.!?]+[\"')\]]*\s+")


def split_sentences(text: str) -> list[str]:
    """Split text into sentences for speaking. Does not split after common abbreviations
    (Mr., Dr., e.g., i.e.) or inside decimals like 3.5."""
    sentences: list[str] = []
    start = 0
    for m in _BOUNDARY.finditer(text):
        end = m.end()
        before = text[start : m.start() + 1]
        if m.group().lstrip().startswith(".") and not m.group().startswith(".."):
            last = before.rstrip(".").rsplit(None, 1)[-1].lower() if before.rstrip(".") else ""
            if last in _ABBREVIATIONS:
                continue
        sentences.append(text[start:end].strip())
        start = end
    sentences.append(text[start:].strip())
    return [s for s in sentences if s]
