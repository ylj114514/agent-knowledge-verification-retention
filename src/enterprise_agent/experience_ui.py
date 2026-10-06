"""Read-only ev-v1 research replay. No model, database or evaluator-file access.

Saved evaluator outcomes are display-only; they are never returned to Agent tools.
Engineering fixtures and missing runs cannot become public benchmark scores.
"""
from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import streamlit as st

from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog

VERSION = "ev-v1"
PHASES = ("formation-runs-v1", "development-v1", "development-v2",
          "candidate-validation-1", "candidate-validation-2", "candidate-validation-3", "final-v1")
ROOT_FILES = {
    "baseline.public.json", "data-selection.public.json",
    "development-selection.public.json", "development-v1-selection.public.json",
    "development-v2-selection.public.json", "development-v2-candidate-selection.public.json",
    "development-selection-before-candidates.public.json", "candidate-validation-plan.public.json",
    "candidate-validation.public.json", "analysis.public.json", "analysis-final.public.json",
    "human-review-request.md",
    "approval.public.json", "freeze.public.json", "ppt-deletion-receipt.public.json",
    "formation-registry.public.json", "formation-registry-v2.public.json",
    "formation-registry-v3.public.json", "formation/experiences.public.json",
    "formation-v2/experiences.public.json", "formation-v3/experiences.public.json",
}
PHASE_FILE = re.compile(
    r"(formation-runs-v1|development-v1|development-v2|candidate-validation-[123]|final-v1)/"
    r"(?:(configuration|summary)\.public\.json|records/([A-Za-z0-9_-]{1,100})\.json)"
)
GENERATION_FILE = re.compile(r"(?:formation|formation-v2)/generation-[A-Za-z0-9_-]{1,100}\.public\.json")
FORMATION_FILE = re.compile(
    r"(?:(?:formation|formation-v2)/(?:case-selection|proposal-[0-9]{1,3})"
    r"|formation-v3/proposal-[0-9]{1,3})\.public\.json"
)
PRIVATE_FIELDS = {
    "api_key", "authorization", "access_token", "password", "secret",
    "reasoning_content", "hidden_reasoning", "private_reasoning",
}
OUTCOMES = {
    "not_queried": "未查询", "query_failed": "查询失败",
    "queried_no_applicable": "查询后没有适用经验", "found": "找到候选，继续检查提供记录",
    "found_not_provided": "找到但未提供", "not_provided": "未提供",
    "provided_no_observed_execution": "提供后未观察到执行",
    "partial_observable_steps": "观察到部分具体步骤",
    "complete_observable_steps": "观察到全部规定步骤；语义仍待复核",
}


def public_view(value):
    """Remove private reasoning/credential fields without mutating the artifact."""
    if isinstance(value, dict):
        return {key: public_view(item) for key, item in value.items()
                if str(key).lower() not in PRIVATE_FIELDS}
    if isinstance(value, list):
        return [public_view(item) for item in value]
    return value


def _base(root):
    workspace = Path(root).resolve()
    base = (workspace / "artifacts/public_benchmark" / VERSION).resolve()
    if not base.is_relative_to(workspace):
        raise ValueError("Research directory escapes project")
    return base


def read_experience_public(root, relative):
    """Read only named public artifacts, including registered phase records."""
    if not isinstance(relative, str):
        raise ValueError("Public artifact name required")
    match = PHASE_FILE.fullmatch(relative)
    if (relative not in ROOT_FILES and not match and not GENERATION_FILE.fullmatch(relative)
            and not FORMATION_FILE.fullmatch(relative)):
        raise ValueError("Unregistered research artifact")
    base = _base(root)
    target = (base / relative).resolve()
    if not target.is_relative_to(base):
        raise ValueError("Artifact escapes public research directory")
    if match and match[2] != "configuration":
        if read_experience_public(root, match[1] + "/configuration.public.json") is None:
            raise ValueError("Phase has no public configuration")
    if not target.is_file():
        return None
    if relative.endswith(".md"):
        return target.read_text(encoding="utf-8")
    value = json.loads(target.read_text(encoding="utf-8"))
    if relative in {"formation-registry.public.json", "formation-registry-v2.public.json",
                    "formation-registry-v3.public.json"} and (
            not isinstance(value, dict) or value.get("folder") not in {"formation", "formation-v2", "formation-v3"}):
        raise ValueError("Unknown registered formation version")
    if match and match[2] == "configuration":
        if (not isinstance(value, dict) or value.get("phase") != match[1]
                or value.get("execution_mode") not in {"live_agent", "contract_test"}
                or value.get("split") not in {"train", "dev", "test"}
                or not isinstance(value.get("task_ids"), list)
                or not isinstance(value.get("groups"), list)
                or any(not isinstance(item, str) for item in value["task_ids"])
                or len(set(value["task_ids"])) != len(value["task_ids"])):
            raise ValueError("Invalid public phase registration")
        plans = value.get("group_task_ids")
        if plans is not None and (
                not isinstance(plans, dict) or set(plans) != set(value["groups"])
                or any(not isinstance(ids, list) or any(not isinstance(item, str) for item in ids)
                       or len(ids) != len(set(ids)) or not set(ids).issubset(value["task_ids"])
                       for ids in plans.values())):
            raise ValueError("Invalid fixed group task lists")
    return public_view(value)


