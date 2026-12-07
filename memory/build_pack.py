"""Build the portable memory pack from the master file.

savan-memory.md is the single source of truth. This script splits it into one Markdown file per section and
writes pack.json, a machine-readable list of every fact, so any AI or project can load the pack.

Run:  python build_pack.py
"""
import json
import re
from datetime import date
from pathlib import Path

HERE = Path(__file__).parent
MASTER = HERE / "savan-memory.md"
OUT = HERE / "memory-pack"

TAG = re.compile(r"`\[(high|mid|low)\s*·\s*([^\]`]*?)\]`")
CONFIRM = re.compile(r"\[to confirm\]")


def slug(title: str) -> str:
    title = re.sub(r"^\d+[a-z0-9]*\.\s*", "", title)
    return re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:40]


def sections(text: str):
    """Yield (number, title, body) for every '## ' section."""
    parts = re.split(r"^## ", text, flags=re.M)
    for part in parts[1:]:
        head, _, body = part.partition("\n")
        m = re.match(r"(\d+[a-z0-9]*)\.\s*(.*)", head)
        num, title = (m.group(1), m.group(2)) if m else ("", head)
        yield num, title.strip(), body.strip()


def facts(body: str):
    """Top-level bullets (with their indented continuation lines) and table rows become facts."""
    items, current = [], None
    for line in body.splitlines():
        if line.startswith("- "):
            if current:
                items.append(current)
            current = line[2:]
        elif current is not None and line.startswith("  ") and line.strip():
            current += " " + line.strip()
        else:
            if current:
                items.append(current)
                current = None
            row = line.strip()
            if row.startswith("|") and not re.match(r"^\|[\s\-|]+\|$", row) and "---" not in row:
                cells = [c.strip() for c in row.strip("|").split("|")]
                items.append(" | ".join(c for c in cells if c))
    if current:
        items.append(current)
    return items


def main():
    text = MASTER.read_text(encoding="utf-8")
    OUT.mkdir(exist_ok=True)
    for old in OUT.glob("*.md"):
        if old.name != "README.md":
            old.unlink()

    all_facts, index = [], []
    for i, (num, title, body) in enumerate(sections(text)):
        private = title.startswith("PRIVATE")
        name = f"{i:02d}-{slug(title)}.md"
        (OUT / name).write_text(f"# {title}\n\n{body}\n", encoding="utf-8")
        index.append({"file": name, "section": title, "private": private})
        for n, raw in enumerate(facts(body)):
            tag = TAG.search(raw)
            clean = TAG.sub("", raw).strip()
            if not clean or clean.startswith("Section | ") or clean.startswith("Who | ") or clean.startswith("Friend | "):
                continue
            all_facts.append({
                "id": f"{slug(title)}-{n:03d}",
                "section": title,
                "text": clean,
                "confidence": tag.group(1) if tag else None,
                "source": tag.group(2).strip() if tag else None,
                "to_confirm": bool(CONFIRM.search(raw)),
                "private": private,
            })

    pack = {
        "subject": "Savan",
        "format": "memory-pack/1",
        "built": date.today().isoformat(),
        "master": MASTER.name,
        "files": index,
        "facts": all_facts,
    }
    (OUT / "pack.json").write_text(json.dumps(pack, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"{len(index)} sections, {len(all_facts)} facts -> {OUT}")


if __name__ == "__main__":
    main()
