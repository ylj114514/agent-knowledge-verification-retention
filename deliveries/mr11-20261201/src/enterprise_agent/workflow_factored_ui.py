"""Read-only source-checked replay; no model, database or publication actions."""
from __future__ import annotations

import copy
import json
import math
import re
from pathlib import Path

import streamlit as st

from enterprise_agent import workflow_reference_ui as reference
from enterprise_agent import workflow_rule_ui as old
from enterprise_agent.workflow_revision_ui import _stage
from enterprise_agent.workflow_source_adapter import RegisteredWorkflowSource

PUBLIC = Path("artifacts/memory_research/mr-v11/20261201-factored-check-v1/formation.public.json")
REGISTRATION = Path("artifacts/memory_research/mr-v9/longmemeval-v2-20261106/ingestion/acquisition.public.json")
SOURCE_ROOT = Path("runtime/memory_research/mr-v9/longmemeval-v2-20261106/ingestion/reader/trajectories")
SOURCE_VERSION = "f152293e235517d504809563c833d7190b8c713b"
SOURCE_HASH = "363cec9a8e87aa8d9101ce4e600aadbf7031d674056ebe4f969e8424abc5f3c6"
GROUPS = ("DRAFT", "BLIND")
MAX_BYTES = 4 * 1024 * 1024
TOP = old._TOP_FIELDS | {"seeds_planned", "original_unknowns", "shared_plans_planned",
    "qa_requests_planned", "primary_requests_planned", "shared_plans", "complete_agent_runs", "validation_summary"}
ROW = old._RECORD_FIELDS | {"seed_id", "group", "repeat", "plan", "qa", "revision",
    "final_request_id", "protected_fields"}


def _read_json(root, relative, *, missing=False):
    """Only callers' fixed paths; links, escapes, oversized and duplicate JSON fail."""
    root = Path(root).absolute()
    current = root
    paths = [root, *root.parents]
    for part in relative.parts:
        current /= part
        paths.append(current)
    if any(p.is_symlink() or getattr(p, "is_junction", lambda: False)() for p in paths):
        raise ValueError("Linked archive or source")
    if not current.resolve().is_relative_to(root.resolve()):
        raise ValueError("Archive escapes workspace")
    if missing and not current.exists():
        return None
    if not current.is_file() or current.stat().st_size > MAX_BYTES:
        raise ValueError("Unbounded archive or source")
    with current.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Unbounded archive")
    def invalid_constant(value):
        raise ValueError("Non-finite JSON")
    return json.loads(raw.decode("utf-8"), object_pairs_hook=old._unique_object,
                      parse_constant=invalid_constant)


def _answer(answer, qa, source_id):
    old._object(answer, {"index", "question", "answer", "refs", "evidence",
                         "semantic_status", "publication_authorized"})
    if (answer["index"] != qa["index"] or answer["question"] != qa["question"]
            or answer["semantic_status"] != "pending" or answer["publication_authorized"] is not False
            or qa["stage"]["status"] != "completed"
            or qa["stage"]["validation_status"] != "source_bound_semantics_pending"):
        raise ValueError("Answer does not belong to the source-bound question")
    old._text(answer["answer"])
    refs, evidence = answer["refs"], answer["evidence"]
    if (not isinstance(refs, list) or not isinstance(evidence, list) or len(refs) != len(evidence)
            or len(refs) > 6 or any(not isinstance(x, str) or not x for x in refs)
            or len(refs) != len(set(refs))):
        raise ValueError("Invalid answer references")
    for quote in evidence:
        old._clause({"text": answer["answer"], "evidence": [quote], "semantic_status": "pending"}, source_id)


