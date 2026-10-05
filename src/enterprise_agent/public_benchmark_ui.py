"""Public-source view and actual experiment replay in the existing Streamlit app."""
from __future__ import annotations

import json
from pathlib import Path

import streamlit as st

from enterprise_agent.public_benchmark_data import PublicBenchmarkCatalog


def read_public_artifact(root, version, relative):
    if version != "pb-v1" or relative not in {
        "training/draft.public.json", "training/review.public.json", "freeze.public.json",
        "dev-autonomous-v1/summary.public.json", "dev-prefetch-v1/summary.public.json",
        "final-test-v1/summary.public.json", "acceptance.public.json", "comparison.public.json",
    }:
        raise ValueError("Unregistered public result")
    path = Path(root) / "artifacts/public_benchmark" / version / relative
    return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None


def display_public_benchmark(root):
    root = Path(root)
    version = "pb-v1"
    st.subheader("公开基准与知识调用对照")
    st.caption("研究供Agent使用的证据核验、审核、跨任务方法和更新；企业分析只是应用场景。")
    st.info("英文TabFact与中文企业任务分别报告。program_prefetch是程序预取；历史记录回放不等于现场模型运行。")
    path = root / "data/public_benchmark" / version / "manifest.json"
    if not path.exists():
        st.warning("公开数据尚未接入；不展示预设成绩。")
        return
    manifest = json.loads(path.read_text(encoding="utf-8"))
    st.write("官方来源：https://github.com/wenhuchen/Table-Fact-Checking")
    st.code("上游提交：" + manifest["upstream_commit"])
    st.write("固定样本：训练2题、开发4题、测试2题；官方划分内的小表格样本，完整原表可读。")
    with st.expander("来源版本、抽样与标签隔离"):
        st.json(manifest)
        audit_path = path.parent / "isolation-audit.json"
        if audit_path.exists():
            st.json(json.loads(audit_path.read_text(encoding="utf-8")))
    catalog = PublicBenchmarkCatalog(root, version)
    split = st.selectbox("课堂资料划分", ["train", "dev"], key="public_split")
    tasks = catalog.tasks(split)
    selected = st.selectbox("原始公开样本", list(range(len(tasks))),
                            format_func=lambda i: tasks[i]["sample_id"], key="public_sample")
    task = tasks[selected]
    table = catalog.table(task["table_id"])
    st.write("原始待核验说法（不是标准答案）：", task["statement"])
    st.write("完整表格：", table["caption"])
    st.dataframe([dict(zip(table["headers"], row, strict=True)) for row in table["rows"]],
                 use_container_width=True)
    with st.expander("原CSV与入库内容对照"):
        original = catalog.read_raw_csv(task["table_id"])
        st.code(original["raw_text"])
        st.json({"headers": table["headers"], "rows": table["rows"],
                 "csv_sha256": table["original_csv_sha256"], "source_version": table["source_version"]})
        st.caption("来源已登记、字节哈希和行列映射已检查；这不表示所有语义结论均被独立核实。")
    draft = read_public_artifact(root, version, "training/draft.public.json")
    if draft:
        st.markdown("**候选方法及审核依据**")
        st.write(draft["draft"]["title"])
        st.write(draft["draft"]["body"])
        st.write("适用范围：TabFact表格核验；不直接应用于企业财务PDF。")
        review = read_public_artifact(root, version, "training/review.public.json")
        st.write("发布状态：", (review or {}).get("status", "草稿，实际审核待完成"))
        st.caption("程序检查、开发助手检查、实际用户审核、独立专家审核分别记录；不生成审核签名。")
        with st.expander("原文、适用条件、依赖和审核记录"):
            st.json(draft)
            if review:
                st.json(review)
        if not review:
            with st.form("public_method_actual_review"):
                st.write("这是实际课程审核入口，Agent无法调用。批准后会保存审核理由、旧版本和独立实验快照。")
                reviewer = st.text_input("实际审核人或角色（自行填写，不代表身份认证）", key="public_reviewer")
                reason = st.text_area("审核理由：说明已核对的原文、适用范围与限制", key="public_review_reason")
                confirmed = st.checkbox("我已查看原表、方法内容、适用条件与例外", key="public_review_confirm")
                submitted = st.form_submit_button("批准这张公开方法卡")
            if submitted:
                try:
                    from enterprise_agent.public_benchmark_review import approve_public_method
                    saved = approve_public_method(root, reviewer_display=reviewer, reason=reason,
                        human_confirmed=confirmed, authorization_basis="Explicit Streamlit human review form submission")
                    st.success("程序校验与实际审核已记录，发布版本：" + str(saved["version"]))
                    st.rerun()
                except (ValueError, OSError, PermissionError):
                    st.error("尚不能发布：请核对审核信息、原件完整性或现有审核记录；没有自动视为通过。")
    for relative, label in [
        ("dev-autonomous-v1/summary.public.json", "固定开发集：V与K自主检索"),
        ("dev-prefetch-v1/summary.public.json", "同一开发集：K程序预取"),
        ("final-test-v1/summary.public.json", "冻结后的官方测试集子样本"),
    ]:
        report = read_public_artifact(root, version, relative)
        st.markdown("**" + label + "**")
        if not report:
            st.write("尚未运行，暂无成绩。")
            continue
        st.caption("实际记录回放；未运行、拒答和失败保留在计划分母。")
        if not any(r["live_runs"] for r in report["by_group"].values()):
            st.write("本轮没有真实模型运行，暂无可报告的官方准确率；下面仅显示计划与未运行数量。")
        st.dataframe([{"组": group, "正确/计划": f"{row['correct']}/{row['denominator']}",
                       "真实运行": row["live_runs"], "未运行": row["not_run"],
                       "回答覆盖": row["prediction_coverage"], "模型调用": row["model_calls"],
                       "工具调用": row["tool_calls"], "token": row["reported_tokens"],
                       "语义引用待核": row["citation_semantic_unscored"]}
                      for group, row in report["by_group"].items()], use_container_width=True)
        st.write("知识调用统计：", {g: r["knowledge_states"] for g, r in report["by_group"].items()})
        samples = report.get("records", [])
        if samples:
            with st.expander(label + "：逐题证据、工具调用和核验结果"):
                for row in samples:
                    st.write(row["sample_id"], row["group"], row["result"]["status"])
                    st.write(row["public_task"]["statement"])
                    st.json(row["result"].get("report"))
                    st.json(row.get("knowledge_usage_v3"))
                    st.json(row["actual_events"])
    frozen = read_public_artifact(root, version, "freeze.public.json")
    with st.expander("冻结配置与版本对照"):
        st.json(frozen or {"status": "not_frozen"})
        st.json(read_public_artifact(root, version, "comparison.public.json") or {"status": "not_run"})
    st.warning("二分类准确率只覆盖这些公开说法。没有官方逐行支持标签，不能制造Recall@k；引用语义和方法正确采用仍需单独复核。")
    st.write("旧财务核验、权限与更新演示仍在“研究结果与人工复核”和“知识沉淀”入口，均保留原历史标签。")