def artifact_names(root, folder):
    """List safe names only; do not open arbitrary files or runtime databases."""
    if folder not in {"formation", "formation-v2", "formation-v3", *(phase + "/records" for phase in PHASES)}:
        raise ValueError("Unregistered artifact folder")
    base = _base(root)
    directory = (base / folder).resolve()
    if not directory.is_relative_to(base):
        raise ValueError("Artifact folder escapes public research directory")
    if not directory.is_dir():
        return []
    found = []
    for path in sorted(directory.iterdir()):
        relative = folder + "/" + path.name
        if path.is_file() and (GENERATION_FILE.fullmatch(relative) or PHASE_FILE.fullmatch(relative)
                              or FORMATION_FILE.fullmatch(relative)):
            found.append(relative)
    return found


def is_live_record(configuration, row):
    result, score = row.get("result") or {}, row.get("score") or {}
    return (configuration.get("execution_mode") == "live_agent"
            and result.get("mode") == "live_agent" and result.get("model_calls", 0) > 0
            and score.get("actual_live_execution") is True)


def planned_for_group(configuration, group):
    """New experiments may schedule smaller ablations; historical plans stay valid."""
    plans = configuration.get("group_task_ids")
    if plans is None:
        return configuration.get("task_ids", [])
    if not isinstance(plans, dict) or not isinstance(plans.get(group), list):
        raise ValueError("Missing fixed group task list")
    return plans[group]


def outcome_rows(configuration, summary):
    """Fixed planned denominator; unknown costs and non-live records stay explicit."""
    records = (summary or {}).get("records", [])
    output = []
    for group in configuration.get("groups", []):
        planned = planned_for_group(configuration, group)
        rows = [row for row in records if row.get("group") == group and row.get("sample_id") in planned]
        counts = Counter(row["sample_id"] for row in rows)
        duplicate = sum(n - 1 for n in counts.values() if n > 1)
        live = [row for row in rows if is_live_record(configuration, row)]
        correct = sum((row.get("score") or {}).get("official_binary_correct") is True for row in live)
        coverage = sum((row.get("score") or {}).get("prediction_coverage") == 1 for row in live)
        usages = [(row.get("result") or {}).get("token_usage") or {} for row in live]
        unknown = sum(not isinstance(usage.get("total_tokens"), int)
                      or bool((row.get("result") or {}).get("usage_unknown"))
                      or bool(usage.get("unreported_calls"))
                      for row, usage in zip(live, usages, strict=True))
        output.append({
            "group": group, "correct": correct if live and not duplicate else None,
            "denominator": len(planned),
            "accuracy": correct / len(planned) if planned and live and not duplicate else None,
            "live_runs": len(live), "prediction_coverage": coverage,
            "missing_records": len(set(planned) - set(counts)), "duplicate_records": duplicate,
            "without_valid_live_prediction": len(planned) - coverage,
            "known_reported_tokens": sum(usage["total_tokens"] for usage in usages
                                         if isinstance(usage.get("total_tokens"), int))
            if any(isinstance(usage.get("total_tokens"), int) for usage in usages) else None,
            "token_usage_unknown_runs": unknown, "monetary_cost": None,
            "status": "invalid_duplicates" if duplicate else "live_saved_results" if live else "not_live",
        })
    return output


