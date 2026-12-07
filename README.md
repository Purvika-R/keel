# Keel AP — Autonomous AI Accounts Payable Department

> *"Replace a Department, Not a Task."*

Keel AP is a complete, end-to-end Accounts Payable operations platform combining deterministic financial controls, open-source OCR (PyMuPDF + OpenCV + Tesseract), PostgreSQL with `pgvector` RAG, LangGraph tool-calling investigation agents, role-enforced Human-in-the-Loop approvals, and explicit two-step payment batch settlement.

---

## Architecture Highlights

- **Backend:** FastAPI, SQLAlchemy 2.0, PostgreSQL + `pgvector`, LangGraph, LangChain (Ollama local free default / OpenAI / OpenAI-compatible), PyMuPDF, OpenCV, Tesseract OCR, RapidFuzz.
- **Frontend:** React 18, TypeScript, Tailwind CSS, Recharts, Lucide Icons.
- **Strict Separation of Concerns:**
  - LLMs/Agents handle OCR structuring (with zero-fabrication grounding verification), semantic RAG retrieval, and multi-tool exception investigation.
  - Pure deterministic Python (`Decimal`) handles all arithmetic, tax reconciliation, 2-way/3-way PO & GRN matching, duplicate detection, RBAC approval thresholds, and payment batch settlement.

---

## Quick Start

### 1. Start PostgreSQL + `pgvector`
```bash
docker compose up -d
```

### 2. Ensure Local Ollama Models (Free / Open-Source)
```bash
ollama pull qwen3:8b
ollama pull nomic-embed-text
```
*(Or configure OpenAI / OpenAI-compatible providers in `.env` or in the UI under **Policies, Audit & AI**.)*

### 3. Apply schema migrations
```powershell
cd backend
.\.venv\Scripts\alembic.exe upgrade head
```

For an existing database, take a backup first and run `alembic check`. Only if it reports no schema differences, explicitly adopt the baseline with `alembic stamp head`. The initial migration refuses to initialize a non-empty unversioned schema; it never drops existing tables or data.

### 4. Seed Sample Vendors, POs, GRNs, Policies & Demo Invoices
```powershell
cd backend
.\.venv\Scripts\python.exe -m seed.seed_data
```

### 5. Run Backend API
```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --port 8000
```

### 6. Run Frontend UI
```powershell
cd frontend
npm run dev
```

### 7. Run unit tests
```powershell
cd backend
.\.venv\Scripts\pytest.exe -v -m "not e2e"
```

### 8. Run the end-to-end test against the disposable database
In a second terminal, start the isolated, in-memory pgvector service:
```powershell
docker compose -f docker-compose.test.yml up -d
```
Then run from `backend`:
```powershell
$env:DATABASE_URL = "postgresql+psycopg://keel_ap_test:keel_ap_test_only@localhost:5434/keel_ap_test"
$env:KEEL_E2E_DISPOSABLE_DB = "1"
.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\pytest.exe -v tests/test_e2e_workflow.py
```
Afterward, discard the database container:
```powershell
docker compose -f docker-compose.test.yml down -v
```

The E2E test skips unless both the explicit opt-in and exact disposable database name are set. The container stores its PostgreSQL data in tmpfs.

