# Hiring Automation — Agentic AI Workflow

Stateful, Human-in-the-Loop (HITL) multi-agent hiring automation system built with **FastAPI + LangGraph + PostgreSQL (`pgvector`) + Next.js/React**, using free-tier LLMs (**Google Gemini AI Studio** & **Groq**).

## Tech Stack
- **Backend & Agents:** Python 3.11, FastAPI, LangGraph
- **Database (Single DB):** PostgreSQL 16 + `pgvector` (Docker local or free Neon / Supabase)
- **Free LLMs:** Google Gemini (`gemini-2.5-flash`) + Groq (`llama-3.3-70b-versatile`) with automatic fallback
- **Frontend:** Next.js / React *(to be scaffolded in upcoming UI phase)*

## Phase 0 & Phase 1 Setup

1. **Configure environment variables:**
   Copy `.env.example` to `.env` and add your free API keys:
   - Google AI Studio key (`GOOGLE_API_KEY`)
   - Groq key (`GROQ_API_KEY`)
   - Keep default `DATABASE_URL` for local Docker Postgres, or replace with a Neon/Supabase PostgreSQL URL.

2. **Start PostgreSQL + `pgvector` and initialize schema + RAG docs:**
   ```powershell
   docker compose up -d
   cd backend
   .\.venv\Scripts\python.exe scripts\init_db.py
   ```

3. **Run tests & Phase 0 smoke check:**
   ```powershell
   cd backend
   .\.venv\Scripts\python.exe -m pytest
   .\.venv\Scripts\python.exe scripts\smoke_test_phase0.py
   ```

4. **Start FastAPI server:**
   ```powershell
   cd backend
   .\.venv\Scripts\uvicorn.exe app.main:app --reload
   ```
   Open `http://127.0.0.1:8000/health` and `http://127.0.0.1:8000/llm/status`.
