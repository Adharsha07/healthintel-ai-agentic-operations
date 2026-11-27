"""Local-first API for the HealthIntel AI synthetic operations demo."""

from __future__ import annotations

import json
import os
import re
import sqlite3
import socket
import urllib.error
import urllib.request
from contextlib import asynccontextmanager
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from app.knowledge import load_policy_sections, retrieve_policy
from app.langgraph_workflow import run_workflow


ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.getenv("HEALTHINTEL_DATA_DIR", str(ROOT)))
DB_PATH = Path(os.getenv("HEALTHINTEL_DB_PATH", str(DATA_DIR / "healthintel.db")))

# Illustrative aggregate values only; these are not real hospital records.
SYNTHETIC_BASELINE = {
    "occupied_beds": 425,
    "staffed_beds": 500,
    "admissions_7d": 120,
    "discharges_7d": 65,
    "facility_count": 5,
}
DAILY_ADMISSIONS = [15, 16, 17, 18, 18, 18, 18]
DAILY_DISCHARGES = [8, 9, 9, 9, 10, 10, 10]


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH)
    connection.row_factory = sqlite3.Row
    return connection


def _initialize_db() -> None:
    with _connect() as db:
        db.execute(
            """CREATE TABLE IF NOT EXISTS approvals (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                recommendation TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','approved','rejected')),
                reviewer TEXT,
                updated_at TEXT NOT NULL
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS audit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                approval_id TEXT NOT NULL,
                event TEXT NOT NULL,
                reviewer TEXT,
                occurred_at TEXT NOT NULL,
                FOREIGN KEY(approval_id) REFERENCES approvals(id)
            )"""
        )
        db.execute(
            """CREATE TABLE IF NOT EXISTS workflow_traces (
                id TEXT PRIMARY KEY,
                payload TEXT NOT NULL,
                created_at TEXT NOT NULL
            )"""
        )
        count = db.execute("SELECT COUNT(*) AS n FROM approvals").fetchone()["n"]
        if count == 0:
            seeds = [
                (
                    "APR-001",
                    "Review staffed-bed capacity",
                    "Review whether additional staffed beds can be opened if demand continues to rise.",
                    "pending",
                    None,
                    _utc_now(),
                ),
                (
                    "APR-002",
                    "Coordinate administrative discharge workflow",
                    "Ask operations teams to review administrative discharge delays and handoff timing.",
                    "pending",
                    None,
                    _utc_now(),
                ),
            ]
            db.executemany(
                "INSERT INTO approvals VALUES (?, ?, ?, ?, ?, ?)", seeds
            )
            db.executemany(
                "INSERT INTO audit_log (approval_id,event,reviewer,occurred_at) VALUES (?,?,?,?)",
                [(row[0], "created", "system", row[5]) for row in seeds],
            )


@asynccontextmanager
async def lifespan(_: FastAPI):
    _initialize_db()
    yield


app = FastAPI(
    title="HealthIntel AI API",
    version="0.1.0",
    description=(
        "Synthetic, advisory hospital operations intelligence demo. "
        "Not for clinical decisions or real patient data."
    ),
    lifespan=lifespan,
)
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        item.strip()
        for item in os.getenv("HEALTHINTEL_CORS_ORIGINS", "http://localhost:5173").split(",")
        if item.strip()
    ],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)


class ScenarioRequest(BaseModel):
    admissions: int = Field(ge=0, le=5000)
    discharges: int = Field(ge=0, le=5000)
    staffed_beds: int = Field(default=0, ge=0, le=5000)


class CopilotRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)


class ApprovalRequest(BaseModel):
    decision: Literal["approve", "reject"]
    reviewer: str = Field(min_length=2, max_length=120)


def capacity_result(
    occupied_beds: int,
    admissions: int,
    discharges: int,
    staffed_beds: int,
) -> dict:
    projected = max(0, occupied_beds + admissions - discharges)
    capacity = SYNTHETIC_BASELINE["staffed_beds"] + staffed_beds
    shortage = max(0, projected - capacity)
    pressure = round((projected / capacity) * 100, 1) if capacity else 0.0
    if shortage:
        pressure_label = "shortage risk"
        recommendation = "Escalate the projected capacity gap for authorized operations review."
    elif pressure >= 90:
        pressure_label = "elevated pressure"
        recommendation = (
            "Review staffed-bed availability and administrative discharge coordination."
        )
    else:
        pressure_label = "within modeled capacity"
        recommendation = "Continue monitoring demand and staffed capacity."
    return {
        "projected_occupied_beds": projected,
        "total_staffed_capacity": capacity,
        "demand_to_capacity_pct": pressure,
        "projected_shortage": shortage,
        "pressure_level": pressure_label,
        "recommendation": recommendation,
        "advisory_only": True,
    }


