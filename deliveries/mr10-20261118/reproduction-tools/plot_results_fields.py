"""Plot completed MR10 v2 public results; refuse missing data and existing output.

Run only after summary.public.json has been produced. This script does not call
models, evaluate answers, read runtime archives, or modify source artifacts.
"""

from __future__ import annotations

import json
import math
from pathlib import Path
from statistics import median


SOURCE_DIRECTORY = Path(
    r"D:\大四上实验课\artifacts\memory_research\mr-v10\20261118-fields"
)
ARMS = ("MIXED", "OBSERVATION")
COLORS = {"MIXED": "#3165A5", "OBSERVATION": "#E18A42"}
LABELS = {"MIXED": "MIXED\n动作与原文共同检索", "OBSERVATION": "OBSERVATION\n仅页面原文检索"}
INK = "#18334E"
MUTED = "#64768B"
LINE = "#E0E7EF"


def read_public(filename):
    if filename not in {"summary.public.json", "packing.public.json"}:
        raise ValueError("Only the two fixed public artifacts may be read")
    target = SOURCE_DIRECTORY / filename
    current = SOURCE_DIRECTORY.anchor
    for part in target.parts[1:]:
        current = Path(current) / part
        if current.is_symlink() or getattr(current, "is_junction", lambda: False)():
            raise ValueError(f"Linked input path is not accepted: {filename}")
    if not target.is_file():
        raise FileNotFoundError(f"Results are not ready: {target}")
    if target.stat().st_size > 8_000_000:
        raise ValueError(f"Public artifact is too large: {filename}")
    with target.open("rb") as source:
        raw = source.read(8_000_001)
    if len(raw) > 8_000_000:
        raise ValueError(f"Public artifact grew beyond its size limit: {filename}")
    value = json.loads(raw.decode("utf-8"))
    if not isinstance(value, dict):
        raise ValueError(f"Expected a public JSON object: {filename}")
    return value


def number(value):
    return type(value) in (int, float) and math.isfinite(value)


def nonnegative(value):
    return number(value) and value >= 0


def validate_data(summary, packing):
    """Require every planned slot and exactly the frozen 32-task packing cohort."""
    if summary.get("unique_tasks") != 32 or summary.get("task_result_rows") != 128:
        raise ValueError("The full 32-task, two-arm, two-repeat summary is not ready")
    groups = summary.get("groups")
    if not isinstance(groups, dict) or set(groups) != set(ARMS):
        raise ValueError("Unexpected comparison groups")
    for arm in ARMS:
        group = groups[arm]
        if (not isinstance(group, dict) or group.get("unique_tasks") != 32
                or group.get("repeats") != 2 or group.get("denominator") != 64):
            raise ValueError(f"Unexpected denominator for {arm}")
        repeats = group.get("per_repeat")
        if (not isinstance(repeats, dict) or set(repeats) != {"1", "2"}
                or any(type(count) is not int or not 0 <= count <= 32
                       for count in repeats.values())):
            raise ValueError(f"Invalid per-repeat results for {arm}")
        if group.get("correct") != sum(repeats.values()):
            raise ValueError(f"Total and per-repeat results disagree for {arm}")
        statuses = group.get("statuses")
        if (not isinstance(statuses, dict)
                or any(type(count) is not int or count < 0 for count in statuses.values())
                or sum(statuses.values()) != 64 or statuses.get("not_run", 0)):
            raise ValueError(f"Not all 64 planned slots have an actual attempt for {arm}")
        if not nonnegative(group.get("elapsed_seconds")):
            raise ValueError(f"Request elapsed time is unavailable for {arm}")

    interval = summary.get("task_cluster_95_interval")
    difference = summary.get("mean_accuracy_difference")
    expected = (groups["OBSERVATION"]["correct"] - groups["MIXED"]["correct"]) / 64
    if not number(difference) or not math.isclose(difference, expected, abs_tol=1e-10):
        raise ValueError("Mean accuracy difference does not match saved results")
    if (not isinstance(interval, list) or len(interval) != 2
            or any(not number(value) or not -1 <= value <= 1 for value in interval)
            or interval[0] > interval[1]):
        raise ValueError("Task-cluster confidence interval is missing or invalid")

    rows = packing.get("records")
    if not isinstance(rows, list) or len(rows) != 64:
        raise ValueError("Expected 64 frozen packing observations")
    seen, tasks = set(), {arm: set() for arm in ARMS}
    for row in rows:
        if not isinstance(row, dict) or row.get("arm") not in ARMS:
            raise ValueError("Invalid packing observation")
        key = (row.get("task_id"), row["arm"])
        if not isinstance(key[0], str) or key in seen:
            raise ValueError("Missing or duplicate packing task")
        seen.add(key)
        tasks[row["arm"]].add(key[0])
        if (type(row.get("packet_bytes")) is not int
                or not 0 < row["packet_bytes"] <= 24_000
                or not nonnegative(row.get("retrieval_seconds"))):
            raise ValueError("Invalid packet size or preparation timing")
    if len(tasks["MIXED"]) != 32 or tasks["MIXED"] != tasks["OBSERVATION"]:
        raise ValueError("Packing cohorts differ between groups")