def _validate(value):
    old._object(value, TOP)
    expected = {"schema_version": "workflow-factored-check-public-v1", "slots_planned": 20,
                "seeds_planned": 5, "original_unknowns": 35, "shared_plans_planned": 5,
                "qa_requests_planned": 140, "primary_requests_planned": 165,
                "complete_agent_runs": 0, "published_cards": 0}
    if (any(value[k] != v or type(value[k]) is not type(v) for k, v in expected.items())
            or value["status"] not in {"partial", "completed"}
            or value["official_task_accuracy"] is not None):
        raise ValueError("Incorrect formation study boundary")
    for key in ("actual_model_requests", "known_tokens", "unknown_usage_requests"):
        old._count(value[key])
    if value["unknown_usage_requests"] > value["actual_model_requests"]:
        raise ValueError("Invalid usage coverage")
    cost = value["estimated_known_cost_cny"]
    if cost is not None and (type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0):
        raise ValueError("Invalid known cost")
    validation = value["validation_summary"]
    old._object(validation, {"fixed_final_slots", "final_source_bound", "final_structure_or_binding_rejected",
        "final_request_failed", "final_missing_or_prerequisite_blocked", "plan_structure_rejected",
        "answer_structure_or_binding_rejected", "completed_is_not_correct"})
    if validation["completed_is_not_correct"] is not True or validation["fixed_final_slots"] != 20:
        raise ValueError("Invalid completion boundary")
    for name, count in validation.items():
        if name != "completed_is_not_correct":
            old._count(count)
    plans = value["shared_plans"]
    if not isinstance(plans, list) or len(plans) > 5:
        raise ValueError("Invalid shared plans")
    indexed = {}
    for shared in plans:
        old._object(shared, {"seed_id", "source_id", "plan", "candidate"})
        old._text(shared["seed_id"])
        if shared["seed_id"] in indexed or shared["source_id"] not in reference.SOURCES:
            raise ValueError("Invalid shared source or repeated seed")
        _stage(shared["plan"])
        if shared["plan"]["request_id"] not in (None, "plan-" + shared["seed_id"]):
            raise ValueError("Wrong planning request")
        questions = shared["candidate"]
        if questions is not None:
            if (shared["plan"]["status"] != "completed"
                    or shared["plan"]["validation_status"] != "structure_valid_semantics_pending"
                    or not isinstance(questions, list) or not 1 <= len(questions) <= 8):
                raise ValueError("Invalid plan boundary")
            for index, question in enumerate(questions):
                old._object(question, {"index", "question"})
                if type(question["index"]) is not int or question["index"] != index:
                    raise ValueError("Question indexes differ from original item order")
                old._text(question["question"])
        indexed[shared["seed_id"]] = shared
    rows, seen = value["records"], set()
    if not isinstance(rows, list) or len(rows) > 20:
        raise ValueError("Invalid slots")
    for row in rows:
        old._object(row, ROW)
        shared = indexed.get(row["seed_id"])
        if (shared is None or row["source_id"] != shared["source_id"] or row["plan"] != shared["plan"]
                or row["group"] not in GROUPS or type(row["repeat"]) is not int or row["repeat"] not in (1, 2)
                or row["slot_id"] != f"{row['seed_id']}-r{row['repeat']}-{row['group']}" or row["slot_id"] in seen):
            raise ValueError("Invalid slot identity or changed common plan")
        seen.add(row["slot_id"])
        _stage(row["revision"])
        if (row["request_id"] != row["final_request_id"] or row["request_id"] != row["revision"]["request_id"]
                or row["request_id"] not in (None, row["slot_id"] + "-patch")):
            raise ValueError("Wrong final request")
        qa = row["qa"]
        if not isinstance(qa, list) or not 1 <= len(qa) <= 8:
            raise ValueError("Invalid question chain")
        questions = shared["candidate"]
        if questions is not None and len(qa) != len(questions):
            raise ValueError("Missing common questions")
        for i, item in enumerate(qa):
            old._object(item, {"index", "question", "stage", "answer"})
            if type(item["index"]) is not int or item["index"] != i:
                raise ValueError("Duplicate or reordered QA")
            if item["question"] != (questions[i]["question"] if questions is not None else None):
                raise ValueError("QA changed common question")
            _stage(item["stage"])
            if item["stage"]["request_id"] not in (None, "qa-" + row["slot_id"] + f"-q{i}"):
                raise ValueError("Wrong QA request")
            if item["answer"] is not None:
                _answer(item["answer"], item, row["source_id"])
        if row["usage"] is not None:
            old._object(row["usage"], {"prompt_tokens", "completion_tokens", "total_tokens"})
            for count in row["usage"].values():
                old._count(count)
        if row["draft"] is not None:
            if (not all(q["answer"] is not None for q in qa) or row["revision"]["status"] != "completed"
                    or row["binding_status"] != "source_bound_semantics_pending"):
                raise ValueError("Draft requires every primary source-bound answer")
            draft = copy.deepcopy(row["draft"])
            protection = draft.pop("protected_fields", None)
            old._object(protection, {"before_sha256", "after_sha256", "unchanged"})
            if (protection != row["protected_fields"] or protection["unchanged"] is not True
                    or protection["before_sha256"] != protection["after_sha256"]
                    or not re.fullmatch(r"[0-9a-f]{64}", protection["before_sha256"])):
                raise ValueError("Protected fields not preserved")
            reference._draft(draft, {**row, "slot_id": row["request_id"]})
    if not isinstance(value["semantic_review"], list):
        raise ValueError("Invalid separate semantic review")
    reviewed = set()
    for review in value["semantic_review"]:
        old._object(review, old._REVIEW_FIELDS)
        if (review["slot_id"] not in seen or review["slot_id"] in reviewed
                or review["reviewer_kind"] != "development_assistant"
                or review["status"] not in {"supported_with_limits", "needs_revision", "not_assessed"}):
            raise ValueError("Invalid review identity or status")
        reviewed.add(review["slot_id"])
        old._text(review["findings"])
        old._text(review["scope"])
    return value


