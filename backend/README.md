# HealthIntel AI API

FastAPI backend for the local-first HealthIntel AI demonstration. It uses synthetic aggregate values only and is not for clinical decision-making.

## Run locally

```bash
cd backend
python -m venv .venv
source .venv/bin/activate
pip install -e '.[dev]'
uvicorn app.main:app --reload --port 8000
```

Open `http://localhost:8000/docs` for the API explorer. SQLite state is stored in `backend/healthintel.db` by default. Set `HEALTHINTEL_DB_PATH` to select an exact file path, or set `HEALTHINTEL_DATA_DIR` to select a directory (the database file will be `healthintel.db` inside it). `HEALTHINTEL_DB_PATH` takes precedence.

## Optional local model

The API uses a deterministic local response by default. To try local Ollama inference, start Ollama and set `OLLAMA_BASE_URL=http://localhost:11434` plus `OLLAMA_MODEL` to an installed model. Requests fall back to deterministic output if Ollama is unavailable. Do not expose a local Ollama port directly to the public internet.

## API contract

- `GET /api/policies` → bundled fictional operations-policy sections with stable citation IDs and a clear demo notice.
- `GET /api/overview` → `data_notice`, `summary`, 7-day `forecast`, current `agents`, latest `trace` (`[]` before the first copilot request), `latest_workflow`, `approvals`, `audit_log`, and `alerts`.
- `POST /api/copilot` → request `{ "message": "..." }`; response has `answer`, `citations`, `provider`, `advisory_only`, `data_notice`, `workflow_id`, `workflow_notice`, and a current `trace` array. The LangGraph workflow coordinates supervisor planning, analytics/capacity, policy retrieval, citation and safety checking, and a consolidated advisory report. When citations are supplied, the check confirms their IDs exist in the bundled fictional policy and excerpts are present; it does not semantically verify every answer claim or establish regulatory compliance. When no citations are supplied, the trace says the citation check was not performed. Each step has `name`, `status` (`completed` or `skipped`), `detail`, `timestamp`, and `agent`.
- `POST /api/scenarios` → request `{ "admissions": 120, "discharges": 65, "staffed_beds": 0 }`; response has `inputs`, `baseline_occupied_beds`, and `result`.
- `POST /api/approvals/{id}` → request `{ "decision": "approve" | "reject", "reviewer": "..." }`; returns approval state and audit confirmation. It never executes an operational action.
- `GET /health` → service status.

## Data and policy

The baseline is illustrative and appears in `app/main.py`. The fictional policy at `policies/sample_hospital_operations_policy.md` demonstrates lexical retrieval and stable citations only; it is not a real policy. Replace it only with appropriately licensed, non-confidential content. Evaluation prompts are in `evaluation/eval_cases.json`.

Workflow traces record software steps over synthetic data. The names are presentation labels, not autonomous clinical agents. Trace history is retained locally in SQLite (latest 50 runs); no operational action is executed. The graph provides workflow orchestration; this MVP does not claim durable checkpointing or autonomous operation.

## Security notes

The default CORS origin is localhost. Set `HEALTHINTEL_CORS_ORIGINS` explicitly for a deployment. This demo does not implement production authentication, organization-level authorization, rate limiting, or HIPAA controls. Do not send PHI or deploy it for real hospital operations.

## Validation status

Run the backend suite from the repository root with `cd backend && python -m pytest -q`. The repository CI workflow also runs the backend suite and frontend production build on pushes and pull requests.