def paired_rows(configuration, summary, baseline="G0"):
    """Missing/non-live pairs remain in the fixed denominator, never silently pass."""
    if baseline not in configuration.get("groups", []):
        return {"status": "baseline_not_in_phase",
                "boundary": "Candidate coverage trials may reuse old development G0; not a simultaneous paired rerun",
                "group_denominators": {group: len(planned_for_group(configuration, group))
                                       for group in configuration.get("groups", [])}}
    records = (summary or {}).get("records", [])
    planned = configuration.get("task_ids", [])
    identities = [(row.get("sample_id"), row.get("group")) for row in records
                  if row.get("sample_id") in planned]
    if len(identities) != len(set(identities)):
        return {"status": "invalid_duplicate_records", "denominator": len(planned)}
    by_id = {(row.get("sample_id"), row.get("group")): row for row in records}
    output = {}
    for group in configuration.get("groups", []):
        if group == baseline:
            continue
        planned = planned_for_group(configuration, group)
        baseline_planned = set(planned_for_group(configuration, baseline))
        pairs = []
        for sample_id in planned:
            a, b = by_id.get((sample_id, baseline)), by_id.get((sample_id, group))
            if sample_id not in baseline_planned:
                transition = "baseline_pair_not_planned"
            elif a is None or b is None:
                transition = "missing_pair"
            elif not is_live_record(configuration, a) or not is_live_record(configuration, b):
                transition = "not_live_pair"
            else:
                x = (a.get("score") or {}).get("official_binary_correct") is True
                y = (b.get("score") or {}).get("official_binary_correct") is True
                transition = {(False, True): "wrong_to_correct", (True, False): "correct_to_wrong",
                              (True, True): "both_correct", (False, False): "both_wrong"}[(x, y)]
            pairs.append({"sample_id": sample_id, "transition": transition})
        output[group] = {"denominator": len(planned), "counts": dict(Counter(
            row["transition"] for row in pairs)), "records": pairs}
    return {"status": "saved_pair_observations", "groups": output,
            "causal_effect": "not_established_by_answer_or_action_alone"}


def observed_experience_input(row):
    """Require a provision event and the same packet in a subsequent real input."""
    receipt = (row.get("result") or {}).get("experience") or {}
    event_id = receipt.get("provision_event_id")
    events = row.get("actual_events") or []
    provided = next((event for event in events
                     if event.get("event_id") == event_id
                     and event.get("event_type") == "experience_provision"), None)
    packet = (provided.get("result") or {}).get("packet") if provided else None
    if receipt.get("provided_to_invocation") is not True or not isinstance(packet, dict):
        return {"state": "no_verified_provision", "packet": None}
    encoded = json.dumps(packet, ensure_ascii=False, sort_keys=True)
    sha256 = hashlib.sha256(encoded.encode()).hexdigest()
    if receipt.get("packet_sha256") != sha256:
        return {"state": "provision_hash_mismatch", "packet": None}
    for event in events:
        if (event.get("event_type") != "model_input" or type(event.get("event_id")) is not int
                or type(event_id) is not int or event["event_id"] <= event_id):
            continue
        for message in (event.get("result") or {}).get("messages", []):
            if message.get("role") not in {"human", "user"}:
                continue
            try:
                content = json.loads(message.get("content", ""))
            except (ValueError, TypeError):
                continue
            if content == packet:
                return {"state": "actual_model_input_observed", "packet": packet,
                        "provision_event_id": event_id, "model_input_event_id": event["event_id"],
                        "packet_sha256": sha256,
                        "boundary": "Request content observed, provider processing and correct use not proven"}
    return {"state": "provided_but_input_not_observed", "packet": None}