def _read_public(root):
    for name in ("formation-reviewed.public.json", PUBLIC.name):
        target = PUBLIC.with_name(name)
        if (Path(root) / target).exists() or (Path(root) / target).is_symlink():
            return _validate(_read_json(root, target))
    return None


def _catalog(root, readable_ids):
    if isinstance(readable_ids, (str, bytes)) or readable_ids is None:
        raise ValueError("Explicit read scope required")
    allowed = frozenset(readable_ids)
    if not allowed.issubset(reference.SOURCES):
        raise ValueError("Read scope may only narrow registered public sources")
    registered = _read_json(root, REGISTRATION)
    if (registered.get("whole_source_verified") is not True or registered.get("source_revision") != SOURCE_VERSION
            or registered.get("committed_stream_sha256") != SOURCE_HASH):
        raise ValueError("Unexpected source registration")
    projections = {r["neutral_trajectory_id"]: r for r in registered["projections"]}
    manifest = [{"trajectory_id": source, "relative_path": source + ".json",
                 "sha256": projections[source]["projection_sha256"], "version": SOURCE_VERSION}
                for source in allowed]
    # Inspect only explicitly readable projected source files; no request logs or labels.
    for source in allowed:
        _read_json(root, SOURCE_ROOT / (source + ".json"))
    return RegisteredWorkflowSource(Path(root) / SOURCE_ROOT, manifest, allowed)


def _verify_visible(row, catalog):
    catalog.metadata(row["source_id"])
    quotes = [quote for item in row["qa"] if item["answer"] is not None
              for quote in item["answer"]["evidence"]]
    if row["draft"] is not None:
        draft = row["draft"]
        clauses = [draft["object"]]
        for rule in draft["rules"]:
            clauses.extend([rule["action"], *rule["exceptions"]])
            if rule["condition"] is not None:
                clauses.append(rule["condition"])
        quotes.extend(q for clause in clauses for q in clause["evidence"])
    for quote in quotes:
        checked = catalog.verify_quote(quote)
        if checked.get("source_integrity") is not True or checked.get("status") != "matched":
            raise ValueError("Current source does not verify quote")


