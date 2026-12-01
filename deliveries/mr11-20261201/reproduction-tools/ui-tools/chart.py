"""Plot saved assistant-audited formation metrics, never predicted study results."""
import argparse
import hashlib
import json
import math
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib import font_manager
from matplotlib.patches import FancyBboxPatch

OUT = Path("D:/大四上实验课/artifacts/memory_research/mr-v11/20261201-factored-check-v1")
INK, BLUE, TEAL, MUTED = "#123A66", "#1E5C99", "#0C8B91", "#627893"
LINE, BG, ORANGE = "#D9E4F1", "#F3F7FC", "#BD662C"


def number(value):
    if type(value) not in (int, float) or not math.isfinite(value) or value < 0:
        raise ValueError("Invalid measured number")
    return value


def fraction(value):
    if not isinstance(value, dict) or set(value) != {"n", "d"}:
        raise ValueError("Missing fixed-denominator metric")
    if any(type(value[k]) is not int for k in ("n", "d")) or not 0 <= value["n"] <= value["d"] or value["d"] <= 0:
        raise ValueError("Invalid denominator")
    return f"{value['n']} / {value['d']}"


def load():
    source = OUT / "comparison.public.json"
    if not source.is_file():
        raise SystemExit("Final comparison is not yet saved; no placeholder chart generated")
    value = json.loads(source.read_text(encoding="utf-8"))
    data = value["metrics"]
    if data["independent_sources"] != 5 or data["source_review"] != "development_assistant":
        raise ValueError("Unexpected sources or review identity")
    if set(data["groups"]) != {"DRAFT", "BLIND"}:
        raise ValueError("Unexpected experimental groups")
    for arm in data["groups"].values():
        for key in ("repair", "valid_gaps", "qa_supported"):
            fraction(arm[key])
        for key in ("new_contradictions", "tokens", "unknown_usage_requests"):
            number(arm[key])
        if type(arm["repair_assessed"]) is not int or not 0 <= arm["repair_assessed"] <= arm["repair"]["d"]:
            raise ValueError("Invalid repair coverage")
        if type(arm["unknown_usage_requests"]) is not int:
            raise ValueError("Unknown usage coverage must be a request count")
        if arm["cost_cny"] is not None:
            number(arm["cost_cny"])
    for key in ("actual_requests", "known_tokens"):
        number(data[key])
    if data["shared_plan_cost_cny"] is not None:
        number(data["shared_plan_cost_cny"])
    return source, value, data


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=OUT / "charts/comparison-20261201-v1")
    args = parser.parse_args()
    source, value, data = load()
    prefix = args.output.resolve()
    permitted = (OUT.resolve(), Path(__file__).resolve().parents[1])
    if not any(prefix.is_relative_to(root) for root in permitted):
        raise SystemExit("Output outside assigned experiment workspace")
    paths = [prefix.with_suffix(ext) for ext in (".png", ".svg", ".json")]
    if any(p.exists() for p in paths):
        raise SystemExit("Refuse to overwrite prior chart")
    prefix.parent.mkdir(parents=True, exist_ok=True)
    font_manager.fontManager.addfont("C:/Windows/Fonts/msyh.ttc")
    plt.rcParams.update({"font.family": "Microsoft YaHei", "axes.unicode_minus": False,
                         "svg.fonttype": "none"})
    fig = plt.figure(figsize=(16, 10), dpi=180, facecolor=BG)
    ax = fig.add_axes([0, 0, 1, 1])
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    def text(x, y, s, size=15, color=INK, weight="normal", ha="left", va="center"):
        return ax.text(x, y, s, fontsize=size, color=color, weight=weight, ha=ha, va=va,
                       transform=ax.transAxes, linespacing=1.45)

    def box(x, y, w, h, color="white", edge=LINE):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.008,rounding_size=0.012",
                                  facecolor=color, edgecolor=edge, linewidth=1.1,
                                  transform=ax.transAxes))

    text(.045, .952, "知识库构建与知识沉淀机制研究 · MR11", 13, BLUE, "bold")
    text(.955, .952, "2026.12.01 / 真实开发回归", 12, MUTED, ha="right")
    text(.045, .89, "先逐问核对原文，再修订未知说明", 28, weight="bold")
    text(.045, .842, "DRAFT与BLIND：只改变回答每个问题时是否可见旧稿，其他流程保持一致", 14, MUTED)
    for x, w, title, detail in [(.05, .25, "① 共同规划问题", "两组共用原文、旧稿和问题"),
                               (.375, .25, "② 逐问独立回答", "DRAFT见旧稿 / BLIND不见旧稿"),
                               (.70, .25, "③ 相同PATCH修订", "两组都保留旧稿，只修改未知项")]:
        box(x, .716, w, .08, color="#EAF1F9", edge="#EAF1F9")
        text(x + .015, .768, title, 15, BLUE, "bold")
        text(x + .015, .735, detail, 10.5, MUTED)
    text(.337, .755, "→", 23, MUTED, ha="center")
    text(.663, .755, "→", 23, MUTED, ha="center")
    box(.05, .19, .9, .475)
    text(.075, .625, "观察指标", 15, weight="bold")
    text(.59, .632, "DRAFT", 18, BLUE, "bold", ha="center")
    text(.83, .632, "BLIND", 18, TEAL, "bold", ha="center")
    text(.59, .605, "逐问回答可见旧稿", 11, MUTED, ha="center")
    text(.83, .605, "逐问回答不见旧稿", 11, MUTED, ha="center")
    ax.plot([.075, .925], [.58, .58], color=LINE, lw=1.2)
    groups = data["groups"]
    rows = [("原有明确矛盾完整修复", "repair", "fraction"),
            ("原合理未知完整保留", "valid_gaps", "fraction"),
            ("修订后新增明确矛盾", "new_contradictions", "count"),
            ("逐问回答获得原文支持", "qa_supported", "fraction"),
            ("整组QA + PATCH已知费用", "cost_cny", "cost"),
            ("整组QA + PATCH已知token", "tokens", "count")]
    for i, (label, key, kind) in enumerate(rows):
        y = .544 - i * .059
        text(.075, y, label, 14)
        for group, x, color in (("DRAFT", .59, BLUE), ("BLIND", .83, TEAL)):
            datum = groups[group][key]
            if kind == "fraction":
                content = fraction(datum)
            elif kind == "cost":
                content = "未知" if datum is None else f"¥{datum:.6f}"
                if groups[group]["unknown_usage_requests"] > 0 and datum is not None:
                    content = "≥" + content
            else:
                content = f"{datum:,}"
            text(x, y, content, 19 if kind == "fraction" else 16,
                 ORANGE if key == "new_contradictions" and datum else color, "bold", ha="center")
        if i < len(rows) - 1:
            ax.plot([.075, .925], [y-.031, y-.031], color=LINE, lw=.6)
    plan = data["shared_plan_cost_cny"]
    plan_text = "未知" if plan is None else f"¥{plan:.6f}"
    text(.075, .214, "共享规划费用另列、全轮只计一次：" + plan_text, 11.5, MUTED)
    coverage = "、".join(f"{arm} {groups[arm]['repair_assessed']}/{groups[arm]['repair']['d']}" for arm in ("DRAFT", "BLIND"))
    text(.05, .174, "修复项已核：" + coverage + "。失败仍在固定分母中，重试不替换首请求。", 11, MUTED)
    common = value["common_completed_metrics"]
    paired_repair = " vs ".join(fraction(common[arm]["repair"]) for arm in ("DRAFT", "BLIND"))
    paired_gaps = " vs ".join(fraction(common[arm]["valid_gaps"]) for arm in ("DRAFT", "BLIND"))
    text(.05, .146, f"{value['common_completed_pairs']}组共同完成配对：修复 {paired_repair}；合理未知保留 {paired_gaps}。", 11, BLUE, "bold")
    missing = "、".join(f"{arm} {groups[arm]['unknown_usage_requests']}次" for arm in ("DRAFT", "BLIND"))
    text(.05, .118, "用量未知：" + missing + "；标≥为已知部分、总额未知。费用估算非账单，缺失修订不算节省。", 10.5, ORANGE)
    text(.05, .087, f"{data['actual_requests']:,}次请求 · {data['known_tokens']:,}已知token · 5份独立来源；每组70问来自35问题×2次重复。", 11, BLUE)
    text(.05, .058, "开发助手逐项回到原文核查；不是独立专家审核，不是Agent任务准确率，重复条目不是独立任务。", 10.5, MUTED)
    text(.05, .030, "当前是草稿形成与修订研究，未发布正式知识；逐问回答更好，不等于最终草稿或跨任务效果可靠。", 10.5, MUTED)
    fig.savefig(paths[0], dpi=180, facecolor=BG)
    fig.savefig(paths[1], facecolor=BG)
    plt.close(fig)
    paths[2].write_text(json.dumps({"source": str(source), "source_sha256": hashlib.sha256(source.read_bytes()).hexdigest(),
        "status": value["status"], "metrics": data, "files": [str(p) for p in paths[:2]],
        "visual_review": "pending explicit review", "cost_boundary": "Unknown requests are not zero; cost_cny is known portion; incomplete chains do not establish efficiency gains", "model_calls": 0}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"outputs": [str(p) for p in paths]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