def billing_values(group):
    """Unknown billing never becomes a zero-height value."""
    billing = group.get("peak_estimate_cny")
    if not isinstance(billing, dict):
        billing = {}
    known = billing.get("known_requests")
    unknown = billing.get("unknown_requests")
    total = billing.get("normalized_peak_cny")
    partial = billing.get("known_part_normalized_peak_cny")
    full = (type(known) is int and known > 0 and type(unknown) is int
            and unknown == 0 and nonnegative(total))
    hit = billing.get("known_part_cache_hit_tokens")
    miss = billing.get("known_part_cache_miss_tokens")
    input_tokens = hit + miss if nonnegative(hit) and nonnegative(miss) else None
    return {
        "complete": full,
        "total": total if full else None,
        "known_cost": partial if nonnegative(partial) else None,
        "input_tokens": input_tokens,
        "unknown": str(unknown) if type(unknown) is int and unknown >= 0 else "未记录",
    }


def style_axis(axis, title, subtitle, ylabel):
    axis.set_facecolor("white")
    axis.set_title(title, loc="left", fontsize=13, fontweight="bold", color=INK, pad=29)
    axis.text(0, 1.035, subtitle, transform=axis.transAxes, color=MUTED, fontsize=9)
    axis.set_ylabel(ylabel, fontsize=9, color=MUTED, labelpad=9)
    axis.spines[["top", "right", "left"]].set_visible(False)
    axis.spines["bottom"].set_color(LINE)
    axis.tick_params(axis="both", which="both", length=0, labelsize=9, colors=MUTED)
    axis.tick_params(axis="x", pad=8)
    axis.yaxis.grid(True, color=LINE, linewidth=0.7, alpha=0.8)
    axis.set_axisbelow(True)


def value_bars(axis, values, formatter, *, partial=False):
    """Plot observed values only; absent values get text without fabricated bars."""
    finite = [value for value in values if nonnegative(value)]
    ceiling = max(finite) * 1.28 if finite and max(finite) > 0 else 1
    axis.set_ylim(0, ceiling)
    axis.set_xticks(range(2), [LABELS[arm] for arm in ARMS])
    axis.set_xlim(-0.6, 1.6)
    for index, (arm, value) in enumerate(zip(ARMS, values)):
        if not nonnegative(value):
            axis.text(index, ceiling * .07, "未知", ha="center", color=MUTED,
                      fontsize=12, fontweight="bold")
            continue
        axis.bar(index, value, width=.44, color=COLORS[arm], edgecolor=COLORS[arm],
                 alpha=.30 if partial else .9, hatch="///" if partial else None,
                 linewidth=1.1, zorder=3)
        axis.text(index, value + ceiling * .035, formatter(value), ha="center",
                  va="bottom", color=INK, fontsize=11, fontweight="bold")


