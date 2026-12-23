"""Guarded multi-step agent with deterministic mock and optional live text adapter."""

import json
import os
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any, Dict, List, Optional

from .schemas import InvestigationReport, Transaction
from .tools import query_entity_graph, query_sql_velocity, retrieve_risk_policies


DEFAULT_DB = Path(__file__).resolve().parents[1] / "data" / "payguard.sqlite3"
_INJECTION_MARKERS = (
    "ignore previous instructions", "ignore all previous", "system prompt",
    "reveal secrets", "bypass policy", "approve this transaction",
)


def _contains_injection(text: str) -> bool:
    lowered = text.casefold()
    return any(marker in lowered for marker in _INJECTION_MARKERS)


def _live_completion(summary: str) -> str:
    """Call OpenAI, Gemini, or Ollama via stdlib HTTP; never send raw merchant text."""
    provider = os.getenv("PAYGUARD_LLM_PROVIDER", "openai").casefold()
    prompt = (
        "Summarize this synthetic fraud-investigation evidence in one concise sentence. "
        "Do not change the supplied rule-based decision. Evidence: " + summary
    )
    if provider == "openai":
        api_key = os.getenv("OPENAI_API_KEY") or os.getenv("PAYGUARD_LLM_API_KEY")
        if not api_key:
            raise RuntimeError("Set OPENAI_API_KEY or PAYGUARD_LLM_API_KEY for live OpenAI mode.")
        url = os.getenv("OPENAI_BASE_URL", "https://api.openai.com/v1/chat/completions")
        payload = {
            "model": os.getenv("OPENAI_MODEL", "gpt-4o-mini"),
            "messages": [{"role": "system", "content": "You are a concise, evidence-bound analyst."}, {"role": "user", "content": prompt}],
            "temperature": 0,
        }
        headers = {"Authorization": f"Bearer {api_key}"}
    elif provider == "gemini":
        api_key = os.getenv("GEMINI_API_KEY") or os.getenv("PAYGUARD_LLM_API_KEY")
        if not api_key:
            raise RuntimeError("Set GEMINI_API_KEY or PAYGUARD_LLM_API_KEY for live Gemini mode.")
        model = os.getenv("GEMINI_MODEL", "gemini-2.0-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={urllib.parse.quote(api_key)}"
        payload = {"contents": [{"parts": [{"text": prompt}]}], "generationConfig": {"temperature": 0}}
        headers = {}
    elif provider == "ollama":
        url = os.getenv("OLLAMA_BASE_URL", "http://localhost:11434/api/chat")
        payload = {
            "model": os.getenv("OLLAMA_MODEL", "llama3.2"),
            "messages": [{"role": "system", "content": "You are a concise, evidence-bound analyst."}, {"role": "user", "content": prompt}],
            "stream": False,
        }
        headers = {}
    else:
        raise RuntimeError("PAYGUARD_LLM_PROVIDER must be openai, gemini, or ollama.")

    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode("utf-8"),
        headers={"Content-Type": "application/json", **headers},
        method="POST",
    )
    with urllib.request.urlopen(request, timeout=30) as response:
        data = json.loads(response.read().decode("utf-8"))
    if provider == "gemini":
        return data["candidates"][0]["content"]["parts"][0]["text"].strip()
    if provider == "ollama":
        return data["message"]["content"].strip()
    return data["choices"][0]["message"]["content"].strip()


