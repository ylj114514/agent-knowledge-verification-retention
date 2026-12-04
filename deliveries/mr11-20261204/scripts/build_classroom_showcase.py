"""Build one offline classroom exhibit from curated evidence and versioned reports."""
from __future__ import annotations

import argparse
from html import escape
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
RUN = ROOT / "artifacts/memory_research/mr-v11/20261204-reference-capacity-v1"
TARGET = ROOT / "artifacts/classroom/20261204/知识库构建与知识沉淀机制研究.html"


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def report_index():
    docs = ROOT / "docs"
    paths = {docs / f for f in ("experiment-stage2.md", "rag-quality-report.md",
             "verification-acceptance.md", "knowledge-retention-acceptance.md", "research-next-acceptance.md",
             "public-benchmark-acceptance.md", "public-iteration-acceptance.md",
             "memory-research-mr8/README.md", "classroom-bupt-v1/weekly-index.md")}
    for pattern in ("**/*acceptance*.md", "**/results*.md", "**/final-delivery*.md", "**/final-cases.md",
                    "memory-research-mr*/failure-analysis*.md"):
        paths.update(docs.glob(pattern))
    paths.update((ROOT / "artifacts/heartbeat").glob("*/*/results.md"))
    rows = []
    for path in sorted(paths):
        if not path.is_file():
            continue
        raw = path.read_text(encoding="utf-8-sig")
        blocks = [b.strip() for b in re.split(r"\n\s*\n", raw.strip())]
        title = next((line.lstrip("# ") for line in raw.splitlines() if line.startswith("# ")), path.stem)
        excerpts = []
        for block in blocks:
            if block.startswith(("#", "|", "!", "```", "<", "[", "-", "* ", "http")):
                continue
            clean = re.sub(r"!?\[([^\]]*)\]\([^)]+\)", r"\1", block).replace("`", "").replace("**", "")
            if len(clean) < 22 or re.search(r"[A-Za-z]:[\\/]|api[_-]?key|秘密|密钥", clean, re.I):
                continue
            excerpts.append(clean[:400] + ("…" if len(clean) > 400 else ""))
            if len(excerpts) == 2:
                break
        rows.append(f"<details><summary>{escape(title)}</summary><p>{'</p><p>'.join(escape(x) for x in excerpts)}</p><code>{escape(path.relative_to(ROOT).as_posix())}</code></details>")
    return rows


def build():
    r = read(RUN / "replay.public.json")["rows"]
    recovered = sum(x["CAP6"] != x["CAP24"] for x in r)
    stage = RUN / "formation.public.json"
    live = "新配对尚无完整结项数据。"
    if stage.exists():
        data = read(stage)
        live = "<table><tr><th>新配对 · 每组70问、10个修订槽</th><th>问答绑定</th><th>最终稿绑定</th><th>实际请求</th><th>已知 token</th></tr>"
        for group, value in data["groups"].items():
            live += (f"<tr><td>{escape(group)}</td><td>{value['qa_bound']}/70</td><td>{value['final_bound']}/10</td>"
                     f"<td>{value['actual_requests']}</td><td>{value['known_tokens']:,}</td></tr>")
        live += "</table>"
    review = RUN / "semantic-summary.public.json"
    if review.exists():
        scored = read(review)
        live += "<p>" + escape(scored["classroom_caption"]) + "</p>"
    appendix = report_index()
    html = TEMPLATE.replace("{{INDEX}}", "\n".join(appendix)).replace("{{COUNT}}", str(len(appendix)))
    from build_workflow_exhibit_panels import panels
    route, tasks, papers = panels(RUN)
    html = html.replace('<a href="#route">现场演示路线</a>', '<a href="#workflow">流程案例</a><a href="#tasks">V/K 对照</a><a href="#papers">论文记录</a><a href="#route">早期案例</a>')
    html = html.replace('<main><section id="route">', '<main>'+route+tasks+papers+'<section id="route">')
    html = html.replace("</style>", ".outcomes{margin:16px 0;padding:16px 20px;background:white;border:1px solid #cad6df;border-radius:9px}.outcomes figcaption{font-weight:700;color:#183e60}.band,.segments{display:flex;align-items:center}.band{gap:12px;margin:9px 0}.segments{width:100%;border-radius:4px;overflow:hidden}.segments span{text-align:center;color:#fff;line-height:26px;font-size:14px;font-weight:650;border-right:2px solid white}</style>")
    return html.replace("{{RECOVERED}}", str(recovered)).replace("{{LIVE}}", live)


