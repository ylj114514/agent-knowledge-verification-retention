"""Label-free, source-bound table verification in the existing Agent graph.

This module validates provenance and deterministic operations, not semantic truth.
Public benchmark labels and evaluator paths are deliberately absent from its API.
"""

from __future__ import annotations

import copy
import hashlib
import json
import math
import re
from collections import Counter
from decimal import Decimal, InvalidOperation, localcontext
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from enterprise_agent.report import ReportValidationError


class BenchmarkReport(BaseModel):
    model_config = ConfigDict(extra="forbid")
    prediction: Literal["entailed", "refuted", "insufficient_evidence"]
    evidence_ids: list[str] = Field(max_length=200)
    explanation: str = Field(min_length=1, max_length=6000)
    calculation_ids: list[str] = Field(default_factory=list, max_length=30)


def validate_benchmark_report(content, service):
    try:
        report = BenchmarkReport.model_validate_json(content).model_dump(mode="json")
    except (ValidationError, ValueError, TypeError) as exc:
        raise ReportValidationError("public_report_schema_invalid") from exc
    if any(eid not in service.evidence for eid in report["evidence_ids"]):
        raise ReportValidationError("public_evidence_not_read_in_task")
    if report["prediction"] != "insufficient_evidence" and not report["evidence_ids"]:
        raise ReportValidationError("public_binary_prediction_needs_read_evidence")
    if any(cid not in service.calculations for cid in report["calculation_ids"]):
        raise ReportValidationError("public_calculation_not_executed_in_task")
    report["sources"] = [copy.deepcopy(service.evidence[eid]) for eid in report["evidence_ids"]]
    report["calculation_records"] = {
        cid: copy.deepcopy(service.calculations[cid]) for cid in report["calculation_ids"]
    }
    report["grounding_boundary"] = "Provenance checked; semantic correctness is evaluator-only"
    return report


def english_tokens(text):
    return re.findall(r"[a-z0-9]+(?:[.'-][a-z0-9]+)*", text.lower())


def _numeric_cell(text):
    """Accept explicit numeric cells, refusing footnotes/mixed units/empty values."""
    if not isinstance(text, str) or len(text) > 80:
        raise ValueError("Expected a bounded original numeric cell")
    clean = text.strip()
    if re.fullmatch(r"[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?", clean):
        clean = clean.replace(",", "")
    elif not re.fullmatch(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)", clean):
        raise ValueError("Cell is not an unambiguous number; inspect original unit/context")
    try:
        number = Decimal(clean)
    except InvalidOperation as exc:
        raise ValueError("Invalid numeric cell") from exc
    if not number.is_finite() or abs(number) > Decimal("1e24"):
        raise ValueError("Numeric cell out of bounds")
    return number


def source_table_evidence(table, row_ids):
    """Exact original table projection shared with provenance validation."""
    headers = table["headers"]
    rows = [table["rows"][i - 1] for i in row_ids]
    return {
        "table_id": table["table_id"], "doc_id": table["table_id"],
        "source_version": table["source_version"], "source_url": table["source_url"],
        "original_csv_sha256": table["original_csv_sha256"], "source_hash_verified": True,
        "caption": table["caption"], "headers": list(headers), "rows": copy.deepcopy(rows),
        "row_ids": list(row_ids), "row_count": len(table["rows"]),
        "original_position": {"csv_header_line": 1, "csv_row_lines": [i + 1 for i in row_ids]},
        "text": table["caption"] + "\n" + " # ".join(headers) + "\n"
                + "\n".join(" # ".join(row) for row in rows),
    }