def ablation_input_rows(configuration, summary):
    """Check whether the ablated component changed actual offered experience."""
    records = (summary or {}).get("records", [])
    identities = [(row.get("sample_id"), row.get("group")) for row in records]
    if len(identities) != len(set(identities)):
        return [{"status": "invalid_duplicate_records"}]
    by_id = dict(zip(identities, records, strict=True))
    output = []
    for group in ("A_NOSELECT", "B_NOVAL"):
        if group not in configuration.get("groups", []):
            continue
        for sample in planned_for_group(configuration, group):
            a, b = by_id.get((sample, "G2")), by_id.get((sample, group))
            base = {"sample_id": sample, "baseline": "G2", "ablation": group}
            if a is None or b is None:
                output.append({**base, "status": "missing_pair"})
                continue
            if not is_live_record(configuration, a) or not is_live_record(configuration, b):
                output.append({**base, "status": "not_live_pair"})
                continue
            x, y = observed_experience_input(a), observed_experience_input(b)
            if x["state"] != "actual_model_input_observed" or y["state"] != "actual_model_input_observed":
                output.append({**base, "status": "actual_input_unverified",
                               "baseline_input": x["state"], "ablation_input": y["state"]})
                continue
            left, right = x["packet"].get("experiences", []), y["packet"].get("experiences", [])
            output.append({**base, "status": "input_changed" if left != right else "no_effective_input_change",
                           "baseline_count": len(left), "ablation_count": len(right),
                           "same_quantity": len(left) == len(right),
                           "baseline_ids": [e.get("experience_id") for e in left],
                           "ablation_ids": [e.get("experience_id") for e in right],
                           "correct_use_and_causal_effect": "not_proven"})
    return output


def generation_proof(root, proposal):
    """Validate links/hashes to actual auxiliary requests, without opening databases."""
    if not isinstance(proposal, dict) or proposal.get("mode") != "actual_model_generated":
        return {"status": "not_actual_generation_proof", "semantic_review": "pending"}
    verified = []
    base = _base(root)
    for prefix in ("raw_generation", "structured_generation"):
        declared = proposal.get(prefix + "_path")
        expected = proposal.get(prefix + "_sha256")
        if not isinstance(declared, str) or not isinstance(expected, str):
            return {"status": "missing_generation_reference", "semantic_review": "pending"}
        target = Path(declared).resolve()
        if not target.is_relative_to(base):
            raise ValueError("Generation reference escapes this public version")
        relative = target.relative_to(base).as_posix()
        if not GENERATION_FILE.fullmatch(relative):
            raise ValueError("Generation reference is not an approved model record")
        receipt = read_experience_public(root, relative)
        if receipt is None or hashlib.sha256(target.read_bytes()).hexdigest() != expected:
            return {"status": "generation_reference_missing_or_changed", "semantic_review": "pending"}
        if (receipt.get("mode") != "live_auxiliary_model" or receipt.get("status") != "completed"
                or receipt.get("model_calls", 0) < 1 or not receipt.get("actual_input")):
            return {"status": "generation_not_actual_completed_request", "semantic_review": "pending"}
        if prefix == "raw_generation" and (proposal.get("proposal") or {}).get("raw_reflection") != receipt.get("content"):
            return {"status": "raw_reflection_content_changed", "semantic_review": "pending"}
        verified.append({"relative": relative, "sha256": expected, "generation_kind": receipt.get("generation_kind")})
    return {"status": "actual_request_hash_and_raw_content_observed", "records": verified,
            "semantic_review": "pending", "usefulness": "requires_independent_development_and_final_results"}


def candidate_decision_rows(payload):
    """Replay actual development decisions; absent fields remain unknown."""
    if not isinstance(payload, dict) or not isinstance(payload.get("decisions"), list):
        return []
    keys = ("knowledge_id", "applicable_development_tasks", "wrong_to_correct", "correct_to_wrong",
            "tasks_with_two_observed_method_steps", "decision", "semantic_review")
    return [{key: decision.get(key) for key in keys}
            for decision in payload["decisions"] if isinstance(decision, dict)]


def _json(value, title):
    if value is None:
        st.caption(title + "：未产生记录 / 未运行；不展示预设成绩。")
    else:
        with st.expander(title):
            st.json(public_view(value))


def _source(root, task):
    st.markdown("**官方原始说法**")
    st.write(task.get("statement", "说法尚未记录"))
    st.caption(f"原样本 ID：{task.get('sample_id', '未登记')}；划分：{task.get('official_split', '未登记')}")
    table_id = task.get("table_id")
    if not table_id:
        st.warning("没有登记表格 ID，不能展示或核实原文。")
        return
    try:
        catalog = PublicBenchmarkCatalog(root, VERSION)
        table = catalog.table(table_id)
        original = catalog.read_raw_csv(table_id)
    except (OSError, ValueError, KeyError) as error:
        st.warning("完整原表暂不可核验：" + str(error))
        return
    st.write(table.get("caption", ""))
    # Column indexes keep duplicate original headers and their row/column relation.
    columns = {f"{index + 1}. {header}": [row[index] for row in table["rows"]]
               for index, header in enumerate(table["headers"])}
    st.dataframe(columns, hide_index=False, use_container_width=True)
    st.caption(f"完整数据行数：{len(table['rows'])}；来源版本：{table['source_version']}；"
               f"CSV SHA256：{table['original_csv_sha256']}")
    if table.get("source_url"):
        st.link_button("查看固定版本原始表格", table["source_url"])
    with st.expander("完整原始 CSV（保留表头与单元格文本）"):
        st.code(original["raw_text"], language="text")


