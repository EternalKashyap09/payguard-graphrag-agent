"""Ablation baselines sharing the production investigation report contract."""

from pathlib import Path

from .agent import InvestigationAgent
from .schemas import InvestigationReport


def run_baseline_a(db_path: str | Path, transaction_id: str) -> InvestigationReport:
    """Baseline A: transaction-only rules, with SQL, graph, and RAG disabled."""
    return InvestigationAgent(db_path, mode="mock").investigate(
        transaction_id, use_sql=False, use_graph=False, use_rag=False
    )


def run_baseline_b(db_path: str | Path, transaction_id: str) -> InvestigationReport:
    """Baseline B: SQL velocity and policy retrieval, with graph disabled."""
    return InvestigationAgent(db_path, mode="mock").investigate(
        transaction_id, use_sql=True, use_graph=False, use_rag=False
    )