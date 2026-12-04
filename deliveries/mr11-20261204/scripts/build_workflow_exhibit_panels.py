"""Render the current classroom route from audited summaries, with an offline paired-task appendix."""
import json
from html import escape


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def table(headers, rows):
    head = "".join(f"<th scope='col'>{escape(str(v))}</th>" for v in headers)
    body = "".join("<tr>"+"".join(f"<td>{escape(str(v))}</td>" for v in row)+"</tr>" for row in rows)
    return f"<div class='scroll'><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>"


def panels(capacity):
    method = capacity.parent/"20261204-focused-method-v1"
    scores=read(method/"vk-results.public.json")
    results=read(method/"evaluator/paired-task-review.public.json")["rows"]
    card=read(method/"classroom-history.public.json")
    papers=read(capacity/"daily-paper-index.public.json")
    candidates=read(method/"candidate-review.public.json")
    c=read(capacity/"evaluator/citation-contribution.public.json")["summary"]
    src=candidates["source_checks"][0]["original_position"]
    route=f"""<section id="workflow"><h2>一条流程经验，从原文到下一次使用</h2>
    <p>原任务是核查一份清理重复问题记录的流程草稿。旧稿把“高优先级时还要做什么”写成未知。打开下面的原文和版本，就能看到这项判断经过了哪些检查。</p>
    <article><small>来源与核查</small><h3>为什么仅靠一句操作说明会漏掉例外？</h3>
    <p>普通记录先打开并点击 Mark Duplicate。紧接着的小标题是 Additional Handling for Critical Priority Problems。标题下明确写了优先级为 1 时还要把描述改为 Duplicate。把这三处放回原来的顺序，能判断这是一项附加操作。</p>
    <details><summary>查看三处已核对的原文位置</summary><p>公开流程指南 t000024，状态 {src['state_index']}，版本 <code>{src['source_version']}</code>。下列字符区间左闭右开。</p>"""
    for record in candidates["source_checks"]:
        p=record["original_position"]
        route+=f"<p><code>{p['char_start']}–{p['char_end']}</code>　{escape(record['quote'].strip())}</p>"
    route+="</details></article><article><small>形成、审核与适用</small><h3>先独立记下条件，再逐项核对旧稿</h3>"
    route+="<ol>"+"".join(f"<li>{escape(s)}</li>" for s in card["method_steps"])+"</ol>"
    route+=f"<p>卡号 <code>{escape(card['card'])}</code>。v1 草稿在正式查询中被排除，课程用户逐卡批准后生成 v2，仅限本次隔离实验。形成范例的 t000024 没有进入这次的迁移对照。</p>"
    route+=table(["同一张 v2 卡","当前任务","知识管理返回"],[["另一个指南 t000062","核查已有流程草稿","符合适用条件"],["同一指南 t000062","查询事实","排除 · 任务类型不匹配"]])
    route+="<p>缺少完整原文时应暂停相应修改。来源换版后，登记的权限、版本与依赖会重新核对；换版通知另用工程夹具验证。</p></article></section>"
    g=scores["groups"]
    rows=[]
    for arm in ("V","K"):
        a=g[arm]
        b=a["billing"]
        rows.append([arm,"28",f"{28-a['no_submission']}/28",f"{a['correct']}/28",str(a["ambiguous"]),
                     f"{a['received']}/28",f"{a['blind_notes']}/28",b["requests"],f"{b['tokens']:,}",f"{b['known_cny']:.6f}"+("＋1次未知" if b["unknown_usage"] else "")])
    vk="<section id='tasks'><h2>同一项真实任务，有卡和无卡会怎样？</h2><p>4 份开发指南、28 道配对任务，每题 V 和 K 各开一个独立会话。模型、工具、完整来源、BM25 检索和预算相同。K 多收到一张已批准卡。每题从自主读取到提交一个指定字段的最终决定。</p>"
    vk+="<figure class='outcomes'><figcaption>一组 28 个任务，最后留下什么结果？</figcaption>"
    for arm in ("V","K"):
        a = g[arm]
        blocks = [("正确",a["correct"],"#117567"),("错误",a["wrong"],"#a54834"),
                  ("歧义",a["ambiguous"],"#92680a"),("未提交",a["no_submission"],"#59687b")]
        vk+=f"<div class='band'><strong>{arm}</strong><div class='segments'>"
        for label, count, color in blocks:
            vk+=f"<span title='{label} {count}/28' style='flex:{count};background:{color}'>{count}</span>"
        vk+="</div></div>"
    vk+="<small>从左到右依次为正确、错误、范围有歧义、未提交。分数以全部任务为分母。</small></figure>"
    vk+=table(["组别","分母","有提交","正确","有歧义","收到卡","先记再看稿","实发请求","已知 token","估费（元）"],rows)
    vk+="<p>15 对两组都正确，5 对只有 K 正确，4 对只有 V 正确，4 对都未通过。两组 56 次都在同一模型轮次打开了完整原文和旧稿。后续补记证据很常见，但关键的独立观察步骤没有发生。任务接口只呈现一个待核字段，而且预先规定了局部修改范围，因此也不能把只改这个字段归因为卡片的作用。</p>"
    vk+="<article><small>看一题实际分歧 · t000062 / 第 3 题</small><h3>取最大数的规则，究竟适用于哪些计算？</h3><p>原文把“计算有多个可能答案”写成条件，并用众数举例。V 先写出通则，接着又称其他计算没有规则。K 保留了通则，并把仍未说明的范围缩到并列对象无法按数值比较的情况。两组都在读旧稿后才记下观察，所以这一例可以展示答复差异，无法证明独立核查带来了差异。</p></article>"
    vk+="<p>每组分母保留所有首尝试。V 有 1 个轮数用尽、1 个预算拒绝；K 有 3 个预算拒绝、1 个供应商请求错误。每组都包含历史开发题，本次语义评分由开发助手完成。成本依实际缓存命中、未命中及输出计价，未追加调用填补失败。</p>"
    labels={"correct":"正确","wrong":"错误","ambiguous":"范围有歧义","no_submission":"未提交"}
    vk+="<details><summary>展开全部 28 对任务、原稿、引用行与评分</summary>"
    for source,idx in sorted({(r["source"],r["index"]) for r in results}):
        v,k=[next(r for r in results if (r["source"],r["index"],r["group"])==(source,idx,arm)) for arm in ("V","K")]
        vk+=f"<details><summary>{source} · 第 {idx+1} 题　V {labels[v['status']]} ／ K {labels[k['status']]}</summary><p>旧稿　{escape(v['original_entry'])}</p>"
        for r in (v,k):
            vk+=f"<p><strong>{r['group']} · {labels[r['status']]}</strong>　{escape(r['reason'])}</p><p lang='en'>{escape(r['final_entry'] or '未产生最终答复')}</p><small>引用行 {escape(str(r['source_lines']))}　·　{escape(r['task_id'])}</small>"
        vk+="</details>"
    vk+="</details></section>"
    paper=f"""<section id='papers'><h2>哪些成果确实借用了论文方法？</h2><p>从 10 月 5 日到 12 月 4 日，按本地论文笔记及对应验收文件，能追溯 {papers['indexed_dates']} 个不同日期的 {len(papers['records'])} 项工作。包括工程配套和跨日补验。另有 {len(papers['without_indexed_pair'])} 个日期，现有索引无法同时给出论文与对应实施证据。</p>
    <p>以今天为例，重新检索了 ALCE 的引用质量评估。检查每条说法后，再试着拿掉一处引用：剩余材料是否仍充分？这处引用单独是否有用？五份指南两组各取五条说法，CAP6 的 {c['CAP6']['citations']} 个引用中有 {c['CAP6']['noncontributing']} 个无额外贡献，CAP24 的 {c['CAP24']['citations']} 个中有 {c['CAP24']['noncontributing']} 个。样本按固定位置事后选取。<a href='https://aclanthology.org/2023.emnlp-main.398/'>ALCE 原文</a></p>
    <details><summary>按日期看论文、实际改动、验证类型与依据</summary>"""
    paper+=table(["项目日期","论文或阶段","项目实际采用及结果","验证类型"],[[r["date"],r["title"],r["method"],r["status"]] for r in papers["records"]])
    paper+="<p>尚未建立配对的日期　"+"、".join(papers["without_indexed_pair"])+"。这些日期也可能有展示或其他工程工作。</p></details></section>"
    return route,vk,paper