def _record(root, row):
    result, score = row.get("result") or {}, row.get("score") or {}
    task = row.get("public_task") or {}
    _source(root, task)
    st.markdown("**实际运行与评估端已保存结果**")
    st.write({"group": row.get("group"), "execution_mode": result.get("mode", "未运行"),
              "run_status": result.get("status", "未运行"),
              "official_binary_correct": score.get("official_binary_correct"),
              "valid_prediction_coverage": score.get("prediction_coverage"),
              "semantic_citation_review": score.get("citation_semantic_support", "未评分 / 待核")})
    if result.get("mode") != "live_agent" or score.get("actual_live_execution") is not True:
        st.warning("该记录不是已确认的在线模型执行；工程注入样例与未运行记录不计能力成绩。")
    st.json(public_view(result.get("report") or {"report": "没有报告"}))
    if result.get("error") or result.get("errors") or result.get("reason"):
        _json({key: result[key] for key in ("error", "errors", "reason") if key in result}, "运行失败或未运行原因")
    selection = row.get("selection") or {}
    st.markdown("**查询 → 返回 → 实际提供 → 后续具体动作**")
    st.write(OUTCOMES.get(selection.get("state"), selection.get("state", "没有查询记录")))
    st.caption("program_prefetch 是程序预取，不是 Agent 自主发现经验。提供经验和执行步骤都不等于正确使用。")
    _json(selection, "适用性选择与排除理由")
    _json(row.get("experience_packet"), "本任务准备的辅助经验（以 model_input 核对是否实际进入模型）")
    _json(observed_experience_input(row), "实际提供与 model_input 对应检查")
    _json(row.get("experience_execution"), "步骤对应的执行观察：语义和因果分别待核")
    events = row.get("actual_events") or []
    visible = [event for event in events if event.get("event_type") in {
        "tool", "model_input", "experience_query", "experience_provision", "experience_selection",
        "knowledge_query", "knowledge_provision", "knowledge_read", "error", "run_error", "model", "model_response",
    }]
    if visible:
        position = st.selectbox("查看一条实际事件", range(len(visible)),
            format_func=lambda i: f"{visible[i].get('event_id', i)} · {visible[i].get('event_type')} · {visible[i].get('name', '')}",
            key="ev1_event")
        st.json(public_view(visible[position]))
    else:
        st.info("未保存可展示的工具 / 输入事件；不能据此断言已读取或采用经验。")
    _json({"token_usage": result.get("token_usage"), "usage_unknown": result.get("usage_unknown"),
           "model_calls": result.get("model_calls"), "tool_calls": result.get("tool_calls"),
           "elapsed_seconds": result.get("elapsed_seconds"), "monetary_cost": None}, "成本与失败信息；未知费用不是零")


