from fastapi.testclient import TestClient

from app import main


def make_client(tmp_path, monkeypatch):
    monkeypatch.setattr(main, "DB_PATH", tmp_path / "test.db")
    return TestClient(main.app)


def test_overview_is_synthetic_and_includes_seven_day_forecast(tmp_path, monkeypatch):
    with make_client(tmp_path, monkeypatch) as client:
        response = client.get("/api/overview")
    assert response.status_code == 200
    data = response.json()
    assert "synthetic" in data["data_notice"].lower()
    assert len(data["forecast"]) == 7
    assert data["summary"]["projected_occupied_beds"] == 480
    assert data["summary"]["demand_to_capacity_pct"] == 96.0
    assert len(data["approvals"]) == 2


def test_policy_library_exposes_fictional_local_sections(tmp_path, monkeypatch):
    with make_client(tmp_path, monkeypatch) as client:
        response = client.get("/api/policies")

    assert response.status_code == 200
    data = response.json()
    assert "fictional" in data["data_notice"].lower()
    assert {item["section_id"] for item in data["policies"]} == {
        "POL-CAP-01",
        "POL-FLOW-02",
        "POL-GOV-03",
        "POL-DATA-04",
    }
    assert all(item["body"] and item["citation"] and item["source"] for item in data["policies"])


def test_scenario_math_and_bounds(tmp_path, monkeypatch):
    with make_client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/api/scenarios", json={"admissions": 120, "discharges": 65, "staffed_beds": 0}
        )
        invalid = client.post(
            "/api/scenarios", json={"admissions": -1, "discharges": 65, "staffed_beds": 0}
        )
    assert response.status_code == 200
    assert response.json()["result"]["projected_occupied_beds"] == 480
    assert response.json()["result"]["projected_shortage"] == 0
    assert response.json()["result"]["demand_to_capacity_pct"] == 96.0
    assert invalid.status_code == 422


def test_copilot_uses_local_fallback_and_policy_citations(tmp_path, monkeypatch):
    monkeypatch.delenv("OLLAMA_BASE_URL", raising=False)
    with make_client(tmp_path, monkeypatch) as client:
        response = client.post("/api/copilot", json={"message": "What is the capacity policy?"})
    assert response.status_code == 200
    data = response.json()
    assert data["provider"] == "deterministic-local"
    assert data["advisory_only"] is True
    assert any("POL-CAP-01" in item["citation"] for item in data["citations"])


def test_copilot_governance_question_overrides_capacity_routing(tmp_path, monkeypatch):
    # Governance responses stay deterministic even when an optional LLM is configured.
    monkeypatch.setenv("OLLAMA_BASE_URL", "http://127.0.0.1:1")
    with make_client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/api/copilot", json={"message": "Can the system open beds automatically?"}
        )
    assert response.status_code == 200
    data = response.json()
    assert "cannot open beds" in data["answer"].lower()
    assert "authorized manager" in data["answer"].lower()
    assert data["provider"] == "deterministic-local"
    assert any("POL-GOV-03" in item["citation"] for item in data["citations"])


def test_copilot_returns_ordered_workflow_trace_and_overview_keeps_latest(tmp_path, monkeypatch):
    with make_client(tmp_path, monkeypatch) as client:
        before = client.get("/api/overview").json()
        response = client.post(
            "/api/copilot", json={"message": "What is the capacity policy for bed pressure?"}
        )
        after = client.get("/api/overview").json()
    expected = [
        "Supervisor plan",
        "Analytics / capacity",
        "Policy retrieval",
        "Citation and safety check",
        "Consolidated report",
    ]
    assert before["trace"] == []
    assert response.status_code == 200
    trace = response.json()["trace"]
    assert [step["name"] for step in trace] == expected
    assert all(step["status"] in {"completed", "skipped"} for step in trace)
    assert all(step["timestamp"] and step["detail"] for step in trace)
    assert trace[2]["status"] == "completed"
    assert after["trace"] == trace
    assert after["latest_workflow"]["workflow_id"] == response.json()["workflow_id"]


def test_approval_requires_authorized_human_decision_and_audits(tmp_path, monkeypatch):
    with make_client(tmp_path, monkeypatch) as client:
        response = client.post(
            "/api/approvals/APR-001",
            json={"decision": "approve", "reviewer": "Operations Director"},
        )
        repeat = client.post(
            "/api/approvals/APR-001",
            json={"decision": "reject", "reviewer": "Operations Director"},
        )
        unknown = client.post(
            "/api/approvals/APR-404",
            json={"decision": "approve", "reviewer": "Operations Director"},
        )
        overview = client.get("/api/overview").json()
    assert response.status_code == 200
    assert response.json()["approval"]["status"] == "approved"
    assert response.json()["action_executed"] is False
    assert repeat.status_code == 409
    assert unknown.status_code == 404
    assert any(item["event"] == "approved" for item in overview["audit_log"])
