"""Create the 12/05 classroom edition without updating prior editions."""

from html import escape as e
from pathlib import Path
import hashlib
import json

from build_classroom_showcase import build

ROOT = Path(__file__).resolve().parents[1]
BASE = ROOT / "artifacts/memory_research/mr-v11"
RUN = BASE / "20261205-observation-order-v1"
OLD = BASE / "20261204-reference-capacity-v1"
DEST = ROOT / "artifacts/classroom/20261205/知识库构建与知识沉淀机制研究.html"
LABEL = {"S": "原文支持", "A": "范围歧义", "C": "与原文矛盾", "M": "缺失"}
GROUP = {"EARLY": "提前看旧稿", "LATE": "延后看旧稿"}
PAPER = "https://proceedings.mlr.press/v235/kim24y.html"


def read(p):
    return json.loads(p.read_text(encoding="utf-8-sig"))


def history():
    h = read(OLD / "daily-paper-index.public.json")
    refs = [
        "docs/memory-research-mr11/protocol-20261205.md",
        "docs/memory-research-mr11/results-20261205.md",
    ]
    record = {
        "date": "20261205",
        "title": "LLMCompiler",
        "status": "真实两阶段开发对照",
        "method": "前序笔记合法后再派发最终判断。两组最终各 19/28，延后提供旧稿未减少已知矛盾。",
        "refs": refs,
        "digests": [hashlib.sha256((ROOT / f).read_bytes()).hexdigest() for f in refs],
    }
    h["records"].append(record)
    h["indexed_dates"] = len({r["date"] for r in h["records"]})
    h["period"][1] = "2026-12-05"
    with (RUN / "daily-paper-index.public.json").open("w", encoding="utf-8") as fd:
        json.dump(h, fd, ensure_ascii=False, indent=2)
    return h


def detail(record):
    label = GROUP[record["arm"]]
    if "final" not in record:
        return f"<div class='side'><b>{label}</b><p>首阶段网络失败，未执行最终判定。</p></div>"
    note = record["note"]
    final = record["final"]
    action = {"keep": "保留", "revise": "修订"}[record["decision"]]
    return f"""<div class='side'><h3>{label}</h3>
    <small>笔记 · {LABEL[record["note_grade"]]}</small>
    <p>{e(note["known"])} {e(note["gap"])}</p><small>引用行 {e(str(note["lines"]))}</small>
    <p><b>决定 · {action}</b><br>{e(final["reason"])}</p>
    <small>保存的字段 · {LABEL[record["final_grade"]]}</small>
    <p>{e(record["saved_entry"])}</p><small>引用行 {e(str(final["lines"]))}</small></div>"""


