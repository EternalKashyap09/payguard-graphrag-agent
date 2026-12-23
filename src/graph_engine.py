"""Heterogeneous entity graph and shared-infrastructure risk analysis."""

import json
import sqlite3
from pathlib import Path
from typing import Any, Dict, List, Optional, Set

import networkx as nx


class GraphEngine:
    def __init__(self, graph: nx.Graph):
        self.graph = graph

    @classmethod
    def from_sqlite(cls, db_path: str | Path) -> "GraphEngine":
        graph = nx.Graph()
        with sqlite3.connect(str(db_path)) as connection:
            connection.row_factory = sqlite3.Row
            rows = connection.execute("SELECT * FROM transactions ORDER BY ts, transaction_id").fetchall()
        for row in rows:
            data = dict(row)
            txn_node = f"Transaction:{data['transaction_id']}"
            graph.add_node(txn_node, kind="Transaction", label=data["transaction_id"])
            entities = [
                ("User", data["user_id"]),
                ("Card", data["card_id"]),
                ("Device", data["device_id"]),
                ("IP", data["ip_address"]),
                ("Merchant", data["merchant_id"]),
            ]
            for kind, value in entities:
                node = f"{kind}:{value}"
                attributes: Dict[str, Any] = {"kind": kind, "label": value}
                if kind == "Merchant":
                    attributes["flagged"] = bool(data["flagged_merchant"])
                graph.add_node(node, **attributes)
                graph.add_edge(txn_node, node, relation=f"uses_{kind.lower()}")
        return cls(graph)

    def analyze_transaction(self, transaction_id: str) -> Dict[str, Any]:
        txn_node = f"Transaction:{transaction_id}"
        if txn_node not in self.graph:
            raise ValueError(f"Unknown transaction_id: {transaction_id}")
        linked = list(self.graph.neighbors(txn_node))
        card_node = next(node for node in linked if self.graph.nodes[node]["kind"] == "Card")
        evidence: List[str] = []
        shared_entities: List[Dict[str, Any]] = []
        linked_flagged = [node for node in linked if self.graph.nodes[node].get("flagged")]
        for node in linked:
            kind = self.graph.nodes[node]["kind"]
            if kind not in {"Device", "IP"}:
                continue
            adjacent_cards: Set[str] = set()
            for linked_transaction in self.graph.neighbors(node):
                if self.graph.nodes[linked_transaction]["kind"] != "Transaction":
                    continue
                adjacent_cards.update(
                    neighbor for neighbor in self.graph.neighbors(linked_transaction)
                    if self.graph.nodes[neighbor]["kind"] == "Card"
                )
            if len(adjacent_cards) >= 3:
                shared_entities.append({"kind": kind, "value": self.graph.nodes[node]["label"], "card_count": len(adjacent_cards)})
                evidence.append(
                    f"{kind} {self.graph.nodes[node]['label']} is shared by {len(adjacent_cards)} distinct cards."
                )
        if linked_flagged:
            evidence.append(f"Transaction is connected to flagged merchant {self.graph.nodes[linked_flagged[0]]['label']}.")

        flagged_merchants = [
            node for node, attributes in self.graph.nodes(data=True)
            if attributes.get("kind") == "Merchant" and attributes.get("flagged")
        ]
        path: List[str] = []
        for merchant_node in flagged_merchants:
            if nx.has_path(self.graph, card_node, merchant_node):
                candidate = nx.shortest_path(self.graph, card_node, merchant_node)
                if not path or len(candidate) < len(path):
                    path = candidate
        if path:
            evidence.append("Shortest path to flagged merchant: " + " -> ".join(self.graph.nodes[node]["label"] for node in path) + ".")

        shared_ring = bool(shared_entities and (linked_flagged or path))
        return {
            "risk_score": 0.95 if shared_ring else (0.82 if linked_flagged else (0.55 if shared_entities else 0.0)),
            "shared_ring": shared_ring,
            "shared_entities": shared_entities,
            "linked_entities": [
                {"kind": self.graph.nodes[node]["kind"], "value": self.graph.nodes[node]["label"]}
                for node in linked
            ],
            "shortest_path": [self.graph.nodes[node]["label"] for node in path],
            "evidence": evidence,
        }

    def transaction_subgraph_dot(self, transaction_id: str) -> str:
        txn_node = f"Transaction:{transaction_id}"
        if txn_node not in self.graph:
            return "graph G { label=\"Transaction not found\"; }"
        neighborhood = set(self.graph.neighbors(txn_node)) | {txn_node}
        for entity in list(neighborhood):
            if self.graph.nodes[entity]["kind"] in {"Device", "IP"}:
                for linked_transaction in self.graph.neighbors(entity):
                    neighborhood.add(linked_transaction)
                    neighborhood.update(self.graph.neighbors(linked_transaction))
        subgraph = self.graph.subgraph(neighborhood)
        lines = ["graph G {", "  graph [overlap=false];", "  node [shape=box, style=rounded];"]
        for node, attributes in subgraph.nodes(data=True):
            label = json.dumps(str(attributes["label"]))
            color = "tomato" if attributes.get("flagged") else "lightblue"
            lines.append(f"  {json.dumps(node)} [label={label}, style=filled, fillcolor={json.dumps(color)}];")
        for left, right in subgraph.edges:
            lines.append(f"  {json.dumps(left)} -- {json.dumps(right)};")
        lines.append("}")
        return "\n".join(lines)