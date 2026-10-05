"""K-only managed knowledge access; actor and context never come from model args."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path

from enterprise_agent.knowledge_usage import classify_knowledge_use
from enterprise_agent.verification_tools import VerificationToolService

_KNOWLEDGE_TOOLS = {"search_knowledge", "submit_knowledge_draft", "report_knowledge_issue"}
_CONTEXT_FIELDS = {"companies", "report_periods", "task_types", "metrics", "available_on"}
_DRAFT_FIELDS = {"kind", "title", "body", "why_save", "conditions", "exceptions", "steps",
                 "verification_plan", "origin_tasks", "origin_records", "supporting_evidence",
                 "dependencies", "is_synthetic", "metric_scope", "fact"}


class KnowledgeToolService(VerificationToolService):
    def __init__(self, catalog, allowed_doc_ids, store, task_id, session_id, index,
                 claims, retrieval_options=None, knowledge_context=None, knowledge_options=None,
                 execution_mode="live_agent", *, runtime_dir=None, knowledge_db_path=None,
                 knowledge_policy=None, readonly_knowledge=False):
        options = copy.deepcopy(knowledge_options or {})
        if not isinstance(options, dict) or set(options) - {"actor_id"}:
            raise ValueError("Knowledge options accept only a trusted configured actor_id")
        actor_id = options.get("actor_id", "local_student")
        if not isinstance(actor_id, str) or not 1 <= len(actor_id) <= 100:
            raise ValueError("Invalid configured knowledge actor")
        supplied = copy.deepcopy(knowledge_context or {})
        if not isinstance(supplied, dict) or set(supplied) - _CONTEXT_FIELDS:
            raise ValueError("Unexpected trusted knowledge context field")
        retrieval_options = copy.deepcopy(retrieval_options or {})
        dates = [value for value in (supplied.get("available_on"), retrieval_options.get("available_on")) if value]
        if not dates:
            dates = [date.today().isoformat()]
        for value in dates:
            if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
                raise ValueError("Knowledge availability requires an ISO date")
        if dates:
            supplied["available_on"] = retrieval_options["available_on"] = min(dates)
        super().__init__(catalog, allowed_doc_ids, store, task_id, session_id, index,
                         claims, retrieval_options, **({"runtime_dir": runtime_dir} if runtime_dir else {}))
        derived = {"companies": sorted({claim.company for claim in self.claims.values() if claim.company}),
                   "report_periods": sorted({claim.report_period for claim in self.claims.values()
                                             if claim.report_period}),
                   "task_types": ["knowledge_verification"], "metrics": []}
        for name, values in supplied.items():
            if name == "available_on":
                continue
            if (not isinstance(values, list) or len(values) > 30 or len(values) != len(set(values))
                    or any(not isinstance(value, str) or not 1 <= len(value) <= 300 for value in values)):
                raise ValueError("Context fields must be bounded unique string lists")
            derived[name] = values
        self.knowledge_context = {**derived, "doc_ids": list(self.allowed_doc_ids),
                                  **({"available_on": supplied["available_on"]} if dates else {})}
        self.actor_id = actor_id
        self.execution_mode = execution_mode
        from enterprise_agent.knowledge_store import KnowledgeStore
        if type(readonly_knowledge) is not bool:
            raise ValueError("readonly_knowledge must be a trusted boolean")
        if knowledge_db_path is None and runtime_dir is not None:
            knowledge_db_path = Path(runtime_dir) / "knowledge.sqlite3"
        self.knowledge_store = KnowledgeStore(catalog.root, db_path=knowledge_db_path,
                                               policy=knowledge_policy, audit_db_path=store.db_path,
                                               origin_runtime_dir=runtime_dir)
        self.readonly_knowledge = readonly_knowledge
        self.knowledge_reads = []
        self.knowledge_observations = []
        self.knowledge_usage = []
        self._usage_finalized = False

    def _search_knowledge(self, query, limit=5, kinds=None):
        if not isinstance(query, str) or not 1 <= len(query.strip()) <= 500:
            raise ValueError("Knowledge query must contain 1..500 characters")
        if type(limit) is not int or not 1 <= limit <= 10:
            raise ValueError("Knowledge limit must be an integer 1..10")
        if kinds is not None and (not isinstance(kinds, list) or not 1 <= len(kinds) <= 3
                                  or any(kind not in {"fact", "method", "correction"} for kind in kinds)
                                  or len(set(kinds)) != len(kinds)):
            raise ValueError("Unknown or duplicate knowledge kind")
        result = self.knowledge_store.search(query, self.knowledge_context, self.actor_id,
                                              limit=limit, kinds=kinds)
        # Defense in depth, using the same task-scope/permission rule as storage.
        # Exclude one ineligible card without discarding the other legal results.
        safe, excluded = [], list(result.get("excluded", []))
        hidden_count = 0
        for card in result.get("results", []):
            eligibility = self.knowledge_store.eligibility(card, self.knowledge_context, self.actor_id)
            if eligibility["applicable"]:
                safe.append({**card, "applicability": eligibility})
            elif eligibility["disclose_card"]:
                excluded.append({"knowledge_id": card["knowledge_id"], "version": card["version"],
                                 "reasons": eligibility["reasons"]})
            else:
                hidden_count += 1
        return {**result, "results": safe, "excluded": excluded,
                "undisclosed_permission_exclusions": hidden_count}

    def _submit_draft(self, payload):
        if not isinstance(payload, dict) or set(payload) - _DRAFT_FIELDS:
            raise ValueError("Draft contains unexpected or publication/actor fields")
        if len(json.dumps(payload, ensure_ascii=False)) > 24000:
            raise ValueError("Knowledge draft exceeds bounded payload size")
        for field in ("dependencies", "supporting_evidence"):
            if not isinstance(payload.get(field, []), list) or any(not isinstance(item, dict)
                                                                  for item in payload.get(field, [])):
                raise ValueError("Draft sources must be lists of source records")
        if any(identifier != self.task_id for identifier in payload.get("origin_tasks", [])):
            raise ValueError("Model draft cannot claim another task as its origin")
        if any(identifier not in self.saved_records for identifier in payload.get("origin_records", [])):
            raise ValueError("Model draft can reference only this task's actual saved records")
        for dependency in payload.get("dependencies", []):
            if (dependency.get("doc_id") not in self.allowed_doc_ids or dependency.get("source_version") !=
                    self.catalog._documents[dependency["doc_id"]].get("sha256")):
                raise ValueError("Draft dependency is outside task source/version permissions")
        for proposed in payload.get("supporting_evidence", []):
            actual = self.evidence.get(proposed.get("evidence_id"))
            if (not actual or proposed.get("doc_id") != actual.get("doc_id")
                    or actual.get("doc_id") not in self.allowed_doc_ids
                    or proposed.get("source_version") != (actual.get("source_version") or actual.get("sha256"))
                    or (proposed.get("quote") and proposed["quote"] not in actual.get("raw_text", ""))):
                raise ValueError("Draft support must be evidence actually read in this task")
        safe = json.loads(self.store._json(payload))
        safe["origin_tasks"] = [self.task_id]
        safe.setdefault("origin_records", list(self.saved_records))
        origin = {"task_id": self.task_id, "session_id": self.session_id,
                  "mode": self.execution_mode, "variant": "K",
                  "verification_record_ids": list(self.saved_records)}
        card = self.knowledge_store.submit_draft(safe, self.actor_id, origin=origin)
        return {"ok": True, "card": card, "publication_status": "draft_only_human_review_required"}

    def _report_issue(self, knowledge_id, reason):
        if not isinstance(knowledge_id, str) or not 1 <= len(knowledge_id) <= 100:
            raise ValueError("Invalid knowledge identifier")
        if not isinstance(reason, str) or not 1 <= len(reason.strip()) <= 3000:
            raise ValueError("Issue requires a bounded candidate reason")
        read = next((row for row in reversed(self.knowledge_reads)
                     if row["card"]["knowledge_id"] == knowledge_id), None)
        if read is None:
            raise ValueError("Issue must reference knowledge actually read in this task")
        return {"ok": True, "issue": self.knowledge_store.report_issue(
            knowledge_id, self.actor_id, json.loads(self.store._json(
                "Agent候选问题，仍需人工复核：" + reason)), task_id=self.task_id,
            expected_version=read["card"]["version"]),
            "judgment_boundary": "候选反馈不证明原知识错误，不由Agent审核或发布修订"}

    def dispatch(self, name, args):
        if name not in _KNOWLEDGE_TOOLS:
            result = super().dispatch(name, args)
            self.knowledge_observations.append({"name": name, "event_id": result.get("event_id", 0),
                                                "result": copy.deepcopy(result)})
            return result
        try:
            self.index.assert_current()
            if not isinstance(args, dict):
                raise ValueError("Knowledge tool arguments must be an object")
            if self.readonly_knowledge and name != "search_knowledge":
                raise ValueError("Frozen research tasks cannot publish, submit or change knowledge")
            if name == "search_knowledge":
                if set(args) - {"query", "limit", "kinds"} or "query" not in args:
                    raise ValueError("Search cannot accept actor, roles, context or statuses")
                result = self._search_knowledge(**args)
            elif name == "submit_knowledge_draft":
                if set(args) != {"payload"}:
                    raise ValueError("Submit accepts only candidate payload")
                result = self._submit_draft(args["payload"])
            else:
                if set(args) != {"knowledge_id", "reason"}:
                    raise ValueError("Report accepts knowledge_id and candidate reason only")
                result = self._report_issue(**args)
        except (ValueError, TypeError, KeyError, OSError, RuntimeError, PermissionError) as exc:
            result = {"ok": False, "error": {"code": "knowledge_input_or_permission_denied",
                                               "exception_type": type(exc).__name__}}
        event_id = self.store.record_event(self.task_id, self.session_id, "tool", name,
                                            arguments=args, result=result, error=result.get("error"))
        result["event_id"] = event_id
        if name == "search_knowledge" and result.get("ok"):
            read_records = []
            for card in result.get("results", []):
                read = self.knowledge_store.record_read(card["knowledge_id"], card["version"], self.actor_id,
                                                        self.task_id, self.session_id,
                                                        self.knowledge_context, event_id=event_id)
                self.knowledge_reads.append({"card": copy.deepcopy(card), "read": read,
                                             "event_id": event_id})
                read_records.append(read)
                self.store.record_event(self.task_id, self.session_id, "knowledge_read", "record_read", result=read)
            result["read_records"] = read_records
        return result

    def finalize_knowledge_usage(self):
        if self._usage_finalized:
            return self.knowledge_summary()
        for row in self.knowledge_reads:
            observed = classify_knowledge_use(row["card"], self.knowledge_observations,
                                               row["event_id"], self.execution_mode)
            usage = self.knowledge_store.record_usage(row["read"]["read_id"], self.actor_id,
                                                       **observed)
            self.knowledge_usage.append(usage)
            self.store.record_event(self.task_id, self.session_id, "knowledge_usage", "record_usage", result=usage)
        self._usage_finalized = True
        return self.knowledge_summary()

    def knowledge_summary(self):
        return {"context": copy.deepcopy(self.knowledge_context),
                "reads": [{"read_id": row["read"]["read_id"], "knowledge_id": row["card"]["knowledge_id"],
                           "version": row["card"]["version"]} for row in self.knowledge_reads],
                "usage": copy.deepcopy(self.knowledge_usage), "causal_attribution": "not_established",
                "candidate_submission_only": True, "review_and_publication_not_available_to_agent": True}

    def as_langchain_tools(self):
        from langchain_core.tools import tool

        @tool
        def search_knowledge(query: str, limit: int = 5, kinds: list[str] | None = None) -> dict:
            """检索当前权限和适用条件内的已发布知识版本；不返回草稿，也不能改变actor/角色/来源范围/日期。"""
            return self.dispatch("search_knowledge", {"query": query, "limit": limit, "kinds": kinds})

        @tool
        def submit_knowledge_draft(payload: dict) -> dict:
            """提交fact/method/correction候选及来源、条件、例外与复核方案；仅新建草稿，Agent不能审核或发布。"""
            return self.dispatch("submit_knowledge_draft", {"payload": payload})

        @tool
        def report_knowledge_issue(knowledge_id: str, reason: str) -> dict:
            """报告本任务已读取知识可能存在的问题，理由是待人工核查的候选反馈，不证明知识已错或已正式修订。"""
            return self.dispatch("report_knowledge_issue", {"knowledge_id": knowledge_id, "reason": reason})

        added = [search_knowledge] if self.readonly_knowledge else [
            search_knowledge, submit_knowledge_draft, report_knowledge_issue]
        return super().as_langchain_tools() + added