def _phase(root):
    configurations = []
    for phase in PHASES:
        configuration = read_experience_public(root, phase + "/configuration.public.json")
        if configuration is not None:
            configurations.append((phase, configuration))
    if not configurations:
        st.warning("本轮尚未产生登记运行，不展示预设成绩。")
        return
    index = st.selectbox("选择阶段", range(len(configurations)),
        format_func=lambda i: configurations[i][0], key="ev1_phase")
    phase, configuration = configurations[index]
    st.subheader(phase)
    if phase.startswith("candidate-validation-"):
        st.info("候选覆盖补查：使用原开发题和单张草稿，G0复用 development-v2 旧基线，"
                "不是同步配对重跑；重复题不增加独立样本数。")
    if configuration["execution_mode"] != "live_agent":
        st.warning("当前阶段是工程机制检查，不能作为公开基准能力成绩。")
    else:
        st.info("历史实际记录回放：本页面不会自动调用模型或发起实验。")
    _json(configuration, "固定任务、模型、资料与调用预算")
    summary = read_experience_public(root, phase + "/summary.public.json")
    if summary is None:
        st.info("阶段汇总尚未生成，可能仍在执行；完成状态、准确率与成本尚不能确认。")
    else:
        st.dataframe(outcome_rows(configuration, summary), hide_index=True, use_container_width=True)
        st.caption("正确数仅取真实运行的已保存官方评分；分母是预先固定的任务清单。缺失、拒答和失败没有从分母删去。")
        pairs = paired_rows(configuration, summary)
        _json(pairs, "逐题配对：错变对、对变错、均对、均错及缺失")
        ablations = ablation_input_rows(configuration, summary)
        if ablations:
            with st.expander("消融是否真的改变了实际输入"):
                st.dataframe(ablations, hide_index=True, use_container_width=True)
                st.caption("no_effective_input_change 表示该题没有形成输入干预；不能编造消融作用。")
        _json({key: value for key, value in summary.items() if key not in {"records", "configuration"}},
              "评测器原始汇总、账本与未评分项")
    names = artifact_names(root, phase + "/records")
    if not names:
        st.info("没有逐题运行记录。")
        return
    page_count = (len(names) + 19) // 20
    number = st.selectbox("记录页（每页最多 20 条）", range(page_count),
        format_func=lambda i: f"第 {i + 1} / {page_count} 页", key="ev1_record_page")
    subset = names[number * 20:(number + 1) * 20]
    selected = st.selectbox("选择一条逐题记录", subset, key="ev1_record")
    row = read_experience_public(root, selected)
    if isinstance(row, dict):
        _record(root, row)


def _formation(root):
    registry = read_experience_public(root, "formation-registry.public.json")
    _json(registry, "当前形成版本登记；旧失败版本保留")
    _json(read_experience_public(root, "formation-registry-v2.public.json"), "不可变的 v2 形成登记")
    _json(read_experience_public(root, "formation-registry-v3.public.json"), "不可变的 v3 程序重评登记")
    folders = [folder for folder in ("formation", "formation-v2", "formation-v3")
               if read_experience_public(root, folder + "/experiences.public.json") is not None
               or artifact_names(root, folder)]
    folder = "formation"
    if folders:
        active = (registry or {}).get("folder", "formation")
        folder = st.selectbox("选择经验形成版本", folders,
                              index=folders.index(active) if active in folders else 0,
                              key="ev1_formation_version")
    if folder == "formation-v2":
        st.caption("v2 保留同一形成案例并复用已完成 raw；仅辅助生成预留从 1.2 万改为 4 万 token，"
                   "全局预算及 Agent 单题预算不变。这是接口工程修正，不是正确率提升。")
    if folder == "formation-v3":
        st.caption("v3 对 v1/v2 的真实模型输出重新执行修正后的程序审查；原输出及拒绝记录保留，"
                   "不新增模型生成请求。程序重评结果不是 Agent 优化或正确率提升；新卡仍待真实审核。")
    value = read_experience_public(root, folder + "/experiences.public.json")
    _json(value, "模型形成的经验与程序审查原始记录")
    names = artifact_names(root, folder)
    if names:
        name = st.selectbox("真实反馈与经验生成记录", names, key="ev1_generation")
        generated = read_experience_public(root, name)
        st.json(generated)
        if "/proposal-" in name:
            _json(generation_proof(root, generated), "草稿与实际生成请求的哈希对应核对")
    else:
        st.caption("尚无模型经验生成记录；开发助手手写内容不能冒充自主形成。")
    _json(read_experience_public(root, "development-selection.public.json"), "开发验证后的保留、拒绝及理由")
    _json(read_experience_public(root, "development-v1-selection.public.json"), "第一轮开发决定（保留失败版本）")
    _json(read_experience_public(root, "development-v2-selection.public.json"), "第二轮开发决定（尚未产生时保留未运行）")
    _json(read_experience_public(root, "candidate-validation-plan.public.json"), "候选覆盖补查预定清单：无评分选题")
    _json(read_experience_public(root, "candidate-validation.public.json"), "候选覆盖补查实际结果：同题与非同步旧基线")
    _json(read_experience_public(root, "development-selection-before-candidates.public.json"), "补查之前的开发决定")
    candidate_selection = read_experience_public(root, "development-v2-candidate-selection.public.json")
    _json(candidate_selection, "补查后决定：重复任务去重且保留全部变坏")
    decisions = candidate_decision_rows(candidate_selection)
    if decisions:
        st.markdown("**实际候选决定：开发兼容与增益分开**")
        st.dataframe(decisions, hide_index=True, use_container_width=True)
        st.caption("retain_dev_compatible 只说明满足开发覆盖与可观察步骤条件且未出现配对变坏；"
                   "不是提高正确率，也不是独立语义审核或正式发布。补查复用旧 G0，重复原题不增加独立样本。")
        if all(type(row["wrong_to_correct"]) is int and row["wrong_to_correct"] == 0 for row in decisions):
            st.info("当前候选决定中的错变对均为 0；保留候选不能据此声称任务效果提升。")
    st.caption("开发候选试用是 unpublished experimental，不是正式发布。官方标签不进入模型反思反馈。")


