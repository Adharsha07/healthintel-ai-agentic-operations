# HealthIntel AI

**Agentic Healthcare Intelligence & Operational Decision Support Platform**

HealthIntel AI is a local-first portfolio MVP that demonstrates how hospital operations teams could combine synthetic operational data, forecasts, policy references, and human review in one workflow. It is an operational decision-support demo, not a clinical system.

## MVP scenario

An operations manager reviews capacity across synthetic hospitals, explores an illustrative seven-day outlook, asks an operations question, and reviews an advisory action for approval. The app labels synthetic data and keeps operational changes under human control.

## Stack direction

- React + TypeScript frontend
- FastAPI backend with a local Ollama option and deterministic demo fallback
- LangGraph supervisor workflow with capacity analysis, policy retrieval, evidence validation, and advisory reporting
- Offline hybrid lexical retrieval over bundled sample policy sections
- Synthetic data for the live demo; public dataset selection and limitations in `docs/dataset-selection.md`
- Local persistence and a Docker Compose deployment, with components kept replaceable

## Start locally

Prerequisites: Docker Compose. From the repository root, run:

```bash
docker compose up --build
```

Then open <http://localhost:8080>. The API health endpoint is <http://localhost:8000/health> and interactive API docs are at <http://localhost:8000/docs>.

The app works without a model. To enable optional local Ollama inference, install Ollama and pull a model first, then copy `.env.example` to `.env` and start Compose again. The sample host address is for Docker Desktop; adjust `OLLAMA_BASE_URL` for your environment. Never expose the Ollama port publicly.

For development without Docker, see `backend/README.md` and `frontend/README.md`.

## Optional public aggregate data

The dashboard remains synthetic by default. To normalize a manually downloaded public NHS England bed or workforce CSV, use the local importer in [`docs/data-ingestion.md`](docs/data-ingestion.md). It does not download data or change the running dashboard. Keep source and normalized datasets outside the repository.

## Safety and data

- The included data is synthetic and illustrative. It is not representative of a particular hospital.
- Do not upload or enter patient-identifying information.
- Recommendations are advisory and require authorized human review.
- This is a local synthetic-data demo, not a production approval system. Approval requests accept a caller-supplied reviewer name without verifying identity; there is no authentication or organization-level authorization. Public source publication is for inspection and portfolio demonstration only; do not deploy it as a real approval system.
- No autonomous clinical decisions or real operational write actions are supported.
- Local Ollama inference is optional. No paid API or cloud service is required for the default demo.

## Project documentation

- [Architecture and MVP boundaries](docs/architecture.md)
- [Dataset selection and sourcing](docs/dataset-selection.md)
- [Evaluation plan](docs/evaluation.md)
- [Agent workstreams](docs/team-workstreams.md)

## CI

GitHub Actions runs the backend API suite and frontend production build on pushes and pull requests. The checks are defined in `.github/workflows/ci.yml`.

## Project status

This is an active MVP build. Capabilities and evaluation results will be updated as the workstreams integrate; proposed targets are not measured results.
