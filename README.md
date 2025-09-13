Gen-Fin-RAG

Ask questions about 10-K / 10-Q filings.
Upload PDFs or fetch from SEC EDGAR, embed the text into a local vector store, and chat with a lightweight local LLM.

Backend: FastAPI (Python) + Chroma + HuggingFace embeddings + Ollama (local LLM)

Frontend: Vite + Vue (ChatGPT-style UI)

0) Prerequisites

Windows tip: avoid OneDrive-synced folders. Use something like C:\dev\gen-fin-rag.

Python 3.11 via uv (recommended)

powershell -ExecutionPolicy Bypass -c "irm https://astral.sh/uv/install.ps1 | iex"
uv python install 3.11


Node.js 20 LTS: https://nodejs.org/en/download

Ollama (local LLM runtime): https://ollama.com/download

After installing:

ollama serve
ollama pull qwen2.5:1.5b-instruct


Low-RAM? Use: ollama pull qwen2.5:0.5b-instruct

1) Backend — install & run

Open a terminal in backend/:

cd backend
uv venv
uv pip install fastapi uvicorn "langchain>=0.3" langchain-ollama langchain-chroma langchain-huggingface `
  sentence-transformers chromadb pydantic python-multipart requests beautifulsoup4 lxml `
  pymupdf pdfplumber


Create backend/.env:

# Required by SEC. Use a real contact string (name or app + contact email).
SEC_USER_AGENT=Gen-Fin-RAG/1.0 (Contact: you@example.com)

# Storage
CHROMA_DIR=./chroma
DATA_DIR=./data

# Models
EMB_MODEL=BAAI/bge-small-en-v1.5
LLM_MODEL=qwen2.5:1.5b-instruct

# Performance knobs (optional)
NUM_CTX=1536
NUM_PREDICT=300
KEEP_ALIVE=10m


Run the API:

uv run -- python -m uvicorn main:APP --host 0.0.0.0 --port 8000 --reload


Health check: open http://localhost:8000/health
 → {"ok": true}

2) Frontend — install & run

Open a second terminal in frontend/:

cd frontend
npm install
npm run dev


Open the app at http://localhost:5173

3) How to use

Ingest from SEC: enter a ticker (e.g., AAPL) and choose 10-K or 10-Q, then Fetch + Ingest.

Upload PDF: select a filing PDF and Upload + Ingest.

Chat: type a question and press Enter (Shift+Enter = new line).

The number next to Ask is Top-K (how many chunks to retrieve). Lower = faster.

4) Common issues (quick fixes)

CORS blocked

Backend must be running.

main.py already allows http://localhost:5173.

SEC 403

You must set a legit SEC_USER_AGENT in backend/.env and restart the backend (e.g., Gen-Fin-RAG/1.0 (Contact: you@example.com)).

Ollama “requires more system memory”

Pull a smaller model and update .env:

ollama pull qwen2.5:0.5b-instruct
LLM_MODEL=qwen2.5:0.5b-instruct
NUM_CTX=1024
NUM_PREDICT=200


Restart the backend.

uvicorn app:APP fails

Use main:APP (file is main.py):

uv run -- python -m uvicorn main:APP --host 0.0.0.0 --port 8000 --reload


npm EPERM / OneDrive issues

Move the project outside OneDrive (e.g., C:\dev\gen-fin-rag).

If needed:

attrib -r /s /d .
rmdir -Recurse -Force node_modules
npm cache clean --force
npm install

5) Reset or re-index

Stop the backend, then:

rmdir -Recurse -Force backend\chroma
rmdir -Recurse -Force backend\data


Restart the backend and re-ingest.

6) Config reference (backend/.env)
Key	                    Purpose	                                                    Example
SEC_USER_AGENT	        Required by SEC (app identity + contact email)	            Gen-Fin-RAG/1.0 (Contact: you@example.com)
CHROMA_DIR	            On-disk vector DB path	                                    ./chroma
DATA_DIR	              Downloads / uploads cache	                                  ./data
EMB_MODEL	              Embedding model (HuggingFace)	                              BAAI/bge-small-en-v1.5
LLM_MODEL	              Ollama model tag	                                          qwen2.5:1.5b-instruct
NUM_CTX	LLM             context tokens	                                            1536
NUM_PREDICT	            Max new tokens	                                            300
KEEP_ALIVE	            Ollama keepalive	                                          10m