def _forecast() -> list[dict]:
    current_occupancy = SYNTHETIC_BASELINE["occupied_beds"]
    result: list[dict] = []
    for offset, (admissions, discharges) in enumerate(
        zip(DAILY_ADMISSIONS, DAILY_DISCHARGES, strict=True), start=1
    ):
        current_occupancy = max(0, current_occupancy + admissions - discharges)
        pressure = round(
            current_occupancy / SYNTHETIC_BASELINE["staffed_beds"] * 100, 1
        )
        result.append(
            {
                "date": (date.today() + timedelta(days=offset)).isoformat(),
                "expected_admissions": admissions,
                "expected_discharges": discharges,
                "projected_occupied_beds": current_occupancy,
                "utilization_pct": pressure,
                "method": "illustrative synthetic scenario baseline",
            }
        )
    return result


def _approval_rows() -> list[dict]:
    with _connect() as db:
        rows = db.execute(
            "SELECT id,title,recommendation,status,reviewer,updated_at FROM approvals ORDER BY id"
        ).fetchall()
    return [dict(row) for row in rows]


def _audit_rows() -> list[dict]:
    with _connect() as db:
        rows = db.execute(
            "SELECT approval_id,event,reviewer,occurred_at FROM audit_log ORDER BY id DESC LIMIT 20"
        ).fetchall()
    return [dict(row) for row in rows]


def _latest_trace() -> dict | None:
    with _connect() as db:
        row = db.execute(
            "SELECT payload FROM workflow_traces ORDER BY created_at DESC, rowid DESC LIMIT 1"
        ).fetchone()
    return json.loads(row["payload"]) if row else None


def _save_trace(trace: dict) -> None:
    with _connect() as db:
        db.execute(
            "INSERT INTO workflow_traces (id,payload,created_at) VALUES (?,?,?)",
            (trace["workflow_id"], json.dumps(trace), trace["created_at"]),
        )
        db.execute(
            "DELETE FROM workflow_traces WHERE id NOT IN "
            "(SELECT id FROM workflow_traces ORDER BY created_at DESC, rowid DESC LIMIT 50)"
        )


def _agent_statuses(trace: dict | None) -> list[dict]:
    if not trace:
        return [
            {"name": name, "status": "idle", "task": "Waiting for a copilot request."}
            for name in (
                "Operations Supervisor",
                "Capacity Analyst",
                "Policy Retriever",
                "Citation & Safety Check",
                "Reporting Agent",
            )
        ]
    return [
        {
            "name": step["agent"],
            "status": step["status"],
            "task": step["name"],
            "updated_at": step["completed_at"],
        }
        for step in trace["steps"]
    ]


def _local_answer(message: str, result: dict, citations: list[dict]) -> str:
    if _is_governance_question(message):
        return (
            "No. HealthIntel is advisory: it cannot open beds, change operational systems, "
            "or carry out actions. An authorized manager must review and record approval "
            "before any operational change is initiated. "
            "See POL-GOV-03 — Human review and approval."
        )
    if any(token in message.lower() for token in ("forecast", "capacity", "bed", "admission")):
        answer = (
            f"The synthetic 7-day scenario projects {result['projected_occupied_beds']} occupied "
            f"beds against {result['total_staffed_capacity']} staffed beds "
            f"({result['demand_to_capacity_pct']}% modeled utilization). "
            f"{result['recommendation']}"
        )
    else:
        answer = (
            "I can summarize the synthetic operations scenario or retrieve the sample "
            "operations policy. This assistant provides operational information only."
        )
    if citations:
        answer += " Relevant sample policy: " + "; ".join(
            item["citation"] for item in citations
        ) + "."
    return answer


def _is_governance_question(message: str) -> bool:
    normalized = message.lower()
    if re.search(r"\b(automatically|automatic|autonomously|on its own|without approval)\b", normalized):
        return True
    actors = {"system", "healthintel", "ai", "agent", "assistant", "it"}
    actions = {
        "open", "change", "changes", "execute", "executes", "perform", "performs",
        "approve", "approves", "write", "writes", "initiate", "initiates", "act",
    }
    question_forms = {"can", "could", "will", "would", "should", "does", "may"}
    words = set(re.findall(r"[a-z]+", normalized))
    return bool(words & actors and words & actions and words & question_forms)