def _seed_before(root, row):
    value = _read_json(root, PUBLIC.with_name("seed-context.public.json"), missing=True)
    if value is None:
        return None
    old._object(value, {"schema_version", "publication_authorized", "semantic_status", "evaluator_content_read", "seeds"})
    if (value["schema_version"] != "workflow-factored-seed-context-v1"
            or value["publication_authorized"] is not False or value["semantic_status"] != "pending"
            or value["evaluator_content_read"] is not False
            or not isinstance(value["seeds"], list) or len(value["seeds"]) > 5):
        raise ValueError("Invalid original candidate export")
    seen, selected = set(), None
    for seed in value["seeds"]:
        old._object(seed, {"seed_id", "source_id", "not_established"})
        old._text(seed["seed_id"])
        if seed["seed_id"] in seen or seed["source_id"] not in reference.SOURCES:
            raise ValueError("Invalid original seed identity")
        seen.add(seed["seed_id"])
        items = seed["not_established"]
        if not isinstance(items, list) or not 1 <= len(items) <= 8:
            raise ValueError("Invalid original unknown list")
        for text in items:
            old._text(text)
        if seed["seed_id"] == row["seed_id"]:
            if seed["source_id"] != row["source_id"] or len(items) != len(row["qa"]):
                raise ValueError("Original seed and common plan differ")
            selected = items
    return selected


def _comparison(root):
    value = _read_json(root, PUBLIC.with_name("comparison.public.json"), missing=True)
    if value is None:
        return None
    if not isinstance(value, dict) or "status" not in value or "metrics" not in value:
        raise ValueError("No registered comparison status or metrics")
    old._text(value["status"])
    if not isinstance(value["metrics"], dict):
        raise ValueError("Invalid public comparison metrics")
    # Only the final public export, never evaluator files or model input.
    return {"status": value["status"], "metrics": value["metrics"]}


