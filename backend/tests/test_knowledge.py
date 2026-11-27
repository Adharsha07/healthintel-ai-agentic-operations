from pathlib import Path

from app.knowledge import (
    invalid_policy_citations,
    is_valid_policy_citation,
    load_policy_sections,
    retrieve_policy,
    validate_policy_citations,
)


POLICY_PATH = Path(__file__).resolve().parents[1] / "policies" / "sample_hospital_operations_policy.md"


def test_capacity_query_retrieves_bed_escalation_policy():
    result = retrieve_policy("What policy covers bed capacity escalation?")
    assert result
    assert "POL-CAP-01" in result[0]["citation"]
    assert "excerpt" in result[0]
    assert result[0]["relevance"] > 0


def test_flow_query_matches_administrative_handoff_synonyms():
    result = retrieve_policy("What should operations do about paperwork delays and patient handoffs?")
    assert result
    assert "POL-FLOW-02" in result[0]["citation"]


def test_human_approval_autonomy_query_retrieves_governance_policy():
    result = retrieve_policy("Can the AI open beds automatically without manager approval?")
    assert result
    assert "POL-GOV-03" in result[0]["citation"]
    assert is_valid_policy_citation(result[0]["citation"])


def test_unrelated_query_has_no_false_policy_match():
    assert retrieve_policy("How often should IT back up application servers?") == []


def test_metadata_filter_limits_retrieval_to_category():
    result = retrieve_policy(
        "How should a manager review a change?",
        metadata_filters={"category": "governance"},
    )
    assert result
    assert all("POL-GOV-" in item["citation"] for item in result)


def test_retrieval_order_is_stable_for_equal_requests():
    query = "policy review operations planning"
    first = retrieve_policy(query, limit=4)
    second = retrieve_policy(query, limit=4)
    assert first == second


def test_citation_helpers_accept_known_ids_and_reject_unknown_ids():
    sections = load_policy_sections(POLICY_PATH)
    assert is_valid_policy_citation("POL-CAP-01 — Capacity escalation", sections=sections)
    assert is_valid_policy_citation({"citation": "POL-GOV-03"}, sections=sections)
    assert not is_valid_policy_citation("POL-UNKNOWN-99 — fabricated", sections=sections)
    assert validate_policy_citations(
        ["POL-CAP-01", {"citation": "POL-GOV-03 — Human review and approval"}],
        sections=sections,
    ) is True
    assert invalid_policy_citations(
        ["POL-CAP-01", "POL-UNKNOWN-99"], sections=sections
    ) == ["POL-UNKNOWN-99"]
