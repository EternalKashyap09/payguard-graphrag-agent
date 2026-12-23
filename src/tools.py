"""The three callable investigation tools exposed to the agent."""

import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

from .graph_engine import GraphEngine
from .rag import retrieve_risk_policies as _retrieve_risk_policies


def _transaction(db_path: str | Path, transaction_id: str) -> Dict[str, Any]:
    with sqlite3.connect(str(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        row = connection.execute(
            "SELECT * FROM transactions WHERE transaction_id = ?", (transaction_id,)
        ).fetchone()
    if row is None:
        raise ValueError(f"Unknown transaction_id: {transaction_id}")
    return dict(row)


def query_sql_velocity(db_path: str | Path, transaction_id: str) -> Dict[str, Any]:
    """Query rolling one-hour user/card velocity and chargeback history."""
    transaction = _transaction(db_path, transaction_id)
    timestamp = datetime.fromisoformat(transaction["ts"])
    start = timestamp.timestamp() - 3600
    with sqlite3.connect(str(db_path)) as connection:
        connection.row_factory = sqlite3.Row
        rows = connection.execute(
            """SELECT transaction_id, user_id, card_id, ts, chargeback
               FROM transactions WHERE user_id = ? OR card_id = ?""",
            (transaction["user_id"], transaction["card_id"]),
        ).fetchall()
    window_rows = [
        dict(row) for row in rows
        if start <= datetime.fromisoformat(row["ts"]).timestamp() <= timestamp.timestamp()
    ]
    user_count = sum(row["user_id"] == transaction["user_id"] for row in window_rows)
    card_count = sum(row["card_id"] == transaction["card_id"] for row in window_rows)
    chargeback_count = sum(bool(row["chargeback"]) for row in rows)
    signals: List[str] = []
    if max(user_count, card_count) >= 4:
        signals.append("velocity_4_plus_in_1h")
    if chargeback_count:
        signals.append("chargeback_history")
    return {
        "transaction_id": transaction_id,
        "user_transactions_1h": user_count,
        "card_transactions_1h": card_count,
        "chargeback_count": chargeback_count,
        "signals": signals,
    }


def query_entity_graph(db_path: str | Path, transaction_id: str) -> Dict[str, Any]:
    """Return shared-entity ring signals and graph paths for a transaction."""
    return GraphEngine.from_sqlite(db_path).analyze_transaction(transaction_id)


def retrieve_risk_policies(query: str, top_k: int = 3) -> List[Dict[str, object]]:
    """Retrieve relevant synthetic policy chunks using TF-IDF cosine similarity."""
    return _retrieve_risk_policies(query, top_k)