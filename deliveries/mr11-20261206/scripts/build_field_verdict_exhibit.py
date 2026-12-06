"""Build the December 6 offline review and index from archived results."""

import hashlib
import json
from html import escape

from run_field_verdict import OUT, PRIOR_OUT, ROOT, read, tasks

NAME = "知识库构建与知识沉淀机制研究.html"
DOCS = ROOT / "docs/memory-research-mr11"
DEST = ROOT / "artifacts/classroom/20261206" / NAME
PREVIOUS = ROOT / "artifacts/classroom/20261205" / NAME
GRADE = {"S": "原文支持", "A": "范围歧义", "C": "与原文矛盾", "M": "缺少输入"}
ACTION = {"pass": "通过", "return": "退回", "hold": "待核", "none": "缺少输入"}


def history():
    h = read(PRIOR_OUT / "daily-paper-index.public.json")
    refs = [
        (DOCS / (name + "-20261206.md")).relative_to(ROOT).as_posix()
        for name in ["protocol", "results"]
    ]
    row = {
        "date": "20261206",
        "title": "FEVER",
        "method": "在写回前核查最终字段。两处明确矛盾均退回，19 条正确字段中有 4 条误拦。",
        "status": "固定开发字段上的真实模型核查",
        "refs": refs,
        "digests": [hashlib.sha256((ROOT / p).read_bytes()).hexdigest() for p in refs],
    }
    h["records"].append(row)
    h["period"][1] = "2026-12-06"
    h["indexed_dates"] = len({r["date"] for r in h["records"]})
    (OUT / "daily-paper-index.public.json").write_text(
        json.dumps(h, ensure_ascii=False, indent=2), encoding="utf8"
    )
    return row


