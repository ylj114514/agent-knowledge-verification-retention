# Project rules

- Scope: preserve A (phase-one basic Agent) and add B (RAG Agent without long-term memory). Python, LangGraph, SQLite and Streamlit; one model-driven agent.
- Never expose evaluation answers, supporting-evidence labels or scoring metadata to tools/model.
- Original public documents remain immutable. Corrections are separate records with provenance.
- Secrets come only from the configured environment variable; do not commit or log secrets.
- Tool execution accepts named, bounded operations only. Never use eval or exec for calculations.
- Record observable tool calls and final reports, not fabricated private reasoning.
- Model-injected contract tests and offline demonstrations must be labelled, never reported as live-agent results.
- Tests: python -m pytest; lint: python -m ruff check src tests app.py scripts.
- Keep local Git checkpoints. No remote upload is authorized for this phase.
- Model connection configuration is local-only. Track config/model.example.json, never config/model.json.
- Index only registered corpus documents. Never use evaluation labels to create, chunk or enrich evidence.
- Select retrieval parameters on dev only; freeze before test. Report BM25, BGE and RRF actual metrics without presumed ranking.
