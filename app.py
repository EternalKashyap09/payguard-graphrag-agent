"""Optional Streamlit dashboard for exploring synthetic investigations."""

import sqlite3
from pathlib import Path

import pandas as pd
import streamlit as st

from src.agent import DEFAULT_DB, InvestigationAgent
from src.graph_engine import GraphEngine


st.set_page_config(page_title="PayGuard Investigation Lab", layout="wide")
st.title("PayGuard Investigation Lab")
st.caption("Synthetic GraphRAG fraud benchmark. Decisions are demonstrations, not payment guidance.")

database = Path(DEFAULT_DB)
if not database.exists():
    st.error("Benchmark database not found. Run `python data/generate_data.py` first.")
    st.stop()

with sqlite3.connect(str(database)) as connection:
    cases = pd.read_sql_query("SELECT * FROM eval_cases ORDER BY case_id", connection)

left, right = st.columns([1, 2])
with left:
    selected = st.selectbox("Evaluation case", cases["case_id"].tolist())
    mode = st.radio("Agent mode", ["mock", "live"], horizontal=True)
case = cases.loc[cases["case_id"] == selected].iloc[0]
agent = InvestigationAgent(database, mode=mode)
report = agent.investigate(case["transaction_id"])
graph = GraphEngine.from_sqlite(database)

with right:
    st.subheader(f"{case['case_id']} · {case['category'].replace('_', ' ').title()}")
    st.write(case["description"])
    metric1, metric2, metric3 = st.columns(3)
    metric1.metric("Decision", report.decision)
    metric2.metric("Expected", case["expected_decision"])
    metric3.metric("Confidence", f"{report.confidence:.0%}")
    st.write(report.reasoning_summary)

tabs = st.tabs(["Tool trace", "Entity subgraph", "Policy citations"])
with tabs[0]:
    if report.tool_trace:
        st.dataframe(pd.DataFrame(report.tool_trace), use_container_width=True, hide_index=True)
    else:
        st.info("This baseline made no tool calls.")
with tabs[1]:
    st.graphviz_chart(graph.transaction_subgraph_dot(case["transaction_id"]), use_container_width=True)
    if report.graph_evidence:
        for evidence in report.graph_evidence:
            st.write(f"- {evidence}")
with tabs[2]:
    st.write(", ".join(report.cited_policy_ids) if report.cited_policy_ids else "No policy citations returned.")