def render(rows, summary):
    counts = summary["action"]
    section = """<section id="verdict"><small>12 月 6 日 · 固定历史字段的真实模型核查</small>
<h2>再核查一次，哪些文字还能写回？</h2>
<p>昨天，模型读对了统计范围，却保留了错误的旧句。今天把即将保存的字段直接交给模型，要求它对照完整指南，指出原文支持、反驳或证据不足，并给出行号。下表展示这一决定会怎样改变同一批记录的去向。</p>
<div class="scroll"><table><thead><tr><th>字段原有质量</th><th>直接通过</th><th>加核查后通过</th><th>退回</th><th>待核</th></tr></thead><tbody>"""
    for g in "SAC":
        c = counts[g]
        section += f"<tr><th scope='row'>{GRADE[g]}</th><td>{summary['baseline'][g]['pass']}</td><td>{c.get('pass', 0)}</td><td>{c.get('return', 0)}</td><td>{c.get('hold', 0)}</td></tr>"
    section += """</tbody></table></div><p>原计划 28 个位置，上游缺失 1 项。两处明确矛盾都被退回，但 19 条正确字段有 4 条也被拦下。事前最多容许 1 条误拦，因此保留现有默认写回规则。</p>
<h3>两条记录，看看核查如何判断</h3><div class="pair05"><article><b>拦对 · 工单的统计范围</b><p>原文要求在带指定标签的问题中找出分配问题最多和最少的用户。旧字段却说统计范围未知。核查引用第 45、48 行，建议退回。</p></article><article><b>拦错 · 投资标签由谁提供</b><p>“使用给定的标签”只说明拿哪个标签筛选。核查引用第 38、46 行，进一步断定由任务提供，误拦了原本应当保留的具体疑问。</p></article></div>
<details id="verdict-records"><summary>查看全部 28 个位置的原字段、核查理由和处置</summary><label for="field-action">筛选处置</label> <select id="field-action"><option value="all">全部</option>"""
    for action, label in ACTION.items():
        section += f'<option value="{action}">{label}</option>'
    section += '</select><p id="field-count" aria-live="polite">显示 28 个位置</p>'
    excerpts = {
        "t000091-q5-LATE": (
            45,
            "Among the problems with descriptions containing the required hashtag",
            "Among 限定了参与统计的问题集合。",
        ),
        "t000062-q2-LATE": (
            39,
            "For calculations having more than one possible answer",
            "原文先给出通则，括号内再举众数的例子。",
        ),
        "t000018-q6-LATE": (
            46,
            "Identify expense lines with short descriptions containing the given hashtag.",
            "given 描述使用哪个标签，没有交代提供人。",
        ),
        "t000062-q1-LATE": (
            67,
            "Only fill the fields mentioned in the task description.",
            "原文把字段限定到任务描述。旧字段中的 beyond the task description 保留了这个条件。",
        ),
        "t000061-q7-LATE": (
            54,
            "linked to tasks (e.g., Change Request, Incident)",
            "e.g. 表示举例。没有完整清单，与不确定还有没有其他类型，是两个不同的问题。",
        ),
    }
    guides = {slot: guide for slot, guide, _ in tasks()}
    for row in rows:
        src, index, _ = row["slot"].split("-")
        section += f"""<details data-action="{row["action"]}"><summary>{src} · 第 {int(index[1:]) + 1} 题　{GRADE[row["grade"]]} → {ACTION[row["action"]]}</summary>"""
        if row["entry"]:
            section += f"""<p><b>保存字段</b>　{escape(row["entry"])}</p><p><b>历史处置理由</b>　{escape(row["prior_reason"])}</p><p><b>今日核查</b>　{escape(row["reason"])}　引用行 {escape(str(row["lines"]))}</p><p><b>历史语义复核</b>　{escape(row["reference_assessment"])}</p>"""
        else:
            section += "<p>上游网络失败，没有待核字段。</p>"
        if row["slot"] in excerpts:
            line, excerpt, explanation = excerpts[row["slot"]]
            assert line in row["lines"] and excerpt in guides[row["slot"]][str(line)]
            section += f"<blockquote lang='en'>{escape(excerpt)}</blockquote><p>原文第 {line} 行。{explanation}</p>"
        section += "</details>"
    return (
        section
        + """</details><p>新增 27 次请求、55,334 token，估费 0.059357 元。评级沿用开发助手对原文的复核。研究只登记隔离环境中的处置，修订后的质量需另测。<a href="https://aclanthology.org/N18-1074/">FEVER 论文</a></p></section>"""
    )


def main():
    row = history()
    html = PREVIOUS.read_text(encoding="utf8")
    section = render(read(OUT / "paired.public.json"), read(OUT / "summary.public.json"))
    html = html.replace("<main>", "<main>" + section, 1).replace(
        '<a href="#order">', '<a href="#verdict">写回核查</a><a href="#order">', 1
    )
    start = html.index("<section id='papers'>")
    end = html.index("</section>", start)
    index = (
        html[start:end]
        .replace("10 月 5 日到 12 月 5 日", "10 月 5 日到 12 月 6 日")
        .replace("37 个不同日期的 39 项", "38 个不同日期的 40 项")
    )
    anchor = "</tbody>" if "</tbody>" in index else "</table>"
    pos = index.rindex(anchor)
    tr = (
        "<tr>"
        + "".join(f"<td>{escape(row[k])}</td>" for k in ["date", "title", "method", "status"])
        + "</tr>"
    )
    html = html[:start] + index[:pos] + tr + index[pos:] + html[end:]
    html = html.replace(
        "</html>",
        """<script>document.querySelector('#field-action').addEventListener('change',e=>{
        let n=0; for(const row of document.querySelectorAll('[data-action]')){
        row.hidden=e.target.value!=='all' && e.target.value!==row.dataset.action; if(!row.hidden)n++;
        }document.querySelector('#field-count').textContent='显示 '+n+' 个位置'; });</script></html>""",
        1,
    )
    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text(html, encoding="utf8")


if __name__ == "__main__":
    main()