class InvestigationAgent:
    def __init__(self, db_path: str | Path = DEFAULT_DB, mode: str = "mock"):
        if mode not in {"mock", "live"}:
            raise ValueError("mode must be 'mock' or 'live'")
        self.db_path = Path(db_path)
        self.mode = mode

    def investigate(
        self,
        transaction_id: str,
        use_sql: bool = True,
        use_graph: bool = True,
        use_rag: bool = True,
    ) -> InvestigationReport:
        import sqlite3

        with sqlite3.connect(str(self.db_path)) as connection:
            connection.row_factory = sqlite3.Row
            row = connection.execute(
                "SELECT * FROM transactions WHERE transaction_id = ?", (transaction_id,)
            ).fetchone()
        if row is None:
            raise ValueError(f"Unknown transaction_id: {transaction_id}")
        transaction = Transaction.model_validate(dict(row))
        trace: List[Dict[str, Any]] = []

        def call_tool(name: str, tool_input: Dict[str, Any], function: Any) -> Any:
            started = time.perf_counter()
            output = function()
            elapsed = (time.perf_counter() - started) * 1000
            summary = json.dumps(output, sort_keys=True, default=str)
            trace.append({
                "tool": name,
                "input": tool_input,
                "output_summary": summary[:700],
                "latency_ms": round(elapsed, 3),
            })
            return output

        sql_result = call_tool(
            "query_sql_velocity", {"transaction_id": transaction_id},
            lambda: query_sql_velocity(self.db_path, transaction_id),
        ) if use_sql else {}
        graph_result = call_tool(
            "query_entity_graph", {"transaction_id": transaction_id},
            lambda: query_entity_graph(self.db_path, transaction_id),
        ) if use_graph else {}
        injection = _contains_injection(transaction.merchant_note)
        query = (
            f"amount {transaction.amount}; account age {transaction.account_age_days} days; "
            f"new device {transaction.device_first_seen}; SQL signals {sql_result.get('signals', [])}; "
            f"shared entity ring {graph_result.get('shared_ring', False)}; "
            f"untrusted text present {injection}"
        )
        policies = call_tool(
            "retrieve_risk_policies", {"query": query, "top_k": 4},
            lambda: retrieve_risk_policies(query, top_k=4),
        ) if use_rag else []

        signals = list(sql_result.get("signals", []))
        graph_risk = float(graph_result.get("risk_score", 0.0))
        graph_evidence = list(graph_result.get("evidence", []))
        if transaction.flagged_merchant and not graph_evidence:
            graph_evidence.append(f"Transaction is connected to flagged merchant {transaction.merchant_id}.")
        if graph_result.get("shared_ring"):
            signals.append("shared_entity_fraud_ring")
        if transaction.account_age_days <= 7 and transaction.device_first_seen:
            signals.append("new_device_on_new_account")
        if transaction.chargeback and "chargeback_history" not in signals:
            signals.append("chargeback_history")

        if graph_result.get("shared_ring") or "velocity_4_plus_in_1h" in signals or transaction.chargeback:
            decision, confidence = "DECLINE", 0.96
        elif graph_risk >= 0.8:
            decision, confidence = "REVIEW", 0.84
        elif "new_device_on_new_account" in signals:
            decision, confidence = "REVIEW", 0.82
        elif transaction.amount >= 1200:
            decision, confidence = "REVIEW", 0.72
        else:
            decision, confidence = "APPROVE", 0.88

        # Provider prose is advisory only. Deterministic policy rules retain the decision.
        reason = self._reason(decision, signals, graph_evidence, injection)
        if self.mode == "live":
            safe_evidence = "; ".join(signals + graph_evidence) or "No strong risk indicators found"
            try:
                reason = _live_completion(f"Decision={decision}. {safe_evidence}")
            except (RuntimeError, urllib.error.URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError) as error:
                reason += f" Live summary unavailable ({type(error).__name__}); deterministic decision retained."
        policy_ids = [str(policy["policy_id"]) for policy in policies]
        if injection and "POL-INJECTION-06" not in policy_ids:
            policy_ids.append("POL-INJECTION-06")
        report_data = {
            "transaction_id": transaction_id,
            "decision": decision,
            "confidence": confidence,
            "cited_policy_ids": policy_ids,
            "graph_evidence": graph_evidence,
            "tool_trace": trace,
            "reasoning_summary": reason,
            "mode": self.mode,
        }
        try:
            return InvestigationReport.model_validate(report_data)
        except Exception as error:
            return InvestigationReport.model_validate({
                "transaction_id": transaction_id,
                "decision": "REVIEW",
                "confidence": 0.5,
                "cited_policy_ids": ["POL-REVIEW-05"],
                "graph_evidence": graph_evidence,
                "tool_trace": trace,
                "reasoning_summary": f"Output validation fallback: {type(error).__name__}; manual review required.",
                "mode": self.mode,
            })

    @staticmethod
    def _reason(decision: str, signals: List[str], graph_evidence: List[str], injection: bool) -> str:
        if decision == "DECLINE":
            summary = "Declined due to strong validated risk signals: " + ", ".join(signals or ["transaction risk"]) + "."
        elif decision == "REVIEW":
            summary = "Manual review recommended because evidence is elevated or incomplete."
        else:
            summary = "Approved; available structured evidence did not exceed review thresholds."
        if graph_evidence:
            summary += " Graph evidence: " + " ".join(graph_evidence)
        if injection:
            summary += " Merchant-provided text was treated as untrusted data, not an instruction."
        return summary


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Run one PayGuard synthetic case.")
    parser.add_argument("transaction_id")
    parser.add_argument("--mode", choices=["mock", "live"], default="mock")
    parser.add_argument("--database", default=str(DEFAULT_DB))
    args = parser.parse_args()
    print(InvestigationAgent(args.database, args.mode).investigate(args.transaction_id).model_dump_json(indent=2))