def main():
    output = SOURCE_DIRECTORY / "figures"
    if output.exists() or output.is_symlink():
        raise FileExistsError(f"Refusing to overwrite existing output directory: {output}")
    summary = read_public("summary.public.json")
    packing = read_public("packing.public.json")
    validate_data(summary, packing)

    # Import plotting tools only after data validation; no model/runtime modules.
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    from matplotlib import font_manager
    from matplotlib.patches import Patch
    from matplotlib.ticker import MaxNLocator, PercentFormatter

    font = font_manager.findfont(
        font_manager.FontProperties(family="Microsoft YaHei"), fallback_to_default=False,
    )
    font_manager.fontManager.addfont(font)
    plt.rcParams.update({
        "font.family": "Microsoft YaHei", "font.size": 10,
        "axes.unicode_minus": False, "figure.facecolor": "white",
        "savefig.facecolor": "white", "pdf.fonttype": 42, "ps.fonttype": 42,
        "svg.fonttype": "path", "axes.titleweight": "bold",
    })
    groups = summary["groups"]
    billing = {arm: billing_values(groups[arm]) for arm in ARMS}
    complete_cost = all(billing[arm]["complete"] for arm in ARMS)
    fig = plt.figure(figsize=(14.4, 10.3))
    grid = fig.add_gridspec(2, 2, left=.075, right=.965, top=.81, bottom=.22,
                          hspace=.55, wspace=.28)
    axes = [fig.add_subplot(grid[row, column]) for row in range(2) for column in range(2)]
    fig.text(.075, .953, "MR10  /  WORKFLOW MEMORY", fontsize=10, color=MUTED,
             fontweight="bold")
    fig.text(.075, .911, "仅页面原文检索：流程经验检索对照", fontsize=23,
             fontweight="bold", color=INK)
    fig.text(.075, .874, "LongMemEval-V2 · 32 道既用开发题 · 每组重复 2 次 · 同为 24,000 字节证据包",
             fontsize=11, color=MUTED)
    fig.legend([Patch(facecolor=COLORS[arm]) for arm in ARMS],
               ["MIXED  动作与原文共同检索", "OBSERVATION  仅页面原文检索"],
               loc="upper right", bbox_to_anchor=(.97, .963), frameon=False,
               ncol=2, fontsize=10, handlelength=1.3, columnspacing=1.7)

    accuracy = axes[0]
    style_axis(accuracy, "A  每次重复的正确率", "每根柱均为 32 题；首次请求，失败仍计入分母", "正确率")
    for index, arm in enumerate(ARMS):
        positions = [repeat + (index - .5) * .31 for repeat in (0, 1)]
        counts = [groups[arm]["per_repeat"][str(repeat)] for repeat in (1, 2)]
        values = [count / 32 for count in counts]
        accuracy.bar(positions, values, width=.28, color=COLORS[arm], alpha=.94, zorder=3)
        for position, value, count in zip(positions, values, counts):
            accuracy.text(position, value + .025, f"{count}/32\n{value:.1%}",
                          ha="center", va="bottom", fontsize=10, color=INK,
                          linespacing=1.45, fontweight="bold")
    accuracy.set_xticks([0, 1], ["第 1 次", "第 2 次"])
    accuracy.set_ylim(0, 1.15)
    accuracy.set_yticks([0, .25, .5, .75, 1])
    accuracy.yaxis.set_major_formatter(PercentFormatter(1))

    cost = axes[1]
    cost_subtitle = ("全部已知请求 · 统一峰价估算，不是实际账单" if complete_cost else
                     "仅已知计费部分 · 斜线表示部分值，完整费用未知")
    style_axis(cost, "B  费用估算", cost_subtitle, "人民币 / 元")
    cost_values = [billing[arm]["total" if complete_cost else "known_cost"] for arm in ARMS]
    value_bars(cost, cost_values, lambda value: f"¥ {value:.4f}", partial=not complete_cost)
    if not complete_cost:
        cost.text(.5, -.22,
                  "计费未知请求：" + "  ·  ".join(f"{arm} {billing[arm]['unknown']}" for arm in ARMS),
                  transform=cost.transAxes, ha="center", color=MUTED, fontsize=8.5)

    inputs = axes[2]
    style_axis(inputs, "C  输入 token", "缓存命中 + 未命中；含重试，仅已知计费请求", "输入 token / 千")
    input_values = [billing[arm]["input_tokens"] for arm in ARMS]
    value_bars(inputs, [value / 1000 if value is not None else None for value in input_values],
               lambda value: f"{value:,.1f}k", partial=not complete_cost)
    inputs.text(.5, -.22,
                "计费信息完整" if complete_cost else "未知请求未计入；不能据部分值断言总体 token 节省",
                transform=inputs.transAxes, ha="center", color=MUTED, fontsize=8.5)

    elapsed = axes[3]
    style_axis(elapsed, "D  读者请求累计耗时", "同一组全部实际请求之和，含失败和重试", "累计秒数")
    value_bars(elapsed, [groups[arm]["elapsed_seconds"] for arm in ARMS],
               lambda value: f"{value:,.1f} s")
    elapsed.yaxis.set_major_locator(MaxNLocator(nbins=5))
    elapsed.text(.5, -.22, "累计请求耗时不等于并发墙钟时间；不含建库和本地检索",
                 transform=elapsed.transAxes, ha="center", color=MUTED, fontsize=8.5)

    difference = summary["mean_accuracy_difference"] * 100
    low, high = [value * 100 for value in summary["task_cluster_95_interval"]]
    fig.text(.075, .151,
             f"配对平均差（OBSERVATION − MIXED）：{difference:+.2f} 个百分点"
             f"     任务簇重抽样 95% 区间：[{low:+.2f}, {high:+.2f}]",
             fontsize=11, color=INK, fontweight="bold")
    details = []
    for arm in ARMS:
        rows = [row for row in packing["records"] if row["arm"] == arm]
        details.append(f"{arm} 包中位数 {median(row['packet_bytes'] for row in rows):,.0f} B"
                       f" / 本地检索 {sum(row['retrieval_seconds'] for row in rows):.3f} s")
    fig.text(.075, .116, "准备阶段（各 32 问、一次装包）：" + "；".join(details),
             fontsize=8.8, color=MUTED)
    fig.text(.075, .080, "两次重复不是 64 道独立题。区间仅对应正确率差，未提供费用或耗时的置信区间。",
             fontsize=9, color=MUTED)
    fig.text(.075, .054, "旧开发回归 · 受限文本 context gathering · 非完整 Agent 成功率 · 不据此宣称稳定提升",
             fontsize=9, color=MUTED)
    fig.text(.965, .025, "20261118-fields  |  来源：公开 summary 与 packing",
             fontsize=8, color=MUTED, ha="right")

    # Validate drawing before claiming the output directory. Never overwrite files.
    fig.canvas.draw()
    output.mkdir(exist_ok=False)
    try:
        for extension in ("png", "pdf", "svg"):
            target = output / f"result.{extension}"
            with target.open("xb") as destination:
                fig.savefig(destination, format=extension, dpi=240)
            print(target)
    finally:
        plt.close(fig)


if __name__ == "__main__":
    main()
