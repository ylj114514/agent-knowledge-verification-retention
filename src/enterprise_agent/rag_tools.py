"""Retrieval tools that retain the selected task scope and observed citations."""

from __future__ import annotations

from datetime import date

from enterprise_agent.tools import ToolService

MODES = {"bm25", "bge", "rrf"}
OPTION_NAMES = {
    "mode", "top_k", "companies", "report_periods", "available_on", "rrf_k", "candidate_k",
}


def _date(value):
    if value is None:
        return None
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("available_on must be an ISO date YYYY-MM-DD")
    return value


def _strings(value, name):
    if value is None:
        return None
    if not isinstance(value, list) or len(value) > 100 or any(
        not isinstance(item, str) or not item.strip() for item in value
    ):
        raise ValueError(f"{name} must be a list of nonempty strings")
    return list(dict.fromkeys(value))


def _intersection(first, second):
    if first is None:
        return second
    if second is None:
        return first
    return [item for item in first if item in second]


def _earliest(first, second):
    if first is None:
        return second
    if second is None:
        return first
    return min(first, second)


class RAGToolService(ToolService):
    """Add search/read, while inherited tools obey the same effective document set.

    A search result is a navigation item. Only an actual read registers evidence
    accepted by the report validator. This object exists for one task only.
    """

    def __init__(self, catalog, allowed_doc_ids, store, task_id, session_id, index,
                 retrieval_options=None):
        options = dict(retrieval_options or {})
        if set(options) - OPTION_NAMES:
            raise ValueError("Unexpected task retrieval option")
        self.index = index
        self.index_version = index.index_version
        self.index_configuration = dict(index.config)
        defaults = self.index_configuration.get("retrieval", self.index_configuration)
        self.mode = options.get("mode", defaults.get("default_mode", defaults.get("mode", "rrf")))
        if self.mode not in MODES:
            raise ValueError("Retrieval mode must be bm25, bge or rrf")
        self.top_k = options.get("top_k", defaults.get("top_k", 5))
        if type(self.top_k) is not int or not 1 <= self.top_k <= 50:
            raise ValueError("top_k must be an integer 1..50")
        self.rrf_k = options.get("rrf_k", defaults.get("rrf_k", 60))
        self.candidate_k = options.get(
            "candidate_k", defaults.get("candidate_k", 20)
        )
        if type(self.rrf_k) is not int or not 1 <= self.rrf_k <= 1000:
            raise ValueError("rrf_k must be an integer 1..1000")
        if type(self.candidate_k) is not int or not self.top_k <= self.candidate_k <= 1000:
            raise ValueError("candidate_k must be at least top_k and at most 1000")
        self.companies = _strings(options.get("companies"), "companies")
        self.report_periods = _strings(options.get("report_periods"), "report_periods")
        self.available_on = _date(options.get("available_on"))
        self.original_allowed_doc_ids = list(allowed_doc_ids)
        effective = self._matching_documents(
            catalog, allowed_doc_ids, self.companies, self.report_periods, self.available_on
        )
        super().__init__(catalog, effective, store, task_id, session_id)
        self.offered_evidence = {}
        self.retrieval_configuration = {
            "mode": self.mode, "top_k": self.top_k, "rrf_k": self.rrf_k,
            "candidate_k": self.candidate_k, "companies": self.companies,
            "report_periods": self.report_periods, "available_on": self.available_on,
            "selected_doc_ids": self.original_allowed_doc_ids,
            "effective_doc_ids": list(self.allowed_doc_ids),
            "index_version": self.index_version, "index_config": self.index_configuration,
        }
        self.store.record_event(
            self.task_id, self.session_id, "configuration", "retrieval_scope",
            result=self.retrieval_configuration,
        )

    @staticmethod
    def _matching_documents(catalog, doc_ids, companies, report_periods, available_on):
        matching = []
        for document in catalog.list_documents(doc_ids):
            if companies is not None and document.get("company") not in companies:
                continue
            if report_periods is not None and str(document.get("report_period")) not in report_periods:
                continue
            if available_on is not None:
                publication_date = document.get("publication_date")
                try:
                    publication_date = _date(publication_date)
                except (ValueError, TypeError):
                    continue
                # Unknown publication dates cannot prove historical availability.
                if publication_date is None or publication_date > available_on:
                    continue
            matching.append(document["doc_id"])
        return matching

    def dispatch(self, name, args):
        if name not in {"search_evidence", "read_evidence"}:
            # A's list, navigation and page reader use the filtered document set.
            return super().dispatch(name, args)
        try:
            if not isinstance(args, dict):
                raise ValueError("Tool arguments must be an object")
            if name == "search_evidence":
                if set(args) - {
                    "query", "mode", "top_k", "doc_ids", "companies", "report_periods",
                    "available_on",
                }:
                    raise ValueError("Unexpected search argument")
                query = args.get("query")
                if not isinstance(query, str) or not 1 <= len(query.strip()) <= 2000:
                    raise ValueError("query must contain 1..2000 characters")
                mode = args.get("mode") or self.mode
                if mode not in MODES:
                    raise ValueError("Retrieval mode must be bm25, bge or rrf")
                top_k = args.get("top_k")
                if top_k is None:
                    top_k = self.top_k
                if type(top_k) is not int or not 1 <= top_k <= self.top_k:
                    raise ValueError("Requested top_k exceeds the task's retrieval limit")
                companies = _intersection(
                    self.companies, _strings(args.get("companies"), "companies")
                )
                periods = _intersection(
                    self.report_periods, _strings(args.get("report_periods"), "report_periods")
                )
                available_on = _earliest(self.available_on, _date(args.get("available_on")))
                requested_docs = _strings(args.get("doc_ids"), "doc_ids")
                documents = _intersection(self.allowed_doc_ids, requested_docs)
                documents = self._matching_documents(
                    self.catalog, documents, companies, periods, available_on
                )
                result = self.index.search(
                    query.strip(), mode=mode, top_k=top_k, doc_ids=documents,
                    companies=companies, report_periods=periods, available_on=available_on,
                    rrf_k=self.rrf_k, candidate_k=self.candidate_k,
                )
                if not isinstance(result, dict) or result.get("ok") is not True:
                    raise ValueError("Index did not return a successful retrieval result")
                if result.get("index_version") != self.index_version:
                    raise ValueError("Index version changed during this task")
                for item in result.get("results", []):
                    if item.get("doc_id") not in documents:
                        raise ValueError("Index returned a document outside retrieval scope")
                for item in result.get("results", []):
                    self.offered_evidence[item["evidence_id"]] = {
                        "doc_id": item["doc_id"], "available_on": available_on,
                    }
                result = {**result, "citation_ready": False,
                          "notice": "检索摘要仅用于定位；调用 read_evidence 后才能引用。"}
            else:
                if set(args) != {"evidence_id"}:
                    raise ValueError("read_evidence requires only evidence_id")
                identifier = args["evidence_id"]
                if not isinstance(identifier, str) or identifier not in self.offered_evidence:
                    raise ValueError("Evidence must first be returned by this task's search")
                offered = self.offered_evidence[identifier]
                result = self.index.read(
                    identifier, doc_ids=self.allowed_doc_ids,
                    available_on=offered["available_on"],
                )
                if not isinstance(result, dict) or result.get("ok") is not True:
                    raise ValueError("Index did not return a successful evidence read")
                if (result.get("index_version") != self.index_version
                        or result.get("doc_id") != offered["doc_id"]
                        or result.get("evidence_id") != identifier):
                    raise ValueError("Evidence ID, source or index version does not match search")
                self._check_document(result["doc_id"])
                self.evidence[identifier] = result
        except (ValueError, TypeError, KeyError, OSError, RuntimeError) as error:
            result = {"ok": False, "error": {
                "code": "invalid_retrieval_input", "message": str(error),
            }}
        result["index_version"] = self.index_version
        event_id = self.store.record_event(
            self.task_id, self.session_id, "tool", name, arguments=args, result=result,
            evidence=result if name == "read_evidence" and result.get("ok") else None,
            error=result.get("error"),
        )
        result["event_id"] = event_id
        return result

    def as_langchain_tools(self):
        from langchain_core.tools import tool

        @tool
        def search_evidence(query: str, mode: str | None = None, top_k: int | None = None,
                            doc_ids: list[str] | None = None,
                            companies: list[str] | None = None,
                            report_periods: list[str] | None = None,
                            available_on: str | None = None) -> dict:
            """在本任务选定资料内检索原文片段。支持bm25/bge/rrf；报告期与公布日期不同。

            companies/report_periods/available_on只能缩小任务范围，不能调宽。
            top_k不能超过任务上限。返回的evidence_id须再read_evidence才能引用。
            """
            return self.dispatch("search_evidence", {
                "query": query, "mode": mode, "top_k": top_k, "doc_ids": doc_ids,
                "companies": companies, "report_periods": report_periods,
                "available_on": available_on,
            })

        @tool
        def read_evidence(evidence_id: str) -> dict:
            """读取本任务检索结果的真实原文，保留公司、报告期、版本、PDF页与行位置。

            表头、单位、列年份不完整时需补充search或读取相邻原文，不根据摘要猜数值。
            """
            return self.dispatch("read_evidence", {"evidence_id": evidence_id})

        return super().as_langchain_tools() + [search_evidence, read_evidence]
