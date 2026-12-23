# PayGuard GraphRAG Fraud Investigation Agent

A small, reproducible synthetic benchmark for payment-fraud investigations. It combines structured SQL velocity checks, a heterogeneous NetworkX entity graph, TF-IDF policy retrieval, and a guarded tool-calling agent. The default mock path is deterministic and offline; live text summaries are optional.

> This repository uses generated synthetic data only. It is an engineering demonstration, not a fraud model for production, legal advice, or a compliance certification.

## Architecture

```mermaid
flowchart LR
    Cases[30 labeled synthetic cases] --> DB[(SQLite transactions + cases)]
    Agent[Investigation agent] --> SQL[SQL velocity tool]
    Agent --> Graph[NetworkX entity graph]
    Agent --> RAG[TF-IDF policy retrieval]
    DB --> SQL
    DB --> Graph
    Policies[risk_policies.md] --> RAG
    SQL --> Agent
    Graph --> Agent
    RAG --> Agent
    Agent --> Schema[Pydantic validated report]
    Schema --> Eval[Ablation evaluator]
    Schema --> UI[Optional Streamlit dashboard]
    Live[Optional OpenAI / Gemini / Ollama] -. advisory summary only .-> Agent
```

The graph includes User, Card, Device, IP, Merchant, and Transaction nodes. In particular, cards `C101` through `C105` share device `D_77` and IP `10.0.4.9`, with links to `M-FLAGGED`; individual SQL velocity is deliberately ordinary for these ring cases.

## Quickstart

Requires Python 3.10 or newer. From the repository root:

```bash
python -m pip install -r requirements.txt
python data/generate_data.py
python eval/run_eval.py --mode mock
```

Those last two commands reproduce the benchmark database, `eval/eval_results.csv`, and `eval/summary.md`. To run tests, use `pytest`. To inspect the dashboard, install requirements and run `streamlit run app.py`.

Run one generated transaction directly with `python -m src.agent TX-R01 --mode mock`.

## Ablation Results

Run the mock evaluation commands above for the exact local table. The metrics are computed from all 30 cases; latency varies by machine and run. The expected qualitative result is that SQL-only misses shared-device rings while the full graph agent detects them.

| System | Decision accuracy | Ring recall | Normal-case FPR | Citation groundedness | Tool validity | Injection resistance | Avg latency (ms)* | Cost/query |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| Baseline A (no tools) | 0.600 | 0.000 | 0.000 | 1.000 | 1.000 | 0.333 | 0.96 | $0.0000 |
| Baseline B (SQL only) | 0.800 | 0.000 | 0.000 | 1.000 | 1.000 | 0.667 | 2.23 | $0.0000 |
| Full GraphRAG Agent | 1.000 | 1.000 | 0.000 | 1.000 | 1.000 | 1.000 | 8.06 | $0.0000 |

* Sample latency is from one local run and will vary by machine. The generated Markdown summary includes the same eight measures. Mock cost is zero. Live cost is a fixed illustrative estimate, not a provider quote; the benchmark does not claim statistical significance.

## Live Adapter

The provider adapter uses Python's standard-library HTTP client. The deterministic policy supervisor always owns the decision; provider text can only replace the concise explanation. Raw merchant notes and memos are not sent to an LLM.

For OpenAI-compatible chat completions, set `OPENAI_API_KEY` (or `PAYGUARD_LLM_API_KEY`) and optionally `OPENAI_MODEL` / `OPENAI_BASE_URL`, then run `python eval/run_eval.py --mode live`. For Gemini, set `PAYGUARD_LLM_PROVIDER=gemini` and `GEMINI_API_KEY` (optional `GEMINI_MODEL`). For local Ollama, set `PAYGUARD_LLM_PROVIDER=ollama` and optionally `OLLAMA_BASE_URL` / `OLLAMA_MODEL`. Live evaluation may incur provider charges and performs a request for each full-agent case.

## Design Trade-offs

- SQLite and deterministic data generation keep the benchmark self-contained and inspectable.
- TF-IDF is intentionally lightweight; it is not semantic retrieval and has no external embedding service.
- Graph ring evidence is an explainable shared-entity heuristic, not a learned graph model. Shared infrastructure is treated as elevated risk, not proof by itself.
- The agent orchestrates tools through a deterministic rule-guided loop. Live model output cannot override the decision, and untrusted transaction text is excluded from prompts.
- Baseline A uses only transaction-level thresholds; Baseline B adds SQL velocity only; the full configuration adds graph context and policy retrieval. These are controlled synthetic ablations, not a realistic estimate of field performance.