def render_experience_research(root):
    """Existing app entry point; passive replay, never approval or model execution."""
    st.subheader("ev-v1 · 经验形成、验证与按条件复用")
    st.write("研究问题：带适用条件并经过开发验证的经验，是否比直接使用反思文字更有助于新的核验任务，并减少错误复用？")
    st.info("此页只展示本轮公开产物。旧 pb-v2 结果继续保留为历史记录；功能可运行、步骤完成或模型自评都不能证明有效。")
    st.markdown("Reflexion 适配基线：真实任务 → 不含评分标签的可核验反馈 → 模型文字经验 → 新任务。"
                "原论文主要是同任务重试，本轮改为跨任务使用，并禁止将官方正确/错误标签反馈给模型。"
                "STACKFEED 仅借鉴责任定位与修订，不实施其 MCTS 和多 Agent。LongMemEval 仅作方法参考，TabFact 不验证来源更新。")
    st.markdown("[Reflexion v4](https://arxiv.org/abs/2303.11366v4) · "
                "[STACKFEED v2](https://arxiv.org/abs/2410.10584v2) · "
                "[LongMemEval v2](https://arxiv.org/abs/2410.10813v2)")
    try:
        baseline = read_experience_public(root, "baseline.public.json")
        if isinstance(baseline, dict):
            _json({key: value for key, value in baseline.items() if key != "preserved_files"}, "已保存基线版本")
            st.caption(f"登记保留文件：{len(baseline.get('preserved_files', []))} 个；不会加载数据库或代码快照。")
        else:
            st.caption("基线清单尚未产生。")
        _json(read_experience_public(root, "data-selection.public.json"), "官方数据版本、固定抽样与旧题排除")
        _formation(root)
        st.markdown("**真实审核、冻结与正式测试条件**")
        request = read_experience_public(root, "human-review-request.md")
        if request is not None:
            with st.expander("需要实际审核的卡片与证据"):
                st.markdown(request)
        approval = read_experience_public(root, "approval.public.json")
        if approval is None:
            st.warning("新经验尚无实际授权审核记录：正式 G1/G2 使用仍待批准。程序验证和开发助手检查不能代替真实审核。")
        else:
            _json(approval, "已保存审核记录；发布状态由程序记录确认")
        _json(read_experience_public(root, "freeze.public.json"), "冻结清单：尚未冻结时不能宣称正式测试完成")
        _phase(root)
        _json(read_experience_public(root, "analysis.public.json"), "已保存的跨轮配对、成本与待核分析")
        _json(read_experience_public(root, "analysis-final.public.json"), "最终冻结后实际分析：缺失时不预填")
        st.markdown("**消融与结论边界**")
        st.write("A_NOSELECT 只移除新增的任务适用选择；B_NOVAL 只移除开发验证筛选。权限、来源和基本审核仍保留。"
                 "必须检查逐题实际提供的经验 ID、数量及内容；输入与执行没有变化时，该消融未形成有效干预。"
                 "语义采用、引用支持和重复错误无法可靠自动判断的部分保留待核，不能把它们计为通过。")
        _json(read_experience_public(root, "ppt-deletion-receipt.public.json"), "此前课堂 PPT 删除记录（文字材料和历史实验保留）")
    except (OSError, ValueError, KeyError, TypeError) as error:
        st.error("公开产物不可核验，停止该页回放：" + str(error))
