"""Turn the project documents into small, citable passages."""
from __future__ import annotations
import re
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SOURCES = {"Guide": ROOT / "assistant/knowledge/complete_guide.txt",
           "README": ROOT / "README.md", "Hardware": ROOT / "hardware/README.md"}
HEADING = re.compile(r"^(?:#{1,4}\s+(.+)|(\d(?:\.\d)?)\s+([A-Z][^\n]{3,80}))$")


@dataclass(frozen=True)
class Passage:
    id: str
    source: str
    heading: str
    page: int | None
    text: str

    @property
    def cite(self) -> str:
        return f"{self.source}, {'p. %d, ' % self.page if self.page else ''}{self.heading}"


def _split(words: list[str], size: int, overlap: int):
    if len(words) <= size:
        yield words
        return
    step = size - overlap
    for s in range(0, len(words) - overlap, step):
        yield words[s:s + size]


def load_passages(size: int = 100, overlap: int = 25) -> list[Passage]:
    out: list[Passage] = []
    for name, path in SOURCES.items():
        page, heading, buf = None, "Introduction", []

        def flush():
            words = " ".join(buf).split()
            for part in _split(words, size, overlap):
                if len(part) >= 8:
                    out.append(Passage(f"{name[0]}{len(out)}", name, heading, page, " ".join(part)))
            buf.clear()

        for line in path.read_text(encoding="utf-8").splitlines():
            m = re.match(r"<<page (\d+)>>", line)
            if m:
                flush(); page = int(m.group(1)); continue
            h = HEADING.match(line.strip())
            if h:
                flush(); heading = (h.group(1) or f"{h.group(2)} {h.group(3)}").strip(); continue
            if line.strip() and not re.fullmatch(r"[|\-:\s`]+", line):
                buf.append(line.strip().strip("|"))
        flush()
    return out
