# Project rules

- Scope: knowledge-base content verification and managed knowledge-retention research. V verifies claims and saves unpublished candidates. Enterprise analysis is a test scenario; preserve A and B (RAG without long-term memory). Continue Python, LangGraph, SQLite and Streamlit with one model-driven agent.
- Never expose evaluation answers, supporting-evidence labels or scoring metadata to tools/model.
- Original public documents remain immutable. Corrections are separate records with provenance.
- Preserve V and quality-feedback candidates as append-only unpublished records. Stage 3 K may import them into separate managed knowledge cards; only trusted reviewer actions through program validation may publish. The Agent cannot approve, change ACLs, replace sources, or load unreviewed cards as confirmed memory.
- A retrieval miss is insufficient evidence, not proof of a false fact. Complex tables and interpretation must retain human-review uncertainty. Matching extracted text does not prove original PDF visual correctness.
- Secrets come only from the configured environment variable; do not commit or log secrets.
- Tool execution accepts named, bounded operations only. Never use eval or exec for calculations.
- Record observable tool calls and final reports, not fabricated private reasoning.
- Model-injected contract tests and offline demonstrations must be labelled, never reported as live-agent results.
- Tests: python -m pytest; lint: python -m ruff check src tests app.py scripts.
- Keep local Git checkpoints. Remote upload requires explicit user authorization. On 2026-10-05 the user authorized saving this project's code and documentation to their GitHub; exclude secrets, original PDFs, local models, indexes and runtime databases.
- Model connection configuration is local-only. Track config/model.example.json, never config/model.json.
- Index only registered corpus documents. Never use evaluation labels to create, chunk or enrich evidence.
- Select retrieval parameters on dev only; freeze before test. Report BM25, BGE and RRF actual metrics without presumed ranking.