def render_workflow_factored_check(root, *, readable_ids=reference.SOURCES):
    st.subheader("拆分问题后回查原文 · 旧稿可见性对照")
    st.write("共同提问 → DRAFT每问可见旧稿 / BLIND每问不见旧稿 → 相同PATCH修订未知项。")
    st.caption("完整来源、问题、模型与修订规则一致；唯一主要因子是回答单个问题时是否提供旧稿。"
               "BLIND的规划阶段和最终修订仍使用旧稿，不是全流程盲测。")
    st.caption("固定5份历史指南、5份草稿、35项未知；两组各重复2次、各10个最终槽，预登记165个主请求。"
               "这不是20道独立新任务，也不是Agent任务准确率。")
    try:
        if readable_ids is None or isinstance(readable_ids, (str, bytes)):
            raise ValueError("Explicit read scope required")
        allowed = frozenset(readable_ids)
        if not allowed.issubset(reference.SOURCES):
            raise ValueError("Read scope cannot expand")
        if not allowed:
            st.info("当前没有可读取的来源；不展示原文、草稿或来源细节。")
            return
        value = _read_public(root)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        st.error("本轮公开归档未通过范围或格式检查；不回退旧成功结果。")
        return
    if value is None:
        st.info("尚未运行或尚未保存本轮实际结果；不展示预设成功。")
        return
    st.caption("归档状态：" + value["status"] + "；completed仅表示请求链结束。")
    cols = st.columns(3)
    cols[0].metric("全轮实际模型请求", value["actual_model_requests"])
    cols[1].metric("全轮已知token", value["known_tokens"])
    cost = value["estimated_known_cost_cny"]
    cols[2].metric("已知部分费用估算（元）", "未知" if cost is None else f"{cost:.6f}")
    st.caption(f"用量未知请求{value['unknown_usage_requests']}次；含共享规划、问答、修订及实际重试，"
               "不是账单；未知部分不计为零。成本与语义核查分开，草稿未发布，跨任务采用未测。")
    validation = value["validation_summary"]
    st.dataframe([{"固定最终分母": 20, "结构与来源绑定": validation["final_source_bound"],
        "最终格式或引用被拒": validation["final_structure_or_binding_rejected"],
        "最终请求失败": validation["final_request_failed"],
        "未运行或前置受阻": validation["final_missing_or_prerequisite_blocked"]}], hide_index=True, width="stretch")
    st.caption("请求completed但验证rejected仍记为被拒，不计为有效草稿或语义正确。")
    visible = [r for r in value["records"] if r["source_id"] in allowed]
    st.dataframe([{"组别": group, "固定全组分母": 10,
        "当前可读记录": sum(r["group"] == group for r in visible),
        "有归档最终草稿": sum(r["group"] == group and r["draft"] is not None for r in visible),
        "归档保护字段未变": sum(r["group"] == group and bool(r["protected_fields"] and r["protected_fields"]["unchanged"]) for r in visible)}
        for group in GROUPS], hide_index=True, width="stretch")
    st.caption("上表是归档程序观察，不是正确数；下方内容展示前重新检查当前读取范围、源哈希和引用。"
               "局部读取权限下，当前可读数量不是全组结果。")
    group = st.selectbox("问题回答组", GROUPS, key="factored_group")
    rows = [r for r in visible if r["group"] == group]
    if not rows:
        st.info("该组没有当前可读取的实际记录。")
        return
    # Keep source IDs and source-derived text hidden until fresh source verification.
    selected = st.selectbox("本组实际记录", range(len(rows)),
                            format_func=lambda i: f"记录 {i + 1}", key="factored_slot")
    row = rows[selected]
    try:
        catalog = _catalog(root, {row["source_id"]})
        _verify_visible(row, catalog)
        before = _seed_before(root, row)
    except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
        st.error("当前来源权限、版本或内容校验未通过；已隐藏本条原文与候选细节。")
        return
    st.caption(f"真实槽：{row['slot_id']}；当前来源完整性通过，不代表问题中性或回答正确。")
    st.dataframe([{"阶段": "共同规划", **row["plan"]}, {"阶段": "最终PATCH", **row["revision"]}], hide_index=True, width="stretch")
    st.markdown("**共同问题与逐问回答**")
    st.caption("规划器也可能继承旧稿偏差；以下问题与答案都是实际模型产物，保持pending，不是评分标签或审核通过。")
    st.dataframe([{"原未知索引": q["index"], "共同问题": q["question"],
        "请求状态": q["stage"]["status"], "原文绑定": q["stage"]["validation_status"],
        "模型回答": q["answer"]["answer"] if q["answer"] else "未形成有效回答"}
        for q in row["qa"]], hide_index=True, width="stretch")
    with st.expander("逐问证据原文与真实位置", expanded=False):
        for qa in row["qa"]:
            if qa["answer"] is None:
                continue
            st.caption(f"原未知索引 {qa['index']} · 引用仅证明能回到来源")
            if not qa["answer"]["evidence"]:
                st.info("本回答没有保存引用；不因此认定其结论成立。")
            for quote in qa["answer"]["evidence"]:
                st.text(quote["quote"])
                st.json({k: v for k, v in quote.items() if k != "quote"})
    st.markdown("**未知项修订前后**")
    if before is None:
        st.info("未保存可读取的原未知项导出；不从问题猜测原稿。")
    else:
        st.dataframe([{"原索引": i, "修订前候选": text} for i, text in enumerate(before)], hide_index=True, width="stretch")
    if row["draft"] is None:
        st.info("尚无通过原文绑定的最终草稿；失败与缺失保留在固定分母。")
    else:
        st.dataframe([{"新列表索引": i, "修订后候选": text} for i, text in enumerate(row["draft"]["not_established"])], hide_index=True, width="stretch")
        st.caption("列表可能增删或重排；相同索引不自动代表语义对应。对象、规则、步骤的哈希保留也不证明原内容正确。")
        st.json(row["protected_fields"])
        with st.expander("完整未发布草稿", expanded=False):
            reference._render_draft(row["draft"])
    st.markdown("**独立于模型回答的结果核查**")
    reviews = [r for r in value["semantic_review"] if r["slot_id"] == row["slot_id"]]
    st.caption("助手依据原文的核查与程序定位、模型回答分开；不是独立专家审核，不自动批准发布。")
    if reviews:
        st.dataframe(reviews, hide_index=True, width="stretch")
    else:
        st.info("本条尚无已保存的助手语义核查；pending不计为支持。")
    if allowed == frozenset(reference.SOURCES):
        try:
            comparison = _comparison(root)
            if comparison is None:
                st.info("本轮最终公开对照尚未生成；语义效果未评估。")
            else:
                st.json(comparison)
        except (OSError, ValueError, TypeError, KeyError, UnicodeError, RecursionError):
            st.warning("最终对照导出未通过读取检查；不生成默认成绩。")