def panel():
    rows = read(RUN / "evaluator/paired-review.public.json")
    idx = {(r["source"], r["index"], r["arm"]): r for r in rows}
    score = read(RUN / "summary.public.json")
    h = history()
    cases = [
        (
            "t000091",
            5,
            "理由判断正确，旧字段却被原样保留",
            "第 45 行用 Among 限定了统计范围。两组的理由均承认只比较带指定标签的问题。动作却是 keep，原先质疑统计范围的句子仍留在稿内。",
        ),
        (
            "t000062",
            2,
            "原文给出通则，笔记将它缩成特例",
            "第 39 行说的是计算有多个可能答案时取最大数。两组都看到了 such as 后面的例子，然后在笔记里否认其他计算也有规则。错误从笔记传到了最终决定。",
        ),
        (
            "t000062",
            4,
            "一次有效修订，将未知缩到操作次序",
            "第 61 行写明任务可能要求一种或多种操作。旧稿把同时使用多个操作列为未知。两组均改写，只保留如何组合这些操作的疑问。",
        ),
    ]
    excerpts = [
        "Among the problems with descriptions containing the required hashtag",
        "For calculations having more than one possible answer (such as 'mode' or 'most frequent' values), we consider the greatest number as the value or information.",
        "Depending on the task requirements, you may need to perform one or more of the following",
    ]
    featured = {(src, i) for src, i, _, _ in cases}
    cases.extend(
        (src, i, f"{src} · 第 {i + 1} 题", "")
        for src, i in sorted({(r["source"], r["index"]) for r in rows} - featured)
    )
    section = """<section id='order'><small>2026 年 12 月 5 日　·　真实请求回放</small>
    <h2>把旧稿晚给一步，能少存一条错误吗？</h2>
    <p>昨天，拿到方法卡的 28 个任务都把原文和旧稿同时打开。今天，让程序在两组都先收一份有引用的笔记。两组唯一差别是写笔记时能否看到旧字段。随后都读完整原文、笔记和旧字段，再决定保留或修订。</p>
    <div class='grid'><div class='card'><b>27 / 28</b>延后组实际形成独立笔记<p>另一次遇到网络失败。</p></div>
    <div class='card'><b>19 / 28</b>两组最终各有 19 项获支持<p>共同完成的 26 题，获支持的 18 题完全相同。</p></div>
    <div class='card'><b>0 / 2</b>两组修复原有明确矛盾的数量<p>顺序可验证，字段纠错仍有障碍。</p></div></div>
    <h3>逐题看笔记、理由和实际留下的文字</h3><label for='case05'>选择一组真实记录</label><select id='case05'>"""
    for pos, (_, _, label, _) in enumerate(cases):
        section += f"<option value='{pos}'>{e(label)}</option>"
    section += "</select>"
    for pos, (src, i, title, desc) in enumerate(cases):
        left, right = [idx[src, i, a] for a in GROUP]
        quote = (
            f"<blockquote lang='en'>{e(excerpts[pos])}</blockquote>" if pos < len(excerpts) else ""
        )
        hide = "hidden" if pos else ""
        section += f"""<article data-case='{pos}' {hide}><small>{src} · 第 {i + 1} 题</small>
        <h3>{e(title)}</h3><p>{e(desc or right["final_assessment"])}</p>{quote}
        <details><summary>展开两组实际答复</summary><p><b>原字段</b>　{e(left["original"])}</p>
        <div class='pair05'>{detail(left)}{detail(right)}</div></details></article>"""
    section += "<details><summary>展开分组指标、费用和论文依据</summary><div class='scroll'><table><tr><th>组别</th><th>笔记获支持</th><th>字段获支持</th><th>原未知保留</th><th>实际请求</th><th>已知 token</th><th>部分估费</th></tr>"
    for arm, label in GROUP.items():
        group = score["groups"][arm]
        cost = group["billing"]
        section += f"<tr><td>{label}</td><td>{group['note']['S']}/28</td><td>{group['final']['S']}/28</td><td>{group['old_supported_kept']}/19</td><td>{cost['requests']}</td><td>{cost['tokens']:,}</td><td>{cost['known_cny']:.6f} 元</td></tr>"
    section += f"""</table></div><p>四份历史开发指南，每题每组一次。每组有一次首阶段网络失败，用量未知，相关第二阶段跳过。开发助手按原文分阶段复核，缺少独立人审。实验使用固定两阶段流程，未调用批准卡。结果只比较旧字段出现时机。</p>
    <p>LLMCompiler 的 §3.2 说明如何在依赖满足后把真实前序输出交给下一步。本项目据此检查笔记引用是否合法，随后才发出最终请求。论文链接　<a href='{PAPER}'>ICML 2024 原文</a></p>
    <p>截至 12 月 5 日，论文或研究协议与实施对应的记录有 {len(h["records"])} 项，覆盖 {h["indexed_dates"]} 个项目日期。完整索引见下方。</p></details></section>"""
    return section


def main():
    html = build().replace("<main>", "<main>" + panel())
    html = html.replace(
        '<a href="#workflow">', '<a href="#order">12.05 顺序实验</a><a href="#workflow">'
    )
    start = html.index("<section id='papers'>")
    end = html.index("</section>", start)
    part = (
        html[start:end]
        .replace("10 月 5 日到 12 月 4 日", "10 月 5 日到 12 月 5 日")
        .replace("36 个不同日期的 38 项", "37 个不同日期的 39 项")
    )
    record = read(RUN / "daily-paper-index.public.json")["records"][-1]
    tr = (
        "<tr>"
        + "".join(f"<td>{e(record[k])}</td>" for k in ["date", "title", "method", "status"])
        + "</tr>"
    )
    anchor = "</tbody>" if "</tbody>" in part else "</table>"
    i = part.rindex(anchor)
    html = (
        html[:start]
        + part[:i]
        + tr
        + part[i:]
        + "<p>12 月 1 日的 CoVe 笔记明确记录复用了 11 月 30 日保存的论文和代码，并在 12 月 1 日核对版本、完成对照。11 月 30 日因此有阅读材料的线索，仍缺当天实施与验收的配对。12 月 4 日的 ALCE 也已在 11 月 26 日研究过。这些记录能证明方法被用过，不能据此计算每天首次检索新论文的完成率。</p>"
        + html[end:]
    )
    html = html.replace("以今天为例，重新检索", "12 月 4 日重新检索")
    html = html.replace(
        "</style>",
        """#case05{color:#1a3953;font:inherit;padding:9px 12px;border:1px solid #91a8bc;background:#fff;display:block;border-radius:6px;width:100%;margin:4px 0}.pair05{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,260px),1fr));gap:22px}.side{border-top:3px solid #278377;padding:10px 0;overflow-wrap:anywhere}#order>h3{margin-top:20px}@media(max-width:460px){header h1{font-size:6.2vw}#order h2{text-wrap:balance}}</style>""",
    )
    html = html.replace(
        "</html>",
        """<script>document.querySelector('#case05').addEventListener('change',event=>{for(const row of document.querySelectorAll('article[data-case]'))row.hidden=row.dataset.case!==event.target.value})</script></html>""",
    )
    DEST.parent.mkdir(parents=True, exist_ok=True)
    DEST.write_text(html, encoding="utf-8")


if __name__ == "__main__":
    main()
