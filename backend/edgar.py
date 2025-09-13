import os, json, time, re
from pathlib import Path
import httpx
from bs4 import BeautifulSoup

BASE = "https://data.sec.gov"
ARCH = "https://www.sec.gov/Archives/edgar/data"

SEC_UA = os.environ.get("SEC_USER_AGENT", "Example Contact email@example.com")
HEADERS = {
    "User-Agent": SEC_UA,                        # SEC requires real name + email
    "Accept": "text/html,application/json;q=0.9,*/*;q=0.8",
    "Accept-Encoding": "gzip, deflate",
    "Connection": "keep-alive",
}

# Reuse a single HTTP/2 client (fewer handshakes; faster)
_CLIENT = httpx.Client(http2=True, headers=HEADERS, timeout=30.0, follow_redirects=True)

CACHE_DIR = Path("data/edgar_cache")
CACHE_DIR.mkdir(parents=True, exist_ok=True)

def _get(url: str, as_json: bool = False):
    """HTTP GET with persistent client and clean error for SEC 403."""
    r = _CLIENT.get(url)
    if r.status_code == 403:
        raise RuntimeError(
            "SEC returned 403. Set a real SEC_USER_AGENT in .env (Your Name your@email.com)."
        )
    r.raise_for_status()
    return r.json() if as_json else r.text

def company_tickers():
    """Cached map of ticker -> (CIK, title) from SEC."""
    path = CACHE_DIR / "company_tickers.json"
    if not path.exists() or time.time() - path.stat().st_mtime > 86400 * 7:
        txt = _get("https://www.sec.gov/files/company_tickers.json")
        path.write_text(txt, encoding="utf-8")
    return json.loads(path.read_text(encoding="utf-8"))

def ticker_to_cik10(ticker: str) -> tuple[str, str]:
    t = ticker.upper().strip()
    data = company_tickers()
    for _, row in data.items():
        if row.get("ticker", "").upper() == t:
            cik_int = int(row["cik_str"])
            return f"{cik_int:010d}", row.get("title", "")
    raise ValueError(f"Ticker {ticker} not found")

def submissions(cik10: str) -> dict:
    return _get(f"{BASE}/submissions/CIK{cik10}.json", as_json=True)

def recent_filings(cik10: str, forms=("10-K", "10-Q"), limit=5) -> list[dict]:
    js = submissions(cik10)
    rec = js.get("filings", {}).get("recent", {})
    out = []
    for form, acc, prim, date in zip(
        rec.get("form", []),
        rec.get("accessionNumber", []),
        rec.get("primaryDocument", []),
        rec.get("filingDate", []),
    ):
        if form in forms:
            out.append({"form": form, "accession": acc, "primary": prim, "filingDate": date})
            if len(out) >= limit:
                break
    return out

def primary_doc_url(cik10: str, accession: str, primary_doc: str) -> str:
    cik_wo = str(int(cik10))
    acc_clean = accession.replace("-", "")
    return f"{ARCH}/{cik_wo}/{acc_clean}/{primary_doc}"

def download_filing_text(url: str) -> str:
    """Fetch primary document (usually HTML) and return fast, clean text."""
    html = _get(url, as_json=False)
    # lxml parser is faster than html.parser; requires `lxml` installed
    soup = BeautifulSoup(html, "lxml")
    # Drop non-content
    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    # Raw text with newlines
    text = soup.get_text("\n")
    # Normalize whitespace to keep things compact + consistent
    text = re.sub(r"[ \t]+\n", "\n", text)   # trailing spaces per line
    text = re.sub(r"\n{3,}", "\n\n", text)   # collapse >2 blank lines
    return text.strip()
