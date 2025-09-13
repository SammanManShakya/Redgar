import re, unicodedata
from pathlib import Path

def ensure_dirs(*paths: str) -> None:
    for p in paths:
        Path(p).mkdir(parents=True, exist_ok=True)

FIN_KEYS = [
    "revenue","sales","net income","eps","earnings","operating income",
    "gross margin","operating margin","cash flow","free cash flow","capex",
    "assets","liabilities","equity","goodwill","debt","guidance","md&a",
    "risk factors","item 7","item 8","item 2"
]

ITEM_RE = re.compile(r"\bitem\s+([1-9]|1[0-5])(\.|:)?\s*(.+)?", re.I)

def normalize_text(s: str) -> str:
    s = unicodedata.normalize("NFKC", s).replace("\xa0"," ").strip()
    return re.sub(r"[ \t]+"," ", s)

def summarize_financial_lines(text: str, max_lines: int = 80) -> list[str]:
    lines = normalize_text(text).splitlines()
    out = []
    for ln in lines:
        low = ln.lower()
        if any(k in low for k in FIN_KEYS):
            out.append(ln.strip())
        if len(out) >= max_lines:
            break
    return out

def extract_sections(text: str) -> dict:
    sections = {}
    current = "body"
    buf = []
    for ln in normalize_text(text).splitlines():
        m = ITEM_RE.search(ln)
        if m:
            sections[current] = "\n".join(buf).strip()
            buf = []
            num = m.group(1)
            title = m.group(3) or ""
            current = f"Item {num} {title}".strip()
        else:
            buf.append(ln)
    sections[current] = "\n".join(buf).strip()
    return sections
