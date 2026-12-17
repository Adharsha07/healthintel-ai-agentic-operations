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

## Architecture and flow

### Architecture diagram

This shows the running parts of the app and how requests and data move between them. Everything runs locally; Ollama is optional and the NHS importer is a separate command.

```mermaid
flowchart TB
    subgraph CLIENT["Browser"]
        UI["React dashboard<br/>frontend/src/App.tsx"]
        PROXY["nginx in Docker, Vite proxy in dev<br/>forwards /api to port 8000"]
    end

    subgraph API["FastAPI backend: backend/app/main.py"]
        E_OV["GET /api/overview<br/>forecast, approvals, audit, latest trace"]
        E_POL["GET /api/policies"]
        E_SC["POST /api/scenarios"]
        E_CP["POST /api/copilot"]
        E_AP["POST /api/approvals/id<br/>decide_approval"]
    end

    subgraph CORE["Core logic"]
        CAP["capacity_result<br/>synthetic 7-day baseline"]
        RET["retrieve_policy<br/>knowledge.py, BM25 plus synonyms"]
        ANS["_ollama_answer or _local_answer<br/>governance questions always local"]
        WF["run_workflow<br/>langgraph_workflow.py, 5 steps"]
    end

    subgraph STORE["Storage"]
        direction LR
        POLF[("sample_hospital_operations_policy.md<br/>4 POL sections")]
        DB[("SQLite healthintel.db<br/>approvals, audit_log, workflow_traces")]
    end

    subgraph OPT["Optional, outside the default path"]
        OLL["Ollama /api/chat<br/>OLLAMA_BASE_URL, 4 second timeout"]
        IMP["scripts/ingest_nhs.py<br/>uses app/nhs_data.py"]
        NHS[("Normalized NHS CSV<br/>kept outside the repo")]
    end

    UI --> PROXY
    PROXY --> E_OV
    PROXY --> E_POL
    PROXY --> E_SC
    PROXY --> E_CP
    PROXY --> E_AP
    E_SC --> CAP
    E_CP --> CAP
    E_CP --> RET
    E_CP --> ANS
    E_CP --> WF
    RET -- "reads" --> POLF
    E_POL -- "reads" --> POLF
    WF -. "citation id check" .-> POLF
    ANS -. "only if configured" .-> OLL
    E_CP -- "saves trace, keeps last 50" --> DB
    E_AP -- "status change and audit row" --> DB
    E_OV -- "reads" --> DB
    IMP -- "manual run" --> NHS
```

The React app only talks to FastAPI through `/api/...` paths; nginx (in Docker Compose) or the Vite dev server forwards them to port 8000. The copilot endpoint does the most work: it computes the synthetic capacity result, retrieves matching policy sections, gets an answer from Ollama or from fixed templates, and then runs the LangGraph workflow; the endpoint saves the returned trace in SQLite, keeping the latest 50, for the Agent activity page. Approvals are a separate path that changes a seeded row once and writes an audit row; nothing is executed. The NHS importer never touches the running app.

### Step-by-step flow

This is one Copilot question, from the chat box to the answer and the saved workflow trace.

```mermaid
flowchart TD
    A(["Start: browser posts a Copilot question to /api/copilot"]) --> C{"API reachable and message 1 to 2000 characters?"}
    C -- "no" --> C2["Browser shows a labelled demo answer<br/>from its local scenario numbers"]
    C2 --> Z2(["End: demo mode"])
    C -- "yes" --> D["capacity_result on the synthetic baseline<br/>425 occupied, 120 admissions, 65 discharges"]
    D --> E["retrieve_policy: top 2 sample policy sections"]
    E --> F{"Governance question?<br/>for example 'can it act on its own'"}
    F -- "yes" --> G["Make sure POL-GOV-03 is cited<br/>fixed answer: advisory only, human approval needed"]
    F -- "no" --> H{"Ollama configured and replies within 4 seconds?"}
    H -- "yes" --> I["Answer from Ollama<br/>provider ollama"]
    H -- "no" --> J["Template answer from _local_answer<br/>provider deterministic-local"]
    G --> K["LangGraph: supervisor_plan, then capacity_analysis"]
    I --> K
    J --> K
    K --> L{"Policy terms, governance wording or any citations?"}
    L -- "yes" --> M["policy_retrieval step"]
    L -- "no" --> N["policy_skipped step"]
    M --> O["citation_safety_check<br/>cited ids and excerpts must resolve"]
    N --> O
    O --> P["report step, then copilot saves the trace<br/>to workflow_traces"]
    P --> Q(["End: answer, citations, provider and trace returned"])
```

The first decision decides whether the backend answers at all: if the API is down, or it rejects an empty or oversized message with a 422, the browser shows a labelled demo answer instead. Questions about the system acting on its own never go to the model and always get the fixed advisory answer with the POL-GOV-03 citation. Any Ollama problem (not configured, error or timeout) falls back to the template answer. Inside the workflow the only branch is whether the policy step runs or is marked skipped; the citation check records whether cited ids resolve but does not change the answer.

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