TEMPLATE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>知识库构建与知识沉淀机制研究</title>
<style>
*{box-sizing:border-box}html{scroll-behavior:smooth}body{margin:0;color:#152944;background:#f2f5f8;font:16px/1.7 'Microsoft YaHei','Segoe UI',sans-serif}main,header>div,nav>div{max-width:1110px;margin:auto;padding:0 5%}header{background:#122c50;color:white;padding:44px 0 38px;border-bottom:5px solid #59b8ac}h1{font-size:clamp(27px,4.5vw,48px);line-height:1.24;margin:6px 0 14px}header p{color:#d3e2f1;max-width:850px;margin:5px 0}.authors,small{font-size:13px}nav{background:#fff;border-bottom:1px solid #c3d3e2;position:sticky;top:0;z-index:1}nav>div{display:flex;gap:22px;overflow:auto}nav a{padding:11px 0;color:#264d73;text-decoration:none;white-space:nowrap;font-weight:650}nav a:hover,nav a:focus{color:#007668;text-decoration:underline}section{scroll-margin-top:64px;margin:32px 0}h2{font-size:28px;line-height:1.35;margin:0 0 10px}h3{font-size:19px;margin:5px 0;color:#153f65}.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(100%,245px),1fr));gap:14px}.card,article,details{background:#fff;border:1px solid #ccd8e2;border-radius:9px;padding:17px 20px}.card b{font-size:28px;color:#146b67;display:block}.card p,article p{margin:5px 0}small,code,.muted{color:#476174}code{font-size:12px;overflow-wrap:anywhere}article{margin:10px 0;border-left:4px solid #6c9bb2}summary{cursor:pointer;font-weight:650;color:#19476e}details{margin:6px 0}table{border-collapse:collapse;width:100%;font-variant-numeric:tabular-nums;font-size:14px;background:#fff}th,td{padding:9px 10px;border-bottom:1px solid #dae3e9;text-align:left}th{background:#e3ecf4}blockquote{margin:10px 0;padding:10px 16px;background:#e6f2ef;color:#1b514d}input{font:inherit;width:100%;padding:10px;border:1px solid #a1b3c2;border-radius:5px;margin-bottom:8px}.scroll{overflow:auto}footer{padding:20px 0 44px}a{color:#165f82}@media(max-width:540px){header{padding:26px 0}.authors{font-size:12px}h2{font-size:23px}nav>div{gap:15px}article,details{padding:12px}th,td{padding:6px;font-size:13px}}@media print{nav,input{display:none}section,article,.card{break-inside:avoid}body{background:white}header{color:#183550;background:white}header p{color:#31485c}#archive{break-before:page}}
</style><header><div><p class="authors">课程研究展示　·　于粮嘉、孙相宇、安凯尔·海热拉</p><h1>知识库构建与知识沉淀机制研究</h1><p>一条经验怎样从原文形成，怎样判断下次能不能用，又怎样发现它已经过时？沿着实际任务、知识版本和对照结果查看证据。</p></div></header>
<nav aria-label="目录"><div><a href="#route">现场演示路线</a><a href="#results">阶段成果</a><a href="#capacity">引用容量实验</a><a href="#archive">历史附录</a></div></nav>
<main><section id="route"><h2>从一次判断走到下一次使用</h2><p>主线使用三个有独立记录的案例。财报展示资料定位，比赛表展示从错误形成候选，已发布的模拟卡展示跨会话使用和版本更新。</p>
<article><small>原始资料 → 检索证据 → 真实任务</small><h3>同一份年报里，两个研发数字回答不同的问题</h3><p>海尔智家 2024 年报第 44 页，费用化投入 10,733,830,471.53 元，加资本化投入 554,613,800.38 元，得到研发投入合计 11,288,444,271.91 元。第 201 页附注的研发费用为 10,740,112,353.47 元。核验“研发投入合计”必须读第 44 页的行名、报告期和单位。</p><p>真实核验任务 <code>task_59f88a22a2c74ca0bb0d5c719ead9e43</code> 留下了来源与页行；复杂布局的独立人工复核仍待完成。</p><small>依据　docs/verification-acceptance.md · docs/research-next-acceptance.md</small></article>
<article><small>真实错误 → 候选经验 → 适用条件</small><h3>输了五场，是否就算“输掉超过一半”？</h3><div class="scroll"><table><tr><th>原表行</th><th>负场 / 参赛场次</th><th>2 × 负场 &gt; 参赛场次</th></tr><tr><td>Merthyr</td><td>5 / 10</td><td>否</td></tr><tr><td>另两队</td><td>5 / 9、5 / 8</td><td>均为是</td></tr></table></div><p>无经验组把相对条件写成固定门槛“负场 ≥ 5”。旧规则组标签答对，解释却称没有球队超过一半。助手回查真实 CSV 后形成候选方法：把分子和本行分母绑定，保留严格大于，再统计对象。只有题目涉及逐行比例时才适用。候选仍待验证与批准。</p><small>依据　docs/memory-retention-20261030/acceptance.md</small></article>
<article><small>适用或拒绝 → 当前版本 → 来源更正</small><h3>新会话实际拿到了什么知识</h3><p>在已归档的云帆、澄光模拟资料演示中，三个新会话实际调用模型，留下四条知识读取。两条事实回查得到验证，两条方法使用仍待语义核对。澄光资料缺金额时，系统保留“证据不足”。</p><p>更正事件使相关 2024 年卡进入复核，2023 年卡继续保留。v1 至 v5 保存原版本、来源、理由与变更。四张模拟卡走程序演示审批。另一项公开 TabFact 研究中，有具体用户批准的 v2 方法，当时的批准限定于那张卡。</p><small>依据　docs/knowledge-retention-acceptance.md · docs/public-benchmark-acceptance.md</small></article>
<article><small>候选保存 → 检索排除</small><h3>一份公开工作流草稿停在哪一步</h3><p>12 月 1 日投资流程指南的 DRAFT 第一份输出，对应草稿 <code>knowledge_840ea749bbb84cbe8daf2de0163fdc49</code>。独立快照中实际保存为 v1；重启可读，正式查询排除。整批 20 个槽位中 18 份有稿，2 份原先没有成稿。正式复用还需要具体内容、适用性和发布批准。</p><small>依据　20261202-draft-intake-v1/intake.public.json</small></article></section>
<section id="results"><h2>阶段成果与实验取舍</h2><div class="grid"><div class="card"><b>6 + 4</b>六份真实年报、四份明确标注的模拟资料<p class="muted">初期索引共有 5,086 个检索片段。</p></div><div class="card"><b>18 / 20</b>十月条件选择实验，无经验组的正确数<p class="muted">旧选择 18/20，新选择 17/20。</p></div><div class="card"><b>18 / 18</b>十二月有稿候选重启后可读<p class="muted">十八份当时均以草稿排除在正式检索之外。</p></div></div>
<article><h3>资料、检索与四种 Agent 版本</h3><p>A 为基础 Agent，B 加入 RAG 读取原文，V 核验具体说法，K 在同一核验能力上读取受管理的经验。历史 B 分析和 V 核验的任务不同。10 月 5 日的 7 个开发问题涉及 3 个底层事实组、14 个初步证据区间。完整覆盖的 Recall@5 为 BM25 13/14、BGE 9/14、RRF 14/14。另一轮真实历史测试（20 个证据区间）分别为 10/20、0/20、5/20。数据划分决定这些数能回答什么问题。</p></article>
<article><h3>10 月 · 任务对照和方法采用</h3><p>公开 TabFact 固定 100 题中，公共核验基线 91/100，两阶段补查适配 94/100。补查同时增加请求和平均时长。10 月 30 日改为只比较经验选择。20 道旧开发题、60 次真实 Agent、275 次模型请求。新选择相对旧选择少 5.18% token，但两组实际接到不同经验的只有 5 题，均答对 4 题；整体少答对的那题恰好输入相同。</p><small>依据　docs/paper-reproduction-pr3/results-and-decisions.md · docs/memory-retention-20261030/acceptance.md</small></article>
<article><h3>11 月上中旬 · 证据能否取全，过期内容能否停止发送</h3><p>固定 24,000 字符预算，英语记忆检索中，分词规范化使 LongMemEval-S 历史确认子集完整找齐证据从 100/326 变为 118/326，LoCoMo 从 1,149/1,977 变为 1,323/1,977。另一个离线权限与版本回归中，重验机制移除 30/30 次过期重发，保留 36/36 次合法对照。尚未在真实在线任务验证该机制。</p><p>后续 32 道工作流旧开发题各重复两次。改用完整片段后两组为 19/64 和 17/64；另一轮把动作移出检索键后为 18/64 和 13/64。两轮总共 279 次读者模型请求，未执行完整 Agent 任务。</p><small>依据　docs/memory-research-mr9/results.md · docs/memory-research-mr10/results.md · hb-v1/20261111-01/results.md</small></article>
<article><h3>11 月下旬 · 条件、引用与局部修订</h3><p>11 月 25 日，五份指南各重复两次，单条汇总和多条规则的完整引用绑定为 2/10、5/10，54 项核查清单得到支持的却为 52、49。11 月 27 日共用明确的结构约束后，复制原句与选择编号分别绑定 6/10、9/10，原文支持分别为 45/54、40/54。完整定位和语义必须分别验收。</p><p>11 月 29 日，完整重写与只改未知项各完成 38/38 份绑定；两组对原明确矛盾的完整修复都是 0/18。局部修订阶段估费从 0.2458344 元降到 0.0964668 元，但新增两处矛盾。共享检查另计。</p></article>
<article><h3>12 月 · 旧稿对核查的干扰，以及新草稿怎样进入知识管理</h3><p>12 月 1 日，回答者看旧稿与暂不看旧稿分别有 34/70、50/70 份答复获原文支持。每组 10 个最终槽分别形成 8、10 份定位通过的稿。12 月 3 日再比较自由回答与已知/未知分栏；整答支持 50/70、47/70，范围歧义 12、3，最终定位通过 9/10、2/10。整份回答限六个引用，会让几条各自合法的说法一起被拒绝。</p><small>依据　docs/memory-research-mr11/results-20261201.md、results-20261202.md、results-20261203.md</small></article></section>
<section id="capacity"><h2>12 月 4 日 · 引用容量</h2><p>每份最多四条已知说法，每条最多六个引用。新选项允许整份最多 24 个不同引用。用完全相同的旧输出回放，旧规则 58/70、新规则 68/70，{{RECOVERED}} 个容量拒绝恢复绑定；两份网络失败原样保留。</p><div class="scroll">{{LIVE}}</div><blockquote>现场讲解时分别回答三个问题：原文能否定位？整句话是否得到原文支持？带着这条经验的新任务是否真的少犯错？每个问题需要对应的证据。</blockquote></section>
<section id="archive"><h2>历史研究附录</h2><p>{{COUNT}} 份主要验收、结果和失败分析，可按报告名称、阶段或结论筛选。展开显示归档摘要和项目内路径。</p><label for="find">筛选报告</label><input id="find" type="search" placeholder="例如：来源更正、TabFact、条件经验"><div id="items">{{INDEX}}</div><p id="empty" hidden>没有匹配的报告。</p></section><footer>课程研究组 · 原始依据、含失败的固定分母与版本记录随项目保存。</footer></main><script>const f=document.querySelector('#find');f.oninput=()=>{let n=0;for(const e of document.querySelectorAll('#items details')){e.hidden=!e.textContent.toLowerCase().includes(f.value.toLowerCase());if(!e.hidden)n++}document.querySelector('#empty').hidden=n!==0};</script></html>"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=TARGET)
    target = parser.parse_args().output
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(build(), encoding="utf-8")
