# Hiring Automation — Agentic AI Workflow

Stateful, Human-in-the-Loop (HITL) multi-agent hiring automation system built with **FastAPI + LangGraph + PostgreSQL (`pgvector`) + Next.js/React**, using free-tier LLMs (**Google Gemini AI Studio** & **Groq**).

## Tech Stack
- **Backend & Agents:** Python 3.11, FastAPI, LangGraph
- **Database (Single DB):** PostgreSQL 16 + `pgvector` (Docker local or free Neon / Supabase)
- **Free LLMs:** Google Gemini (`gemini-2.5-flash`) + Groq (`openai/gpt-oss-120b` / `openai/gpt-oss-20b`) with automatic fallback
- **Frontend:** Next.js (JavaScript + Tailwind CSS)

## Setup & Running Locally

1. **Configure environment variables:**
   Copy `.env.example` to `.env` and add your free API keys:
   - Google AI Studio key (`GOOGLE_API_KEY`)
   - Groq key (`GROQ_API_KEY`) and active `GROQ_MODEL`
   - Keep default `DATABASE_URL` for local Docker Postgres, or replace with a Neon/Supabase PostgreSQL URL.

2. **Start PostgreSQL + `pgvector` and initialize schema, RAG docs, and demo users:**
   ```powershell
   docker compose up -d
   cd backend
   .\.venv\Scripts\python.exe scripts\init_db.py
   ```
   *(In `development` mode, `init_db.py` seeds 3 demo accounts with password `DemoPass123!`: `hr@company.local`, `manager@company.local`, `candidate@example.com`.)*

3. **Run backend tests & LLM smoke check:**
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m pytest -v
   .\.venv\Scripts\python.exe scripts\smoke_test_phase0.py
   ```

4. **Start FastAPI backend (Terminal 1):**
   ```powershell
   cd backend
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   ```
   Swagger API docs: `http://127.0.0.1:8000/docs`.

5. **Start Next.js frontend (Terminal 2):**
   ```powershell
   cd frontend
   npm install
   npm run dev
   ```
   Open `http://localhost:3000`.
