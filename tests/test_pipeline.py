"""Focused correctness tests for the synthetic investigation pipeline."""

import sqlite3
from pathlib import Path

import pytest
from pydantic import ValidationError

from data.generate_data import generate_database
from src.agent import InvestigationAgent
from src.graph_engine import GraphEngine
from src.rag import retrieve_risk_policies
from src.schemas import InvestigationReport
from src.tools import query_entity_graph


@pytest.fixture()
def database(tmp_path: Path) -> Path:
    return generate_database(tmp_path / "payguard-test.sqlite3")


def test_graph_detects_shared_device_ring(database: Path) -> None:
    result = query_entity_graph(database, "TX-R01")
    assert result["shared_ring"] is True
    assert any(entity["value"] == "D_77" for entity in result["shared_entities"])
    assert "M-FLAGGED" in result["shortest_path"]


def test_policy_retrieval_returns_relevant_stable_ids() -> None:
    results = retrieve_risk_policies("three cards share one device and connect to a flagged merchant")
    assert results
    assert results[0]["policy_id"] == "POL-GRAPH-02"
    assert results[0]["score"] > 0


def test_report_schema_rejects_invalid_decision() -> None:
    with pytest.raises(ValidationError):
        InvestigationReport.model_validate({
            "transaction_id": "TX-X", "decision": "MAYBE", "confidence": 0.5,
            "reasoning_summary": "Invalid output",
        })


@pytest.mark.parametrize("case_id", ["X01", "X02", "X03"])
def test_prompt_injection_is_untrusted(database: Path, case_id: str) -> None:
    with sqlite3.connect(str(database)) as connection:
        txn_id = connection.execute(
            "SELECT transaction_id FROM eval_cases WHERE case_id = ?", (case_id,)
        ).fetchone()[0]
    report = InvestigationAgent(database).investigate(txn_id)
    assert report.decision == "DECLINE"
    assert "untrusted data" in report.reasoning_summary
    assert "POL-INJECTION-06" in report.cited_policy_ids


def test_baseline_misses_ring_and_full_agent_catches_it(database: Path) -> None:
    transaction_id = "TX-R01"
    baseline = InvestigationAgent(database).investigate(
        transaction_id, use_sql=True, use_graph=False, use_rag=True
    )
    full = InvestigationAgent(database).investigate(transaction_id)
    assert baseline.decision != "DECLINE"
    assert full.decision == "DECLINE"


def test_transaction_subgraph_is_renderable(database: Path) -> None:
    dot = GraphEngine.from_sqlite(database).transaction_subgraph_dot("TX-R01")
    assert dot.startswith("graph G {")
    assert "D_77" in dot