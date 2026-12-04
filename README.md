# MediAudit AI

**Tagline:** Smart Hospital Bill Auditing Before You Pay.

MediAudit AI is a full-stack hospital bill auditing application (using Indian Rupees / INR `₹`) that extracts itemized charges from PDF/image bills, flags potential duplicate charges, unusual pricing variations, excess quantities, and potentially non-covered insurance items, supports manual reviewer decisions, evaluates insurance coverage, generates hospital billing dispute letters, and persists audit history and reports in PostgreSQL via SQLAlchemy 2.0 and Alembic.

---

## Technology Stack

- **Frontend:** React.js with Vite (`localhost:5173`, `/api` proxy to FastAPI)
- **Backend:** Python with FastAPI, Pydantic v2
- **Database & Migrations:** PostgreSQL + SQLAlchemy 2.0 + `psycopg` (v3) + Alembic (with an explicit local SQLite fallback when `DATABASE_URL` is unset in `.env`)
- **PDF & OCR:** PyMuPDF (`fitz`), Tesseract OCR fallback when available, ReportLab for PDF exports

---

## Project Structure

```text
MediAudit_AI/
├── backend/
│   ├── alembic/             # Alembic migration scripts & initial schema (0001_initial_schema)
│   ├── alembic.ini          # Alembic configuration (loads DATABASE_URL from app.database)
│   ├── app/
│   │   ├── data/            # Configurable illustrative pricing, coverage, and insurance rules
│   │   ├── models/          # SQLAlchemy 2.0 ORM models (audit, insurance, dispute)
│   │   ├── routes/          # FastAPI routes (health, bills, audit, insurance, disputes, history, reports)
│   │   ├── schemas/         # Pydantic request/response schemas
│   │   ├── services/        # OCR parsing, auditing, insurance check, dispute generation, history, reports
│   │   ├── config.py        # Environment-driven application settings (.env)
│   │   ├── database.py      # SQLAlchemy 2.0 engine, session factory, and health check helpers
│   │   └── main.py          # FastAPI app factory, startup init_db lifespan, CORS
│   ├── tests/               # Backend unit & integration tests (isolated SQLite test DB)
│   ├── .env.example         # Example backend environment variables (no hardcoded passwords)
│   └── requirements.txt     # Python dependencies
├── frontend/
│   ├── src/
│   │   ├── components/      # Modular React UI pages and shared components
│   │   ├── services/        # Frontend API client modules
│   │   └── App.jsx          # Root UI shell & live backend health check
│   ├── .env.example         # Example frontend environment variables
│   ├── package.json
│   └── vite.config.js       # Vite config with /api proxy to FastAPI
└── README.md
```

---

## PostgreSQL & Alembic Setup

### 1. Provision a PostgreSQL Database and Role

Install PostgreSQL 15+ locally (or use your managed PostgreSQL instance), then create a dedicated database and user in `psql`:

```sql
CREATE USER mediaudit_user WITH PASSWORD 'replace_with_strong_password';
CREATE DATABASE mediaudit_ai OWNER mediaudit_user;
GRANT ALL PRIVILEGES ON DATABASE mediaudit_ai TO mediaudit_user;
```

### 2. Configure `backend/.env`

Copy `backend/.env.example` to `backend/.env` and set `DATABASE_URL` (never commit `.env` or hardcode database passwords in source files):

```ini
DATABASE_URL=postgresql+psycopg://mediaudit_user:replace_with_strong_password@localhost:5432/mediaudit_ai
SQL_ECHO=false
```

> **Note on Local Development Fallback:** If `DATABASE_URL` is not configured in `backend/.env` (or environment variables), the backend falls back to a local SQLite file (`backend/mediaudit_local_fallback.db`) so the UI remains testable, and explicitly reports `storage_mode: "sqlite_fallback"` on `/api/health` and in history/report notices instead of claiming PostgreSQL is connected.

### 3. Install Python Dependencies & Run Alembic Migrations

```powershell
cd backend
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt
Copy-Item .env.example .env
# Edit backend/.env with your PostgreSQL DATABASE_URL, then apply migrations:
.\.venv\Scripts\alembic.exe -c alembic.ini upgrade head
```

Useful Alembic commands:

- Check current migration revision: `.\.venv\Scripts\alembic.exe -c alembic.ini current`
- Create a new migration after model changes: `.\.venv\Scripts\alembic.exe -c alembic.ini revision --autogenerate -m "describe_change"`
- Roll back one revision: `.\.venv\Scripts\alembic.exe -c alembic.ini downgrade -1`

---

## Running Backend, Frontend, and Tests

### Backend API (FastAPI)

```powershell
cd backend
.\.venv\Scripts\uvicorn.exe app.main:app --reload --host 0.0.0.0 --port 8000
```

- API Root: `http://localhost:8000/`
- Health Check (includes `database_status`, `storage_mode`, `database_dialect`): `http://localhost:8000/api/health`
- Interactive Swagger Docs: `http://localhost:8000/docs`

### Frontend (React + Vite)

```powershell
cd frontend
npm install
Copy-Item .env.example .env
npm run dev
```

- Frontend Dev Server: `http://localhost:5173/`
- Vite proxies `/api/*` requests to `http://localhost:8000` (configurable via `VITE_API_BASE_URL` or `VITE_PROXY_TARGET`).

### Running Tests & Checks

Backend tests use an isolated test database configuration (`sqlite+pysqlite:///:memory:` by default, without touching PostgreSQL or local fallback files):

```powershell
cd backend
.\.venv\Scripts\python.exe -m unittest discover -s tests -v
```

Frontend lint and production build:

```powershell
cd frontend
npm run lint
npm run build
```

---

## Implemented Modules (Tasks 1–8)

- **Task 1:** FastAPI + React/Vite foundation and `/api/health` connectivity check.
- **Task 2:** Navy/White/Teal/Light Blue responsive SaaS dashboard shell.
- **Task 3:** Hospital bill upload (PDF/PNG/JPG/JPEG, max 20 MB), PyMuPDF text extraction, Tesseract OCR fallback, and editable extraction review.
- **Task 4:** Bill Auditing Engine in INR (`₹`) for duplicate charges, unusual pricing benchmarks, excess quantities, and potentially non-covered items, plus reviewer decisions.
- **Task 5:** Insurance Coverage Check in INR (`₹`) with network hospital, waiting period, deductible, co-payment, sum insured, and manual reviewer overrides.
- **Task 6:** Dispute Letter Generation, editing, approval, and formatted text/PDF export using only verified audit and coverage data.
- **Task 7:** Audit Reports & Audit History dashboards with summary KPIs, detail drilldown, and PDF/CSV exports.
- **Task 8:** Persistent PostgreSQL schema (`audited_bills`, `audit_findings`, `reviewer_decisions`, `insurance_evaluations`, `dispute_letters`) with SQLAlchemy 2.0, `psycopg`, and Alembic migrations.
