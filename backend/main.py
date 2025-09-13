import os, uuid
from pathlib import Path
from typing import Optional, Literal
from fastapi import FastAPI, UploadFile, File, Form, HTTPException
from fastapi.staticfiles import StaticFiles
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from dotenv import load_dotenv

from rag import RAGService
from edgar import ticker_to_cik10, recent_filings, primary_doc_url, download_filing_text
from db import init_db, add_message, get_history, upsert_doc_summary, list_doc_summaries
from utils import ensure_dirs

load_dotenv()

APP = FastAPI(title="Gen-Fin-RAG")

ALLOWED_ORIGINS = [
    "http://localhost:5173",
    "http://127.0.0.1:5173",
    # add more if you expose via tunnel, e.g. "https://<subdomain>.trycloudflare.com"
]

APP.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,   # don't use "*" with allow_credentials=True
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

DATA_DIR = os.environ.get("DATA_DIR", "./data")
CHROMA_DIR = os.environ.get("CHROMA_DIR", "./chroma")
ensure_dirs(DATA_DIR, CHROMA_DIR)

init_db()
rag = RAGService(collection="filings")


class ChatReq(BaseModel):
    session_id: Optional[str] = None
    query: str
    top_k: int = 8


@APP.get("/health")
def health():
    return {"ok": True}


@APP.post("/ingest/upload")
async def ingest_upload(
    file: UploadFile = File(...),
    company: str = Form(""),
    form: str = Form(""),
    filing_date: str = Form(""),
):
    try:
        up_dir = Path(DATA_DIR) / "uploads"
        ensure_dirs(str(up_dir))
        dest = up_dir / file.filename
        with open(dest, "wb") as f:
            f.write(await file.read())

        meta = {
            "doc_id": str(uuid.uuid4()),
            "source": "upload",
            "company": company,
            "form": form,
            "filing_date": filing_date,
            "path": str(dest),
        }
        res = rag.ingest_pdf(str(dest), meta)
        summary = {"highlights": res["financial_lines"], "sections": res["sections_found"]}
        upsert_doc_summary(
            meta["doc_id"],
            {
                "source": "upload",
                "company": company,
                "form": form,
                "filing_date": filing_date,
                "summary": summary,
            },
        )
        return {"ok": True, "doc_id": meta["doc_id"], "chunks": res["chunks"], "summary": summary}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"upload ingest failed: {e}")


@APP.post("/ingest/sec")
def ingest_sec(
    ticker: str = Form(...),
    form: Literal["10-K", "10-Q"] = Form("10-K"),
    limit: int = Form(1),
):
    try:
        cik10, company = ticker_to_cik10(ticker)
        filings = recent_filings(cik10, forms=(form,), limit=limit)
        if not filings:
            raise HTTPException(status_code=404, detail=f"No {form} filings found for {ticker}")
        results = []
        for f in filings:
            url = primary_doc_url(cik10, f["accession"], f["primary"])
            text = download_filing_text(url)
            meta = {
                "doc_id": f"{ticker.upper()}_{f['form']}_{f['filingDate']}",
                "source": "sec",
                "company": company,
                "form": f["form"],
                "filing_date": f["filingDate"],
                "url": url,
            }
            res = rag.ingest_text(text, meta)
            summary = {
                "highlights": res["financial_lines"],
                "sections": res["sections_found"],
                "url": url,
            }
            upsert_doc_summary(
                meta["doc_id"],
                {
                    "source": "sec",
                    "company": company,
                    "form": f["form"],
                    "filing_date": f["filingDate"],
                    "summary": summary,
                },
            )
            results.append({"doc_id": meta["doc_id"], "chunks": res["chunks"], "summary": summary})
        return {"ok": True, "results": results, "cik": cik10}
    except HTTPException:
        raise
    except Exception as e:
        # surfaces real reason to the browser & keeps CORS headers
        raise HTTPException(status_code=502, detail=f"SEC ingest failed: {e}")


@APP.get("/docs/list")
def docs_list():
    return {"docs": list_doc_summaries()}


def _history_to_tuples(history) -> list[tuple[str, str]]:
    """
    Normalize history to [(role, content), ...] regardless of shape (dicts or tuples).
    """
    out: list[tuple[str, str]] = []
    for m in history or []:
        if isinstance(m, dict):
            role = m.get("role") or "user"
            content = m.get("content") or ""
            out.append((role, content))
        elif isinstance(m, (list, tuple)) and len(m) >= 2:
            out.append((str(m[0]), str(m[1])))
    return out


@APP.post("/chat")
def chat(payload: ChatReq):
    try:
        sid = payload.session_id or str(uuid.uuid4())

        # 1) Get prior history BEFORE adding the new user turn
        raw_history = get_history(sid, limit=50)
        hist_tuples = _history_to_tuples(raw_history)

        # 2) Clamp K and retrieve context
        k = max(2, min(int(payload.top_k or 8), 12))
        docs = rag.retrieve(payload.query, k=k)

        # 3) Ask the model with prior history + current question (NOT yet saved)
        answer = rag.answer(hist_tuples, payload.query, docs)

        # 4) Persist both turns after we have the answer
        add_message(sid, "user", payload.query)
        add_message(sid, "assistant", answer)

        # 5) Return the fresh answer
        return {"session_id": sid, "answer": answer}
    except Exception as e:
        raise HTTPException(status_code=500, detail=f"chat failed: {e}")


# Serve built frontend as same-origin (no CORS) if present
FRONT_DIST = Path(__file__).resolve().parent.parent / "frontend" / "dist"
if FRONT_DIST.exists():
    APP.mount("/", StaticFiles(directory=str(FRONT_DIST), html=True), name="static")
