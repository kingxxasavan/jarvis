"""Turns streamed reply text into whole sentences, so speech can start early."""
from __future__ import annotations

from jarvis_shared.speech_text import split_sentences


class SentenceChunker:
    def __init__(self) -> None:
        self._buf = ""

    def feed(self, text: str) -> list[str]:
        """Add text; return the sentences that are now complete."""
        self._buf += text
        parts = split_sentences(self._buf)
        if not parts:
            return []
        if self._buf[-1:].isspace():
            # A boundary followed by whitespace closes the last sentence too,
            # unless it ended on an abbreviation ("Mr. ") that keeps it open.
            last_closed = len(split_sentences(self._buf + "x")) > len(parts)
            done, rest = (parts, "") if last_closed else (parts[:-1], parts[-1] + " ")
        else:
            done, rest = parts[:-1], parts[-1]
        self._buf = rest
        return done

    def flush(self) -> list[str]:
        """Return whatever is left as a last sentence."""
        rest, self._buf = self._buf.strip(), ""
        return [rest] if rest else []