class BenchmarkToolService:
    def __init__(self, catalog, table_id, store, task_id, session_id, knowledge_delivery=None,
                 frozen_top_k=None, tool_contract="v1"):
        if tool_contract not in {"v1", "v2"}:
            raise ValueError("tool_contract must be v1 or v2")
        self.tool_contract = tool_contract
        self.catalog, self.table_id = catalog, table_id
        self.table = catalog.table(table_id)
        self.store, self.task_id, self.session_id = store, task_id, session_id
        self.allowed_doc_ids = [table_id]
        self.evidence, self.calculations = {}, {}
        self.knowledge_delivery = knowledge_delivery
        if frozen_top_k is not None and (type(frozen_top_k) is not int or not 1 <= frozen_top_k <= 20):
            raise ValueError("Frozen top_k must be 1..20")
        self.frozen_top_k = frozen_top_k
        self.knowledge_context = {
            "doc_ids": [table_id], "task_types": ["tabfact_verification"]
        }
        self.retrieval_configuration = {
            "mode": "bm25", "tokenizer": "english_regex_v1", "k1": 1.5, "b": 0.75,
            "top_k": 5, "chunking": "one_original_row_with_full_headers_and_caption_v1",
            "scope": "official_given_table_full_table_accessible",
        }
        index_input = {**self.retrieval_configuration, "table_id": table_id,
                       "source_version": self.table["source_version"],
                       "original_csv_sha256": self.table["original_csv_sha256"]}
        self.index_version = hashlib.sha256(json.dumps(index_input, sort_keys=True).encode()).hexdigest()
        self.observations = []

    def _eid(self, row_id):
        return f"tabfact:{self.table_id}:{self.table['original_csv_sha256'][:16]}:r{row_id}"

    def _source(self, row_ids):
        return source_table_evidence(self.table, row_ids)

    def _remember(self, row_ids):
        ids = []
        for row_id in row_ids or [0]:
            eid = self._eid(row_id)
            value = self._source([row_id] if row_id else [])
            value["evidence_id"] = eid
            self.evidence[eid] = value
            ids.append(eid)
        return ids

    def _search(self, query, top_k=5):
        if not isinstance(query, str) or not query.strip() or len(query) > 3000:
            raise ValueError("query must be 1..3000 characters")
        if type(top_k) is not int or not 1 <= top_k <= 20:
            raise ValueError("top_k must be 1..20")
        requested_top_k = top_k
        top_k = self.frozen_top_k if self.frozen_top_k is not None else top_k
        # Each searchable row retains all headers and caption. Query terms do not
        # add table facts, and all original rows remain available to read_table.
        documents = [Counter(english_tokens(self._source([i])["text"]))
                     for i in range(1, len(self.table["rows"]) + 1)]
        lengths = [sum(item.values()) for item in documents]
        count = len(documents)
        average = sum(lengths) / count if count else 1
        terms = set(english_tokens(query))
        frequency = {term: sum(term in item for item in documents) for term in terms}
        ranked = []
        for offset, document in enumerate(documents):
            score = 0.0
            for term in terms:
                tf = document[term]
                if tf:
                    inverse = math.log(1 + (count - frequency[term] + 0.5)
                                       / (frequency[term] + 0.5))
                    score += inverse * tf * 2.5 / (tf + 1.5 * (
                        0.25 + 0.75 * lengths[offset] / average))
            if score > 0:
                ranked.append((score, offset + 1))
        ranked.sort(key=lambda item: (-item[0], item[1]))
        results = [{"evidence_id": self._eid(row_id), "score": round(score, 10),
                    "row_id": row_id, "table_id": self.table_id,
                    "headers": self.table["headers"], "row": self.table["rows"][row_id - 1],
                    "caption": self.table["caption"], "source_version": self.table["source_version"]}
                   for score, row_id in ranked[:top_k]]
        return {"ok": True, "query": query, "results": results,
                "requested_top_k": requested_top_k, "effective_top_k": top_k,
                "ranking_is_not_truth": True, "index_version": self.index_version,
                "retrieval_configuration": {**self.retrieval_configuration, "top_k": top_k}}

    def _read_table(self, table_id, start_row=1, max_rows=40):
        if table_id != self.table_id:
            raise ValueError("Table is outside this task's specified evidence")
        if type(start_row) is not int or not 1 <= start_row <= max(1, len(self.table["rows"])):
            raise ValueError("start_row is a valid 1-based original row")
        if type(max_rows) is not int or not 1 <= max_rows <= 80:
            raise ValueError("max_rows must be 1..80; paginate to access the full table")
        end = min(start_row + max_rows - 1, len(self.table["rows"]))
        row_ids = list(range(start_row, end + 1))
        return {"ok": True, **self._source(row_ids),
                "evidence_ids": self._remember(row_ids),
                "total_rows": len(self.table["rows"]),
                "has_more": end < len(self.table["rows"]),
                "next_start_row": end + 1 if end < len(self.table["rows"]) else None}

    def _read_evidence(self, evidence_id):
        prefix = self._eid(0).rsplit(":r", 1)[0] + ":r"
        if not isinstance(evidence_id, str) or not evidence_id.startswith(prefix):
            raise ValueError("Evidence ID is outside this table or source hash")
        suffix = evidence_id[len(prefix):]
        if not suffix.isdecimal() or str(int(suffix)) != suffix:
            raise ValueError("Invalid original row ID")
        row_id = int(suffix)
        if not 0 <= row_id <= len(self.table["rows"]):
            raise ValueError("Original row does not exist")
        ids = self._remember([row_id] if row_id else [])
        return {"ok": True, **copy.deepcopy(self.evidence[evidence_id]), "evidence_ids": ids}

    def _column(self, column):
        headers = self.table["headers"]
        if type(column) is int and 0 <= column < len(headers):
            return column
        if isinstance(column, str) and headers.count(column) == 1:
            return headers.index(column)
        raise ValueError("column is an exact unique header or its zero-based index")

    def _rows(self, row_ids):
        if row_ids is None:
            return list(range(1, len(self.table["rows"]) + 1))
        if not isinstance(row_ids, list) or len(row_ids) > 1000 or any(
                type(i) is not int or not 1 <= i <= len(self.table["rows"]) for i in row_ids):
            raise ValueError("row_ids are bounded 1-based original rows")
        if len(set(row_ids)) != len(row_ids):
            raise ValueError("Repeated row IDs are not allowed")
        return row_ids

    def _filter(self, row_ids, predicates):
        if not isinstance(predicates, list) or len(predicates) > 10:
            raise ValueError("filters is a list of at most ten predicates")
        bindings = []
        selected = list(row_ids)
        for predicate in predicates:
            if not isinstance(predicate, dict) or set(predicate) != {"column", "operator", "value"}:
                raise ValueError("Each filter needs exactly column, operator, value")
            column = self._column(predicate["column"])
            operator, value = predicate["operator"], predicate["value"]
            if not isinstance(value, str) or len(value) > 1000:
                raise ValueError("Filter value must be a bounded string")
            if operator not in {"eq", "ne", "contains", "gt", "ge", "lt", "le"}:
                raise ValueError("Unsupported filter operator")
            bindings.append({"column_index": column, "header": self.table["headers"][column],
                             "operator": operator, "value": value})
            kept = []
            for row_id in selected:
                cell = self.table["rows"][row_id - 1][column]
                if operator in {"eq", "ne", "contains"}:
                    matches = {"eq": cell.casefold() == value.casefold(),
                               "ne": cell.casefold() != value.casefold(),
                               "contains": value.casefold() in cell.casefold()}[operator]
                else:
                    a, b = _numeric_cell(cell), _numeric_cell(value)
                    matches = {"gt": a > b, "ge": a >= b, "lt": a < b, "le": a <= b}[operator]
                if matches:
                    kept.append(row_id)
            selected = kept
        return selected, bindings

    def _filter_groups(self, row_ids, groups):
        if not isinstance(groups, list) or not 1 <= len(groups) <= 10:
            raise ValueError("filter_groups needs one to ten nonempty AND groups")
        group_bindings, matched = [], set()
        for group in groups:
            if not isinstance(group, list) or not group:
                raise ValueError("Each filter group is a nonempty list of predicates")
            selected, bindings = self._filter(row_ids, group)
            matched.update(selected)
            group_bindings.append(bindings)
        # OR unions are deduplicated while retaining the caller's original row order.
        return [row_id for row_id in row_ids if row_id in matched], group_bindings

    def _operate(self, operation, column=None, filters=None, row_ids=None, compare_row_ids=None,
                 filter_groups=None):
        if operation not in {"count", "filter", "sum", "min", "max", "compare"}:
            raise ValueError("Unsupported named table operation")
        candidates = self._rows(row_ids)
        group_bindings = None
        if filter_groups is not None:
            if self.tool_contract != "v2":
                raise ValueError("filter_groups requires tool_contract v2")
            if filters is not None:
                raise ValueError("Use filters (AND) or filter_groups (OR of AND), never both")
            selected, group_bindings = self._filter_groups(candidates, filter_groups)
            bindings = [binding for group in group_bindings for binding in group]
        else:
            selected, bindings = self._filter(candidates, [] if filters is None else filters)
        column_index = self._column(column) if column is not None else None
        if operation in {"sum", "min", "max", "compare"} and column_index is None:
            raise ValueError("This operation needs a source column")
        if operation == "count":
            result = str(len(selected))
        elif operation == "filter":
            result = {"row_ids": selected,
                      "rows": [self.table["rows"][i - 1] for i in selected]}
        elif operation == "compare":
            compared = self._rows(compare_row_ids)
            if len(compared) != 2 or any(i not in selected for i in compared):
                raise ValueError("compare_row_ids needs two original rows within selected rows")
            a, b = [_numeric_cell(self.table["rows"][i - 1][column_index]) for i in compared]
            with localcontext() as context:
                context.prec = 128
                difference = str(a - b)
            result = {"left": str(a), "right": str(b), "relation": "lt" if a < b else "gt" if a > b else "eq",
                      "difference": difference, "row_ids": compared}
        else:
            if not selected:
                raise ValueError("Numeric aggregation needs at least one source row")
            values = [_numeric_cell(self.table["rows"][i - 1][column_index]) for i in selected]
            with localcontext() as context:
                context.prec = 128
                result = str(sum(values, Decimal(0)) if operation == "sum" else
                             min(values) if operation == "min" else max(values))
        dependencies = compared if operation == "compare" else selected
        evidence_ids = self._remember([0, *dependencies] if self.tool_contract == "v2" else selected)
        calculation_input = {
            "source": self.table["original_csv_sha256"], "operation": operation,
            "column": column_index, "selected": selected, "filters": bindings,
            "compare_row_ids": compare_row_ids,
        }
        if self.tool_contract == "v2":
            calculation_input["tool_contract"] = "v2"
            calculation_input["filter_groups"] = group_bindings
        calculation_id = "tablecalc_" + hashlib.sha256(json.dumps(
            calculation_input, sort_keys=True).encode()).hexdigest()[:24]
        value = {"ok": True, "table_id": self.table_id,
                 "source_version": self.table["source_version"], "source_hash_verified": True,
                 "original_csv_sha256": self.table["original_csv_sha256"],
                 "row_count": len(self.table["rows"]),
                 "operation": operation, "column": column_index,
                 "header_binding": {"column_index": column_index,
                                    "header": self.table["headers"][column_index]}
                 if column_index is not None else None,
                 "filter_predicates": bindings, "candidate_row_ids": candidates,
                 "selected_row_ids": selected, "result": result,
                 "evidence_ids": evidence_ids, "calculation_id": calculation_id}
        if self.tool_contract == "v2":
            value.update({"tool_contract": "v2", "dependency_row_ids": dependencies,
                          "filter_logic": "OR_OF_AND" if group_bindings is not None else "AND",
                          "filter_groups": group_bindings})
        self.calculations[calculation_id] = value
        return value

    def dispatch(self, name, args):
        try:
            if not isinstance(args, dict):
                raise ValueError("Tool arguments must be an object")
            if name == "read_table":
                result = self._read_table(**args)
            elif name == "search_evidence":
                result = self._search(**args)
            elif name == "read_evidence":
                result = self._read_evidence(**args)
            elif name == "table_operation":
                if self.tool_contract == "v1" and "filter_groups" in args:
                    raise TypeError("filter_groups is not a v1 table_operation argument")
                result = self._operate(**args)
            elif name == "search_knowledge" and self.knowledge_delivery is not None:
                result = self.knowledge_delivery.search(**args)
            else:
                raise ValueError("Unknown tool")
        except (ValueError, KeyError, TypeError, InvalidOperation) as exc:
            result = {"ok": False, "error": {"code": "invalid_tool_input", "message": str(exc)}}
            if self.tool_contract == "v2" and name == "table_operation":
                result["error"].update({
                    "allowed_operations": ["count", "filter", "sum", "min", "max", "compare"],
                    "recovery_rules": {
                        "column": "Use an exact unique header or a zero-based column index.",
                        "rows": "Use one-based original row IDs.",
                        "filters": "Every predicate in filters must hold (AND).",
                        "filter_groups": "Groups are OR; predicates within each group are AND. Do not also pass filters.",
                        "compare": "Use operation='compare'; compare_row_ids is a parameter, not an operation.",
                        "numbers": "Use unambiguous original numeric cells; inspect units or footnotes instead of guessing.",
                    },
                })
        event_id = self.store.record_event(self.task_id, self.session_id, "tool", name,
                                           arguments=args, result=result,
                                           evidence=result.get("evidence_ids"), error=result.get("error"))
        result["event_id"] = event_id
        self.observations.append({"event_id": event_id, "name": name,
                                  "arguments": copy.deepcopy(args), "result": copy.deepcopy(result)})
        return result

    def knowledge_summary(self):
        return {"context": self.knowledge_context, "reads": [], "causal_attribution": "not_established"}

    def finalize_knowledge_usage(self):
        return self.knowledge_delivery.finalize(self.observations) if self.knowledge_delivery else self.knowledge_summary()

    def as_langchain_tools(self):
        from langchain_core.tools import tool

        @tool
        def search_evidence(query: str, top_k: int = 5) -> dict:
            """BM25 English query over all rows of the specified table, retaining full headers.

            Ranking is not truth. Read evidence IDs before citing; use full table for all/count claims.
            A frozen experiment uses its fixed top-k even if a different value is requested.
            """
            return self.dispatch("search_evidence", {"query": query, "top_k": top_k})

        @tool
        def read_evidence(evidence_id: str) -> dict:
            """Read the original header-bound CSV row identified by a returned evidence ID."""
            return self.dispatch("read_evidence", {"evidence_id": evidence_id})

        @tool
        def read_table(table_id: str, start_row: int = 1, max_rows: int = 40) -> dict:
            """Read original caption, headers and rows with 1-based row IDs and verified hash.

            Up to 80 rows per call. has_more/next_start_row explicitly retain access to the full table.
            """
            return self.dispatch("read_table", {"table_id": table_id, "start_row": start_row, "max_rows": max_rows})

        if self.tool_contract == "v2":
            @tool
            def table_operation(operation: Literal["count", "filter", "sum", "min", "max", "compare"],
                                column: str | int | None = None, filters: list[dict] | None = None,
                                row_ids: list[int] | None = None, compare_row_ids: list[int] | None = None,
                                filter_groups: list[list[dict]] | None = None) -> dict:
                """Run one named deterministic operation on original table cells, never arbitrary code.

                column is an exact unique header or a zero-based index; row_ids are one-based.
                filters predicates are ALL AND: each needs column/operator/value(string).
                For alternatives, filter_groups is OR between nonempty groups and AND within groups.
                Do not pass both filters and filter_groups. Default candidate rows are ALL original rows.
                Text operators eq/ne/contains ignore case; gt/ge/lt/le require unambiguous numbers.
                For numeric comparison use operation='compare' and compare_row_ids=[left,right].
                compare_row_ids is a parameter, never an operation name. No unclear units are guessed.
                Return source positions and header bindings; arithmetic is not semantic truth.
                """
                return self.dispatch("table_operation", {
                    "operation": operation, "column": column, "filters": filters,
                    "row_ids": row_ids, "compare_row_ids": compare_row_ids,
                    "filter_groups": filter_groups,
                })
        else:
            @tool
            def table_operation(operation: str, column: str | int | None = None,
                                filters: list[dict] | None = None, row_ids: list[int] | None = None,
                                compare_row_ids: list[int] | None = None) -> dict:
                """Deterministic count/filter/sum/min/max/compare on original table cells.

                column is exact header or 0-based index. Each filter has column/operator/value(string).
                Operators eq/ne/contains compare text case-insensitively; gt/ge/lt/le require explicit numbers.
                row_ids are 1-based, default ALL rows. compare_row_ids selects two numeric rows.
                Unclear units/footnotes are refused, never guessed. Result is arithmetic, not semantic truth.
                """
                return self.dispatch("table_operation", {"operation": operation, "column": column,
                                                          "filters": filters, "row_ids": row_ids,
                                                          "compare_row_ids": compare_row_ids})

        result = [search_evidence, read_evidence, read_table, table_operation]
        if self.knowledge_delivery is not None:
            @tool
            def search_knowledge(query: str, limit: int = 5, kinds: list[str] | None = None) -> dict:
                """Read published, applicable, permission-checked managed methods; recheck current source."""
                return self.dispatch("search_knowledge", {"query": query, "limit": limit, "kinds": kinds})
            result.append(search_knowledge)
        return result
