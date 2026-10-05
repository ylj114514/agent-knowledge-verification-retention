# ADR 0007: Official public tasks and observable knowledge delivery

Status: accepted implementation scope, 2026-10-05. This records the user's detailed instruction and selected budget.

Use the official TabFact repository at a pinned commit for English table claims. Keep full selected tables, original claims and official splits. Use official entail/refute accuracy with failures in the denominator; supplemental evidence/usage diagnostics remain separate. This is a small, table-size-restricted sample, not a full benchmark reproduction. The earlier 42 questions, financial claims, synthetic corrections and rn-v1 remain historical and are not included in public scores.

Extend the existing bounded LangGraph Agent with a trusted public profile rather than replacing A/B/V/K. English row BM25 and generic table tools have a separate version/configuration; the Chinese BGE corpus is unchanged. Memory retrieval reuses the existing reviewed cards, source integrity and permission checks. Program-prefetch is an explicit program action, not autonomous discovery. It supplies auxiliary content at user-message priority, and facts still require the current raw table.

Preserve usage_v1/v2 and add an independent v3 observation schema. Not queried is distinct from queried but absent. Provided content is distinct from method execution. Method execution needs exact current-source, header, row and operation evidence defined by its contract; unresolved semantic application stays pending.

Publish only after a real trusted reviewer decision; developer checks and synthetic program approvals retain their original labels. Public answer labels remove the need to invent an independent annotator for official binary accuracy, but do not validate the meaning of a newly drafted method or the whole enterprise PDF corpus.

Maximum 16 Agent runs / 80 model calls / 400000 tokens across this phase. Shared ledger reserves allowances before each run. Development uses fixed four official validation claims; compare V/K autonomous, then only K delivery strategy changes. Freeze before two untouched official test claims. Monetary cost is unknown unless verified. No remote upload.
