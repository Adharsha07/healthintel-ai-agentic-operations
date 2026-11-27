# Architecture and MVP boundaries

## User flow

1. Review synthetic hospital operations in the executive dashboard.
2. Ask a natural-language operational question or adjust scenario assumptions.
3. Inspect the calculation, forecast assumptions, and any cited sample policy.
4. Submit an advisory recommendation for a human approval decision.
5. Retain the decision in an audit history.

## Component boundaries

```text
React UI  ->  FastAPI API  ->  LangGraph supervisor workflow
                                  ->  Capacity analysis / synthetic data
                                  ->  Local policy retrieval and citation checks
                                  ->  Optional Ollama response adapter
                                  ->  Advisory report and workflow trace
                              ->  Approval and audit persistence

An optional offline importer normalizes manually downloaded public NHS England
aggregate CSVs for later analysis. It is separate from the API runtime and does
not replace the synthetic dashboard baseline.
```

The initial release prioritizes a working vertical slice and stable API contracts. Each domain service should remain deterministic and testable when no LLM is configured. The LLM can summarize evidence but must not invent data, bypass the approval flow, or make clinical recommendations.

## Stack guidance

Use the supplied technology comparison as a preference list, not a mandate. The MVP uses FastAPI, React, LangGraph, SQLite for local approval/audit state, and a dependency-free hybrid lexical retriever for bundled policy sections. The workflow is deterministic when no model is configured. Ollama is an optional local response model; no hosted model or cloud deployment is needed for the local demo. DuckDB, local embeddings, and a vector store remain future options if the public data or document corpus grows enough to justify them.

## Public demo boundary

The local Docker Compose experience is the source of truth. A static portfolio frontend can be hosted publicly, but an LLM call must pass through a server-side endpoint; API credentials must never be placed in browser code. Use synthetic data only. Any hosted inference, public backend, or paid/usage-metered service must be an explicit optional deployment with rate limits and cost controls.

## Out of scope

- Clinical diagnosis, triage, or treatment recommendations
- Access to real hospital systems or patient records
- Autonomous staffing, bed-management, billing, or other operational changes
- Claims of regulatory compliance or production readiness
- Unapproved paid APIs or cloud resources
