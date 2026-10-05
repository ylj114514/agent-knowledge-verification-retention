# Public benchmark increment (pb-v1)

The user has explicitly authorized the implementation and the following bounded experiment. This specification translates that request; it does not add an approval gate for ordinary reversible engineering work.

## Capability map and order
| Module | Responsibility | Depends on |
|---|---|---|
| public-data | Official pinned TabFact originals, split mapping, evaluator-only labels | existing file/version discipline |
| generic-verification | Generic table evidence/tools in the existing bounded single-Agent graph | public-data |
| knowledge-delivery | Autonomous and program-prefetch, existing review/ACL/source rules, versioned observation statistics | managed knowledge store |
| paired-evaluation | Fixed development comparison, frozen official test subset, strict budget and paired scoring | all preceding |
| classroom-delivery | Existing Streamlit extension, reports, actual PPTX and reproducible demo | paired-evaluation |

## Objective and boundaries
Verify knowledge used by an Agent and study managed, cross-task methods. TabFact is an English table verification scenario, not a replacement enterprise app. Preserve A/B/V/K, rn-v1, QA-v1/v2 and all history. No remote upload. Original benchmark labels never enter model messages, tools or evidence indexes. No invented benchmark tasks. Approval, ACL and source-update engineering checks remain separate from public benchmark ability scores.

## Baseline and versioning
Baseline HEAD af9d7435c74dc5d1f6f1b2603c24ce47b38c7f3e was clean. `artifacts/research_next/pb-v1` captures 687 files, five database snapshots and historical row digests before new edits. New data/config/results use `pb-v1` and exclusive creation; never remove old output to rerun. Models and private connection files are hashed/sanitized, never copied as credentials.

## Interfaces
Public adapter produces `corpus/tables/*.json` containing only original table metadata/headers/rows, public `tasks/{train,dev,test}.jsonl` with sample_id, original statement, table_id and official split, and evaluator-only labels in a separate directory. Official sample identity is source annotation path + table ID + statement offset if upstream supplies no scalar sample ID. Manifest contains commit, source URL, date, SHA256, seed, selection and disjoint-table checks. No company/year placeholders.

Generic verification uses the existing `run_agent` graph with a trusted benchmark profile, genuine evidence IDs, structured final predictions and deterministic named table operations. V and K share public instructions and evidence tools. K adds only managed knowledge access and auxiliary context. Separate English BM25 configuration; old Chinese BGE indexes are unchanged. Full specified TabFact table remains readable. Official metric: binary accuracy (1 entailment, 0 refutation); abstentions and execution failures count incorrect. Custom citation/usage diagnostics are separately named.

Knowledge retrieval reuses published-only status, reader permissions, explicit task conditions and source-version checks. Illustrative training-table dependencies may transfer only under reviewed applicability, without copying training facts into new tasks. Publication needs an actual trusted reviewer decision. Program demonstrations are labelled and cannot impersonate human review.

## Bounded experiment
Maximum 16 real Agent runs, 80 model calls and 400000 tokens, as explicitly selected by the user. Initial plan: fixed four official validation samples V/K autonomous (8 runs), K program-prefetch on the same four (4 runs), then two untouched official test samples V/K frozen selected policy (4 runs). Maximum five calls/run. Each run uses a new session and a database copy from one frozen knowledge snapshot. No test-driven card edits. A failed or unrun task remains in the denominator; unavailable API produces `not_run`, not fabricated predictions. Development labels can diagnose errors; test labels are evaluator-only after freeze. Small samples are exploratory and have no claim of population improvement.

## Statistics and acceptance
New scorer distinguishes not_queried, query_failed, no_applicable_after_query, found_not_provided, provided_no_usage, correct_execution, misused_inapplicable and needs_human_review. Preserve old v1/v2 meanings. Execution requires method-specific source/header/row-selection/operation observations, not arbitrary tool calls. Behavioral alignment does not prove causality. Provide paired transitions, coverage/denominators, failures, time/tokens and unknown monetary price rather than invented cost.

## Commands and checks
Use `.venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --basetemp=<new path> --junitxml=<new output>` and `.venv/Scripts/python.exe -m ruff check src tests app.py scripts`. New tests cover official mapping/label isolation, generic evidence/operations, delivery states/ACL, budget/freeze/scoring. Source and output schemas use bounded inputs and named operations, no eval/exec. New CLI commands and exact reproduction paths will be documented after implementation. PPTX must be rendered and validated; any unperformed live or human check is explicitly reported.
