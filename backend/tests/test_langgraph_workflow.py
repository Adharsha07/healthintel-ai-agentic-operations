from app.langgraph_workflow import WORKFLOW_NOTICE, run_workflow


def capacity_result():
    return {
        "projected_occupied_beds": 480,
        "total_staffed_capacity": 500,
        "demand_to_capacity_pct": 96.0,
        "projected_shortage": 0,
        "recommendation": "Review capacity assumptions.",
        "advisory_only": True,
    }


def citation(policy_id="POL-CAP-01"):
    return {
        "citation": f"{policy_id} — Capacity escalation",
        "excerpt": "A model-generated estimate is a planning signal.",
        "relevance": 2,
    }


def test_capacity_policy_request_runs_ordered_langgraph_nodes():
    trace = run_workflow(
        "What does the capacity policy say about bed pressure?",
        capacity_result(),
        [citation()],
        workflow_id="wf-test-001",
    )

    assert trace["workflow_id"] == "wf-test-001"
    assert trace["workflow_notice"] == WORKFLOW_NOTICE
    assert trace["advisory_only"] is True
    assert trace["citation_ids_valid"] is True
    assert [step["name"] for step in trace["steps"]] == [
        "Supervisor plan",
        "Analytics / capacity",
        "Policy retrieval",
        "Citation and safety check",
        "Consolidated report",
    ]
    assert all(step["status"] == "completed" for step in trace["steps"])
    assert all(step["agent"] and step["timestamp"] and step["detail"] for step in trace["steps"])
    check_detail = trace["steps"][3]["detail"].lower()
    assert "citation integrity only" in check_detail
    assert "does not verify" in check_detail
    assert "regulatory compliance" in check_detail


def test_non_policy_request_records_policy_step_as_skipped():
    trace = run_workflow(
        "Summarize the current operational outlook.",
        capacity_result(),
        [],
    )

    assert len(trace["workflow_id"]) == 36
    assert trace["steps"][2]["name"] == "Policy retrieval"
    assert trace["steps"][2]["status"] == "skipped"
    assert trace["citation_ids_valid"] is None
    assert "no citations were supplied" in trace["steps"][3]["detail"].lower()
    assert "not checked" in trace["steps"][3]["detail"].lower()


def test_policy_request_without_match_records_completed_attempt():
    trace = run_workflow(
        "Find the policy for a made-up subject.",
        capacity_result(),
        [],
    )

    assert trace["steps"][2]["status"] == "completed"
    assert "no matching" in trace["steps"][2]["detail"].lower()


def test_unknown_citation_is_flagged_for_source_review():
    trace = run_workflow(
        "What does the policy say?",
        capacity_result(),
        [citation("POL-FAKE-99")],
    )

    assert trace["steps"][2]["status"] == "completed"
    assert trace["citation_ids_valid"] is False
    assert "source review" in trace["steps"][3]["detail"].lower()


def test_governance_request_routes_through_policy_retrieval():
    trace = run_workflow(
        "Can the system open beds automatically without approval?",
        capacity_result(),
        [citation("POL-GOV-03")],
    )

    assert "governance" in trace["steps"][0]["detail"].lower()
    assert trace["steps"][2]["status"] == "completed"
    assert "POL-GOV-03" in trace["steps"][2]["detail"]
