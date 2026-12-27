# Secure AI Agent & MCP Reliability Framework

A complete local portfolio application with a FastAPI backend, PostgreSQL persistence, Claude/LangGraph orchestration, three stdio MCP servers, policy enforcement, approval records, audit events, a deterministic security evaluation, and a minimal black-and-white React dashboard.

## Run
1. Copy `.env.example` to `.env`.
2. Set `ANTHROPIC_API_KEY`, a strong `JWT_SECRET`, and optionally `OPENWEATHER_API_KEY` / `GITHUB_TOKEN`.
3. Run `docker compose up --build`.
4. Open http://localhost:5173 and register. The first account becomes admin.
5. API docs: http://localhost:8000/docs

## Local development
Backend: `cd backend && pip install -r requirements.txt && uvicorn app.main:app --reload`
Frontend: `cd frontend && npm install && npm run dev`
Set `DATABASE_URL` to a reachable PostgreSQL instance for local backend development.

## Test
`cd backend && pytest -q`
`python -m app.evaluation.runner`

All external tools are read-only. The evaluation runner measures deterministic local policy checks only; it does not claim adaptive-attack resistance. This is an educational portfolio project, not a production security certification. Review `docs/security-model.md` before exposing it publicly.