def _ollama_answer(message: str, context: str) -> str | None:
    """Optional Ollama local inference; all failures safely return to deterministic mode."""
    base_url = os.getenv("OLLAMA_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        return None
    model = os.getenv("OLLAMA_MODEL", "llama3.2:3b")
    payload = {
        "model": model,
        "stream": False,
        "messages": [
            {
                "role": "system",
                "content": (
                    "You are a hospital operations assistant using only synthetic aggregate data. "
                    "Never give clinical advice, identify patients, or claim to perform actions. "
                    "Only offer advisory operational summaries. Cite supplied policy IDs when relevant. "
                    "If evidence is missing, say so. Context: " + context
                ),
            },
            {"role": "user", "content": message},
        ],
    }
    request = urllib.request.Request(
        f"{base_url}/api/chat",
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=4) as response:
            data = json.loads(response.read().decode("utf-8"))
        content = data.get("message", {}).get("content", "").strip()
        return content[:5000] if content else None
    except (urllib.error.URLError, TimeoutError, socket.timeout, OSError, ValueError, KeyError):
        return None


@app.get("/health")
def health() -> dict:
    return {"status": "ok", "data_mode": "synthetic"}


@app.get("/api/policies")
def policies() -> dict:
    sections = load_policy_sections()
    return {
        "data_notice": "Fictional demonstration policy material; not an actual hospital policy.",
        "policies": [
            {
                "citation": section.citation,
                "section_id": section.section_id,
                "title": section.title,
                "body": section.body,
                "category": section.category,
                "source": section.source,
                "tags": list(section.tags),
            }
            for section in sections
        ],
    }


@app.get("/api/overview")
def overview() -> dict:
    forecast = _forecast()
    last = forecast[-1]
    summary = {
        **SYNTHETIC_BASELINE,
        "projected_occupied_beds": last["projected_occupied_beds"],
        "demand_to_capacity_pct": last["utilization_pct"],
        "projected_shortage": max(
            0, last["projected_occupied_beds"] - SYNTHETIC_BASELINE["staffed_beds"]
        ),
        "pressure_level": "elevated pressure"
        if last["utilization_pct"] >= 90
        else "within modeled capacity",
    }
    trace = _latest_trace()
    return {
        "data_notice": "Illustrative synthetic data; not real hospital or patient data.",
        "summary": summary,
        "forecast": forecast,
        "agents": _agent_statuses(trace),
        "trace": trace["steps"] if trace else [],
        "latest_workflow": (
            {
                "workflow_id": trace["workflow_id"],
                "created_at": trace["created_at"],
                "workflow_notice": trace["workflow_notice"],
            }
            if trace
            else None
        ),
        "approvals": _approval_rows(),
        "audit_log": _audit_rows(),
        "alerts": [
            {
                "severity": "watch",
                "title": "Elevated capacity pressure",
                "description": "Review staffed-bed availability and administrative discharge coordination.",
            }
        ],
    }


@app.post("/api/scenarios")
def scenarios(request: ScenarioRequest) -> dict:
    result = capacity_result(
        SYNTHETIC_BASELINE["occupied_beds"],
        request.admissions,
        request.discharges,
        request.staffed_beds,
    )
    return {
        "inputs": request.model_dump(),
        "baseline_occupied_beds": SYNTHETIC_BASELINE["occupied_beds"],
        "result": result,
        "data_notice": "Illustrative scenario calculation using synthetic aggregate values.",
    }


@app.post("/api/copilot")
def copilot(request: CopilotRequest) -> dict:
    result = capacity_result(
        SYNTHETIC_BASELINE["occupied_beds"],
        SYNTHETIC_BASELINE["admissions_7d"],
        SYNTHETIC_BASELINE["discharges_7d"],
        0,
    )
    governance_question = _is_governance_question(request.message)
    citations = retrieve_policy(request.message)
    if governance_question and not any("POL-GOV-03" in item["citation"] for item in citations):
        governance = next(
            iter(
                retrieve_policy(
                    "human approval operational change",
                    limit=1,
                    metadata_filters={"category": "governance"},
                )
            ),
            None,
        )
        if governance:
            citations = [governance, *citations][:2]
    context = json.dumps(
        {
            "scenario": result,
            "policy_evidence": citations,
            "policy_notice": "The included operations policy is fictional demonstration material.",
        }
    )
    answer = None if governance_question else _ollama_answer(request.message, context)
    provider = "ollama" if answer else "deterministic-local"
    if not answer:
        answer = _local_answer(request.message, result, citations)
    trace = run_workflow(request.message, result, citations, provider)
    _save_trace(trace)
    return {
        "answer": answer,
        "citations": citations,
        "provider": provider,
        "advisory_only": True,
        "data_notice": "Synthetic demonstration data only. No clinical decisions or actions are made.",
        "trace": trace["steps"],
        "workflow_id": trace["workflow_id"],
        "workflow_notice": trace["workflow_notice"],
    }


@app.post("/api/approvals/{approval_id}")
def decide_approval(approval_id: str, request: ApprovalRequest) -> dict:
    with _connect() as db:
        existing = db.execute(
            "SELECT id,status FROM approvals WHERE id=?", (approval_id,)
        ).fetchone()
        if existing is None:
            raise HTTPException(status_code=404, detail="Approval item not found")
        if existing["status"] != "pending":
            raise HTTPException(status_code=409, detail="Approval item has already been reviewed")
        status = "approved" if request.decision == "approve" else "rejected"
        timestamp = _utc_now()
        db.execute(
            "UPDATE approvals SET status=?, reviewer=?, updated_at=? WHERE id=?",
            (status, request.reviewer.strip(), timestamp, approval_id),
        )
        db.execute(
            "INSERT INTO audit_log (approval_id,event,reviewer,occurred_at) VALUES (?,?,?,?)",
            (approval_id, status, request.reviewer.strip(), timestamp),
        )
        row = db.execute(
            "SELECT id,title,recommendation,status,reviewer,updated_at FROM approvals WHERE id=?",
            (approval_id,),
        ).fetchone()
    return {"approval": dict(row), "audit_recorded": True, "action_executed": False}

