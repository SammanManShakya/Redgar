import os, uuid, hashlib
from pathlib import Path
from typing import List
from dotenv import load_dotenv

load_dotenv()

from langchain_chroma import Chroma
from langchain_huggingface import HuggingFaceEmbeddings
from langchain_ollama import ChatOllama
from langchain_core.documents import Document
from langchain_core.messages import SystemMessage, HumanMessage, AIMessage
from chromadb import PersistentClient

import fitz  # PyMuPDF
import pdfplumber

from utils import ensure_dirs, normalize_text, summarize_financial_lines, extract_sections

# ----------------- ENV / PATHS -----------------
CHROMA_DIR = os.environ.get("CHROMA_DIR", "./chroma")
DATA_DIR   = os.environ.get("DATA_DIR", "./data")
EMB_MODEL  = os.environ.get("EMB_MODEL", "BAAI/bge-small-en-v1.5")
LLM_MODEL  = os.environ.get("LLM_MODEL", "qwen2.5:1.5b-instruct")

NUM_CTX     = int(os.environ.get("NUM_CTX", "1536"))
NUM_PREDICT = int(os.environ.get("NUM_PREDICT", "300"))
KEEP_ALIVE  = os.environ.get("KEEP_ALIVE", "10m")
HIST_LIMIT  = int(os.environ.get("HIST_LIMIT", "8"))  # chat history turns to send

# speed friendly
os.environ.setdefault("TOKENIZERS_PARALLELISM", "true")

ensure_dirs(CHROMA_DIR, DATA_DIR)


def _sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8", errors="ignore")).hexdigest()


class RAGService:
    def __init__(self, collection: str = "filings"):
        # -------- Embeddings (batched; no progress bar flag to avoid kwarg clashes) --------
        self.emb = HuggingFaceEmbeddings(
            model_name=EMB_MODEL,
            # Safe across versions of sentence-transformers:
            encode_kwargs={"batch_size": 64, "normalize_embeddings": True},
        )

        # -------- Chroma persistent store --------
        self.client = PersistentClient(path=CHROMA_DIR)
        self.vs = Chroma(
            collection_name=collection,
            client=self.client,
            embedding_function=self.emb,
        )

        # -------- Local LLM (perf knobs from env) --------
        self.llm = ChatOllama(
            model=LLM_MODEL,
            temperature=0.2,
            num_ctx=NUM_CTX,
            num_predict=NUM_PREDICT,
            keep_alive=KEEP_ALIVE,
        )

    # ---------- ingestion ----------
    def _chunk_text(self, text: str, chunk_size: int = 1200, overlap: int = 120) -> List[str]:
        """
        Fast custom splitter: prefer sentence break near the end to reduce mid-sentence cuts.
        """
        text = normalize_text(text)
        chunks, start = [], 0
        n = len(text)
        while start < n:
            end = min(n, start + chunk_size)
            slice_ = text[start:end]

            if end < n:
                # try to snap to the last sentence end within this window
                k = slice_.rfind(". ")
                if k > 400:  # only snap if reasonably far into the window
                    end = start + k + 1
                    slice_ = text[start:end]

            s = slice_.strip()
            if s:
                chunks.append(s)
            start = max(end - overlap, end)
        return chunks

    def _pdf_to_text(self, path: str) -> str:
        """
        Fast path: PyMuPDF; fallback: pdfplumber if almost empty.
        """
        doc = fitz.open(path)
        parts = [p.get_text("text") for p in doc]
        doc.close()
        text = "\n".join(parts)
        if len(text.strip()) < 200:
            with pdfplumber.open(path) as pdf:
                parts = [(page.extract_text() or "") for page in pdf.pages]
            text = "\n".join(parts)
        return text

    def _doc_exists(self, doc_id: str) -> bool:
        """
        Quick existence check inside Chroma collection to skip re-ingest.
        Uses low-level collection get() for speed.
        """
        try:
            res = self.vs._collection.get(where={"doc_id": doc_id}, include=[])
            return bool(res and res.get("ids"))
        except Exception:
            return False

    def ingest_pdf(self, file_path: str, meta: dict) -> dict:
        text = self._pdf_to_text(file_path)
        return self._ingest_text_core(text, meta)

    def ingest_text(self, text: str, meta: dict) -> dict:
        return self._ingest_text_core(text, meta)

    def _ingest_text_core(self, text: str, meta: dict) -> dict:
        doc_id = meta.get("doc_id") or str(uuid.uuid4())
        # if we've already ingested this filing, skip work
        if self._doc_exists(doc_id):
            return {
                "doc_id": doc_id,
                "chunks": 0,
                "financial_lines": [],
                "sections_found": [],
                "skipped": True,
            }

        sections = extract_sections(text)
        fin_lines = summarize_financial_lines(text, max_lines=120)

        docs: List[Document] = []
        for sec, body in sections.items():
            for idx, chunk in enumerate(self._chunk_text(body)):
                docs.append(
                    Document(
                        page_content=chunk,
                        metadata={"doc_id": doc_id, "section": sec, **meta},
                    )
                )

        if docs:
            # Stable IDs prevent exact-duplicate inserts on retries
            ids = [f"{doc_id}-{i}" for i in range(len(docs))]
            self.vs.add_documents(docs, ids=ids)

        return {
            "doc_id": doc_id,
            "chunks": len(docs),
            "financial_lines": fin_lines[:50],
            "sections_found": list(sections.keys())[:20],
            "skipped": False,
        }

    # ---------- retrieval + chat ----------
    def retrieve(self, query: str, k: int = 12) -> List[Document]:
        # Clamp k and prefer MMR for diverse context (often higher quality with same K)
        k = max(2, min(int(k), 12))
        try:
            return self.vs.max_marginal_relevance_search(
                query, k=k, fetch_k=max(2 * k, 10), lambda_mult=0.5
            )
        except Exception:
            return self.vs.similarity_search(query, k=k)

    def answer(self, session_msgs: list[tuple[str, str]], query: str, documents: List[Document]) -> str:
        sys = SystemMessage(
            content=(
                "You are FinRAG, an assistant for SEC filings (10-K/10-Q). "
                "Answer using ONLY the provided context. Cite section names if helpful. "
                "If unsure, say so and suggest where to look."
            )
        )

        # Build compact context
        context_lines = []
        for i, d in enumerate(documents, 1):
            meta = d.metadata
            sec = meta.get("section", "")
            src = f"{meta.get('company','')} {meta.get('form','')} {meta.get('filing_date','')}"
            context_lines.append(f"[{i}] ({sec}) {d.page_content}\n-- Source: {src}")
        context = "\n\n".join(context_lines)

        msgs = [sys]
        # keep only the last N turns for speed
        for role, content in session_msgs[-HIST_LIMIT:]:
            if role == "assistant":
                msgs.append(AIMessage(content=content))
            else:
                msgs.append(HumanMessage(content=content))

        # put the question last and append context
        msgs.append(
            HumanMessage(
                content=f"Question: {query}\n\nContext:\n{context}\nProvide a concise, well-cited answer."
            )
        )

        resp = self.llm.invoke(msgs)
        return str(getattr(resp, "content", resp)).strip()
