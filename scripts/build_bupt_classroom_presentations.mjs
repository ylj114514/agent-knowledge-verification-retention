import fs from "node:fs/promises";
import path from "node:path";
import sharp from "sharp";
import { createHash } from "node:crypto";
import { pathToFileURL } from "node:url";
import { Presentation, PresentationFile, FileBlob } from "@oai/artifact-tool";

// Official scores come exclusively from completed experiment artifacts.
// This builder never edits source data, labels, cards, prompts or runtime databases.
const SKILL_DIR = "C:/Users/52697/.codex/plugins/cache/openai-primary-runtime/presentations/26.905.11957/skills/presentations";
const RUNTIME = "C:/Users/52697/.cache/codex-runtimes/codex-primary-runtime/dependencies";
const PYTHON = `${RUNTIME}/python/python.exe`;
process.env.RUNTIME_NODE_MODULES ??= `${RUNTIME}/node/node_modules`;
process.env.RUNTIME_NODE ??= `${RUNTIME}/node/bin/node.exe`;
process.env.RUNTIME_PYTHON ??= PYTHON;
const args = process.argv.slice(2);
const option = (name, fallback) => args.includes(name) ? args[args.indexOf(name) + 1] : fallback;
const root = option("--root", "D:/大四上实验课");
const base = path.join(root, "artifacts/public_benchmark/pb-v2");
const outBase = option("--output-root", path.join(root, "artifacts/classroom-bupt-v1/presentation"));
const workspaceDir = option("--workspace", path.join(outBase, "private-build-01"));
const finalPath = option("--output", path.join(outBase, "main-v2/知识库核验与知识沉淀研究-北邮版-v1.pptx"));
const mode=option("--mode","main");
const weeklyRevision=Number(option("--weekly-revision","1"));
const requestedWeek=option("--week",null);
const renderDir = path.join(path.dirname(finalPath), "preview");
const stagingDir = path.join(workspaceDir, ".codex-finalizer");
const load = async file => JSON.parse((await fs.readFile(path.join(base, file), "utf8")).replace(/^\uFEFF/, ""));
const roundNames = ["dev-c1-compact", "dev-c2-finalize", "dev-c3-source-packet", "dev-c4-early-final", "dev-c5-table-contract"];
const rounds = await Promise.all(roundNames.map(name => load(`${name}/summary.public.json`)));
const final = await load("final-new-test-v1/summary.public.json");
const freeze = await load("freeze.public.json");
const selection = await load("selection-decision.public.json");
const papers = await load("papers/manifest.public.json");
const all = [...rounds, final];
const totals = {
  runs: all.reduce((n, d) => n + d.records.length, 0),
  calls: all.reduce((n, d) => n + Object.values(d.by_group).reduce((a, g) => a + g.model_calls, 0), 0),
  known_tokens: all.reduce((n, d) => n + Object.values(d.by_group).reduce((a, g) => a + g.reported_tokens, 0), 0),
};
const finalV = final.by_group.V, finalK = final.by_group.K_P;
if (finalV.denominator !== 8 || finalK.denominator !== 8 || totals.runs !== 56)
  throw new Error("Unexpected final task counts: review the actual evidence before authoring.");
const finalKRecords = final.records.filter(record => record.group === "K_P");
const knowledge = {
  queries: finalKRecords.filter(r => r.actual_events.some(e => e.event_type === "knowledge_query")).length,
  provisions: finalKRecords.filter(r => r.actual_events.some(e => e.event_type === "knowledge_provision")).length,
  complete_contracts: finalKRecords.filter(r => r.knowledge_usage_v3.cards[0].steps.every(s => s.matched)).length,
  matched_steps: finalKRecords.reduce((n, r) => n + r.knowledge_usage_v3.cards[0].steps.filter(s => s.matched).length, 0),
  pending: finalKRecords.filter(r => r.knowledge_usage_v3.outcome === "needs_human_review").length,
};
const example = rounds[4].records.find(r => r.group === "K_P" && r.public_task.statement.includes("puerto rico"));
const exampleRead = example.actual_events.find(e => e.name === "read_table").result;
const exampleCompareEvent = example.actual_events.find(e => e.name === "table_operation" && e.arguments.operation === "compare");
const errorV = final.records.find(r => r.group === "V" && r.public_task.table_id === "2-17100961-8.html.csv");
const errorK = final.records.find(r => r.group === "K_P" && r.public_task.table_id === "2-17100961-8.html.csv");
const errorRead = errorK.actual_events.find(e => e.name === "read_table").result;
const globalMinRows = errorRead.rows.map((row, i) => ({ row, id: errorRead.row_ids[i] })).filter(item => item.row[1] === "3");
const tennisK = final.records.find(r => r.group === "K_P" && r.public_task.table_id === "2-1612222-2.html.csv");
const formatPair = g => `${g.correct}/${g.denominator}`;
const score = g => `${(g.accuracy * 100).toFixed(1)}%`;
const { resolvePresentationFont, applyPresentationChartFont, finalizePresentation } = await import(
  pathToFileURL(path.join(SKILL_DIR, "container_tools/artifact_tool_utils.mjs")).href);
const family = resolvePresentationFont({ fontFamily: "Microsoft YaHei" });

const p = Presentation.create({ slideSize: { width: 1280, height: 720 } });
const ink = "#19324B", blue = "#003399", teal = "#BD8B29", muted = "#5D6D7E", red = "#A34032", pale = "#F2F5FA";
const nativeTables = [], nativeCharts = [], notes = [];
const official = "TabFact官方仓库固定提交2ab782ba42b5808076ac91fec846473aa5315a79，https://github.com/wenhuchen/Table-Fact-Checking。官方二元标签仅由评估器读取。本展示为固定原始小表子集，不是完整官方排行榜成绩。";
const vi = "北邮视觉规范改编版，官方标识https://vi.bupt.edu.cn/images/logo1.png，标准色https://vi.bupt.edu.cn/images/p6.jpg，RGB 0 51 153。官方PPT附件页https://news.bupt.edu.cn/info/1027/25109.htm返回412，未取得模板附件，本稿不宣称导入官方PPT。";
const templateDir = path.join(root, "artifacts/classroom-bupt-v1/template");
const logo = new Uint8Array(await fs.readFile(path.join(templateDir, "logo1.png")));
// Exact extraction of the original official illustration. No redrawing or recoloring.
const building = new Uint8Array(await sharp(await fs.readFile(path.join(templateDir, "main-building-original.png"))).extract({left:947,top:286,width:834,height:866}).png().toBuffer());
const artifact = name => path.join(base, name);
function text(s, value, left, top, width, height, fontSize = 31, color = ink, bold = false) {
 const shape = s.shapes.add({ geometry: "textbox", position:{left,top,width,height}, fill:"none", line:{fill:"none",width:0} });
 shape.text=String(value); shape.text.style={typeface:family,fontSize,color,bold,autoFit:"none",wrap:true}; return shape;
}
function brand(s, cover=false) {
 s.images.add({blob:logo,contentType:"image/png",alt:"北京邮电大学官方原始校徽与中文校名组合，保持比例",fit:"contain",position:cover?{left:83,top:55,width:341,height:90}:{left:1040,top:34,width:168,height:44.34}});
}
function slide(title,seconds,spoken,sources,footnote="") {
 const s=p.slides.add();s.background.fill="#FFFFFF"; brand(s,!title);
 if(title) text(s,title,72,35,935,82,43,blue,true);
 if(footnote) text(s,footnote,72,634,1060,54,23,muted);
 text(s,String(p.slides.items.length).padStart(2,"0"),1154,666,52,31,20,blue);
 const note=`建议用时${seconds}秒。\n${spoken}\n\n依据：${sources}\n${vi}`;
 s.speakerNotes.textFrame.setText(note);notes.push({slide:p.slides.items.length,title,seconds,spoken,sources});return s;
}
function paragraphs(s,values,top=162,step=104,size=32) { values.forEach((v,i)=>text(s,v,78,top+i*step,1110,step-12,size)); }
function table(s,values,widths,top=157,height=396,size=29) {
 const t=s.tables.add({rows:values.length,columns:values[0].length,left:72,top,width:1136,height,values,columnWidths:widths});t.styleOptions={headerRow:true,bandedRows:false};
 t.borders.assign({style:"solid",fill:"#D5DFE8",width:1});t.cells.block({row:0,column:0,rowCount:values.length,columnCount:values[0].length}).assign({textStyle:{typeface:family,fontSize:size,color:ink},margins:{left:13,right:13,top:10,bottom:10}});
 for(let r=0;r<values.length;r++)for(let c=0;c<values[0].length;c++){let cell=t.getCell(r,c);cell.fill=r===0?blue:r%2?"#FFFFFF":pale;if(r===0)cell.text.style={typeface:family,fontSize:size,bold:true,color:"#FFFFFF"};}
 nativeTables.push(p.slides.items.length);return t;
}
function chart(s,categories,series,top=164,height=370,legend=true) {
 const c=s.charts.add("bar",{position:{left:90,top,width:1100,height},categories,series,hasLegend:legend,legend:{position:"bottom",overlay:false,textStyle:{typeface:family,fontSize:25,fill:ink}},barOptions:{direction:"column",grouping:"clustered",gapWidth:90},xAxis:{textStyle:{typeface:family,fontSize:26,fill:ink},majorGridlines:null},yAxis:{min:0,max:1,majorUnit:0.25,numberFormatCode:"0%",textStyle:{typeface:family,fontSize:24,fill:muted},majorGridlines:{style:"solid",fill:"#DCE4EC",width:1}},dataLabels:{showValue:true,position:"outEnd",textStyle:{typeface:family,fontSize:25,fill:ink,bold:true}},chartFill:"#FFFFFF",plotAreaFill:"#FFFFFF"});applyPresentationChartFont(c,{fontFamily:family});nativeCharts.push(p.slides.items.length);return c;
}
if(mode === "main") {
// 1: a minimal cover, not a dashboard.
{
  const s = slide("", 15, "这轮研究继续围绕供Agent使用的知识内容。我们展示真实公开任务中的开发与退步，并把跨会话方法的读取和实际采用分开评价。", artifact("final-new-test-v1/summary.public.json"));
  text(s, "供Agent使用的知识库核验\n与知识沉淀机制研究", 83, 219, 795, 217, 55, blue, true);
  s.images.add({blob:building,contentType:"image/png",alt:"北邮VI官方西土城主楼线稿，仅裁去规范页周围文字，建筑保持比例",fit:"contain",position:{left:921,top:265,width:276,height:286}});
  text(s, "公开数据上的增量开发与冻结测试", 87, 459, 820, 56, 32, ink);
  text(s, "pb-v2 真实接口运行与完整失败记录", 87, 550, 820, 55, 28, muted);
  text(s,"课程研究汇报   北邮视觉规范改编版",87,627,820,42,21,muted);
}
// 2
{
  const s = slide("研究对象与本轮范围", 25,
    "企业年报保留为应用材料。主体是入库内容、证据使用和知识沉淀。本轮补上真实公开基准，追踪同题修改前后的变化。最终测试独立于开发，页面可运行并不说明知识已经全面可靠。",
    `${root}/AGENTS.md。桌面原两份大纲保持不变，新的展示依据本轮实际结果修订。`);
  paragraphs(s, ["知识库核验：原文、入库内容和引用能否对应。", "受管理知识：形成候选、审核发布、跨任务读取和更新。", "本轮公开验证：固定TabFact任务，同模型比较V与K。", "企业资料、历史模拟和公开能力成绩分别展示。"], 155, 107, 32);
}
// 3
{
  const s = slide("现有系统与增量架构", 25,
    "我们延续单Agent工程，模型决定下一步工具。工具保留真实来源和确定性计算，SQLite同时记录完整审计和知识卡版本。K多一个经过范围和权限检查的知识入口。旧A/B仍能访问，新研究展示页增到第11个。",
    `${root}/app.py、agent.py、benchmark_tools.py、context_projection.py、knowledge_store.py、public_iteration_ui.py。`);
  table(s, [["模块", "实际职责"], ["原始资料与索引", "中文BM25/BGE/RRF，英文独立表格检索"], ["LangGraph单Agent", "读取证据、执行有限操作、生成核验报告"], ["SQLite与知识卡", "完整审计，草稿审核，版本及来源依赖"], ["模型上下文", "结构化小表，去重表示，证据ID原文回读"], ["Streamlit", "11个入口，保留A/B/V/K与历史结果"]], [340, 796], 154, 427, 28);
}
// 4
{
  const s = slide("RAG检索与证据追溯", 25,
    "中文企业库仍使用已有三种检索。BM25靠词项匹配，BGE编码语义，RRF按排名融合。英文基准独立分词，指定原表里的完整行都可读取。给定表格的核验成绩不能当成全库检索召回率。",
    `${root}/retrieval.py、embedding.py、benchmark_tools.py。BM25、C-Pack/BGE、RRF、RAG原文见桌面01至04笔记。RRF https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf。`);
  table(s, [["对象", "检索与范围", "可回到的原文"], ["中文企业资料", "BM25、BGE与RRF保留", "公司、报告期、来源版本、PDF页与片段"], ["英文TabFact", "BM25独立分词，top-k=5", "原CSV、完整表头、原始行号与哈希"], ["全称与计算说法", "读完整候选范围后核验", "实际使用行和确定性计算记录"]], [270, 395, 471], 162, 345, 28);
  text(s, "RRF按各路1/(60+排名)累加。检索相关性仍需原文核验。", 80, 552, 1100, 62, 29, muted);
}
// 5
{
  const s = slide("知识沉淀的审核与更新规则", 25,
    "卡片分事实、方法和纠错经验。候选必须有来源、适用条件、例外和验证方案。可信程序执行批准，Agent不能自行发布。本轮复用用户实际批准的受限TabFact方法v2，没有基于测试答案新增发布。来源更正流程保留为工程机制，未计入本轮公开成绩。",
    `${root}/knowledge_store.py、knowledge_validation.py；pb-v1/training/review.public.json与knowledge-freeze.sqlite3。概念设计参考Nonaka、Alavi–Leidner，反馈定位借鉴STACKFEED，不声称完整原算法复现。`);
  table(s, [["状态", "正式检索", "保存内容"], ["草稿", "排除", "依据、条件、例外和待确认项"], ["已发布", "仍核对权限与当前适用性", "审核人、理由、时间及版本"], ["待复核", "排除", "来源更正或冲突原因"], ["已替代 / 已撤销", "排除，旧版可查看", "修改前后与验证记录"]], [240, 445, 451], 155, 397, 28);
  text(s, "示例依赖可以支持方法迁移。当前对象事实仍需当前原文。", 80, 571, 1100, 55, 29, blue);
}
// 6
{
  const s = slide("公开数据与公平对照协议", 30,
    "我们固定官方仓库版本和原始ID，沿用原题和原表。2个训练题形成受限方法，固定4个旧开发题选择策略，冻结后评测8个没有参加优化的新官方测试题。V和K公共规则、模型、工具、RAG及预算相同。官方答案仅在运行后交给评估器。",
    `${official} ${artifact("selection.public.json")} ${artifact("freeze.public.json")}`,
    "原始小表子集。测试支持5题、反驳3题。每题新会话和同一初始快照。");
  table(s, [["划分", "数量与用途", "隔离与评分"], ["官方train", "2题：形成受限方法", "方法不保存训练答案"], ["官方val / 本地dev", "4题：固定反复开发", "全部反驳，恒反驳基线4/4"], ["官方test新子集", "8题：冻结后评测", "未用于本轮优化，标签仅评估器读取"]], [310, 398, 428], 160, 349, 28);
  text(s, "模型deepseek-flash，温度0，每任务最多5次模型调用、25,000 token。", 80, 547, 1095, 65, 28);
}
// 7
{
  const s = slide("固定开发任务上的五轮修改", 30,
    "先前失败不是已经完成的错误判断，而是没有最终报告。我们一次修改一个主要因素。单纯压缩和最后一轮收尾仍没让K完成。将事实工具阶段控制为两轮后，两组都产生了完整回答。第五轮增加受限操作合同，发生了一次V接口超时，也保留在分母。",
    roundNames.map(n => artifact(`${n}/configuration.public.json`)).join("\n"));
  table(s, [["轮次", "主要改变", "观察"], ["C1", "完整日志与模型去重视图分离", "V/K仍无有效最终回答"], ["C2", "保留最后调用用于生成报告", "V完成2题，K仍预算终止"], ["C3", "同源元数据一次登记", "V/K二元成绩未变"], ["C4", "两轮事实工具后生成最终报告", "V/K均完成4题"], ["C5", "限定操作名和比较证据", "K完成4题，V一次接口超时"]], [150, 532, 454], 149, 445, 28);
}
// 8
{
  const s = slide("论文借鉴与实际实现", 25,
    "TAP4LLM提醒我们同时处理表格结构和预算，所以本项目保留完整小表，不使用答案筛行。ReadAgent启发精简后仍能按来源ID回读，未实现LLM gist。Chain-of-Table启发预定义操作和中间结果核验，实际工具仅有限命名操作。图是原论文结构，不是本项目界面或结果。",
    papers.papers.map(q => `${q.title} ${q.pdf_url}，本地${artifact(`papers/${q.local_file}`)}`).join("\n"),
    "TAP4LLM原文Figure 2，PDF第3页。仅借鉴表格表示与预算管理。");
  s.images.add({ blob: new Uint8Array(await fs.readFile(path.join(templateDir, "tap4llm-original-figure2.png"))), contentType: "image/png", alt: "TAP4LLM original Figure 2, PDF page 3, source diagram rather than project diagram", fit: "contain", position: { left: 72, top: 141, width: 1136, height: 262 } });
  text(s, "TAP4LLM v3：完整小表与预算表示\nReadAgent v3：来源ID回读原文\nChain-of-Table v2：受限操作与真实中间结果", 82, 425, 1097, 176, 31);
}
// 9
{
  const s = slide("开发成绩与开发集偏差", 30,
    "图中每轮都用相同四题，分母不删掉失败。C4恢复了报告输出，C5一题超时造成V回落。但四题官方标签全为反驳，恒定反驳也得满分。它们只能指导错误定位，不能证明泛化准确率或记忆收益。正式判断要看未参与优化的数据。",
    roundNames.map(n => artifact(`${n}/summary.public.json`)).join("\n"));
  chart(s, ["C1", "C2", "C3", "C4", "C5"], [
    { name: "V，无跨会话知识", values: rounds.map(r => r.by_group.V.accuracy), fill: blue, valuesFormatCode: "0%" },
    { name: "K，程序预取", values: rounds.map(r => r.by_group.K_P.accuracy), fill: teal, valuesFormatCode: "0%" },
  ], 155, 405);
  text(s, "4题全部为反驳。恒反驳基线=4/4。开发满分不能代表泛化。", 82, 580, 1100, 53, 29, red, true);
}
// 10
{
  const s = slide("真实开发案例：比较两国奖牌", 50,
    "这里回放C5真实接口记录。原说法是两国都得到十一枚。当前原表中Puerto Rico是十一，Colombia是七。Agent读取原表后调用合法compare，选total列和原始第4、第6行，工具返回差四及可追溯证据。K确实收到了方法卡，但这个成功不能单独证明记忆造成改进。",
    `${official} ${artifact("dev-c5-table-contract/records/3-K_P.json")} 工具事件${exampleCompareEvent.event_id}，计算${exampleCompareEvent.result.calculation_id}。原文${exampleRead.source_url}。`,
    "历史真实运行回放。原说法与原表未经改编。");
  text(s, "原说法：puerto rico and colombia both won eleven total medals", 78, 149, 1120, 77, 29);
  table(s, [["原始行", "nation", "gold", "silver", "bronze", "total"],
    ...[4, 6].map(i => [String(i), ...exampleRead.rows[i - 1].slice(1)])], [145, 325, 155, 155, 175, 181], 258, 199, 29);
  text(s, "compare(total, rows=[4,6])：11与7，差4。最终refuted，官方判对。", 82, 496, 1110, 80, 30, blue);
}
// 11
{
  const s = slide("冻结后新测试：V 7/8，K 6/8", 35,
    "最终方案在新测试开始前冻结源码、提示、索引、知识快照和评分器。两组16次都完成。V七题判对、一题拒答，K六题判对、两题二元错误。K比V低12.5个百分点，没有观察到记忆增益。恒反驳在这批题上只有3/8，说明它不同于开发集。样本仍很少，结果是探索性的。",
    `${artifact("final-new-test-v1/summary.public.json")} ${artifact("freeze.public.json")} freeze_id=${freeze.freeze_id}`, "新官方test小表子集，每组n=8。失败和拒答保留在分母。");
  chart(s, ["V", "K（程序预取）", "恒反驳基线"], [{ name: "官方二元正确率", values: [finalV.accuracy, finalK.accuracy, 3/8], fill: blue,
    valuesFormatCode: "0.0%", points: [{ idx: 1, fill: teal }, { idx: 2, fill: "#A6B0BC" }] }], 145, 378, false);
  text(s, `配对：6题都对，1题仅V对，0题仅K对，1题都错。K低12.5个百分点。`, 78, 544, 1110, 70, 29, red, true);
}
// 12
{
  const s = slide("失败案例：条件范围扩大", 30,
    "这题说明计算工具算得对，结论仍可能读错。overall等于38只选中原始第三行，pick等于8。K随后把全表最小值3用于这个条件说法，还把8和8.0的格式差当作错误。官方标签支持，V判对，K判错。V解释声称前20行均为8也有错误，最后两行是3，二元判对不保证解释正确。两组工具基本相同，不能仅凭日志断定记忆导致差异。",
    `${artifact("final-new-test-v1/records/4-V.json")} ${artifact("final-new-test-v1/records/4-K_P.json")} ${errorK.public_task.statement}`,
    "日志支持范围与数值格式的错误定位。尚未证明记忆造成该错误。");
  text(s, "原说法：when the overall pick number was 38, the lowest pick number was 8.0", 78, 144, 1110, 82, 29);
  table(s, [["范围", "原始行", "overall", "pick"], ["overall=38", "3", "38", "8"], ["全表最小值所在行", globalMinRows.map(item => item.id).join("、"), globalMinRows.map(item => item.row[2]).join("、"), "3"]], [400, 245, 245, 246], 258, 211, 30);
  text(s, `V：${errorV.result.report.prediction}，官方判对。K：${errorK.result.report.prediction}，官方判错。`, 82, 508, 1100, 67, 31, red);
}
// 13
{
  const s = slide("失败案例：输出字段与解释矛盾", 30,
    "Alexandra的2013原数值是25，Serena在2012有24、23、20。K解释中已经指出25不比这些数少一，但prediction却输出entailed。评分严格使用结构化字段，不能用解释末句替换成正确答案。V拒答也按官方协议记错。输出一致性及方向理解是下一版需要解决的问题。",
    `${artifact("final-new-test-v1/records/6-K_P.json")} ${artifact("final-new-test-v1/records/6-V.json")} 原说法：${tennisK.public_task.statement}`,
    "测试后仅记录问题。修复后的同批题属于回归，不能再次称未见测试。");
  table(s, [["对象及年份", "原始行", "aces"], ["Alexandra，2013", "1", "25"], ["Serena，2012", "2、4、10", "24、23、20"]], [530, 250, 356], 158, 226, 31);
  paragraphs(s, ["K的prediction：entailed", "K的explanation末句：the claim is therefore refuted", "官方标签为反驳。结构化预测仍记错，不人工改成绩。"], 412, 69, 29);
}
// 14
{
  const s = slide("知识读取与正确采用分开计数", 25,
    "本轮K使用程序预取，不能叫自主发现。八题都查询并把已发布v2卡提供给模型。五题观察到完整合同步骤，另三题只有原表读取，两条错误题也达到了3/3步骤。因此匹配步骤不等于语义正确采用，八题仍需后续人工复核。官方二元标签评分不需要你逐题审批。",
    `${artifact("final-new-test-v1/records")} knowledge_usage_v3，知识ID knowledge_c72af0e14ab844839f1dbe7db14d4e3e，版本2。`);
  table(s, [["实际观察", "分子 / 分母", "可以说明什么"], ["程序查询并提供卡片", `${knowledge.provisions}/8`, "知识实际进入模型上下文"], ["完整3步合同匹配", `${knowledge.complete_contracts}/8`, "读原表、绑定列、选取匹配行"], ["步骤观察齐全", `${knowledge.matched_steps}/24`, "行为记录覆盖率"], ["语义采用待复核", `${knowledge.pending}/8`, "尚无自动确认的正确采用成绩"]], [380, 230, 526], 158, 397, 29);
  text(s, "两条K错题也匹配3/3步骤。没有据此计作正确采用。", 80, 579, 1110, 52, 29, red);
}
// 15
{
  const s = slide("调用成本与真实结果边界", 25,
    "全轮56次Agent运行，188次模型调用，已报告token合计586589，开发另有一个超时请求usage未知，不能当零。最终测试K比V多21595 token，约36.9%，这批题却少答对一题。货币及人工维护成本未获得。我们可以证明流程实际运行，不能证明已全面可靠或记忆收益。",
    all.map((r, i) => artifact(`${i < 5 ? roundNames[i] : "final-new-test-v1"}/summary.public.json`)).join("\n"));
  table(s, [["记录", "V", "K（程序预取）"], ["最终正确数 / 分母", formatPair(finalV), formatPair(finalK)], ["最终模型调用", String(finalV.model_calls), String(finalK.model_calls)], ["最终已报token", String(finalV.reported_tokens), String(finalK.reported_tokens)], ["最终总耗时", `${finalV.elapsed_seconds.toFixed(2)}秒`, `${finalK.elapsed_seconds.toFixed(2)}秒`]], [460, 335, 341], 152, 371, 29);
  text(s, `全轮${totals.runs}次Agent，${totals.calls}次请求，已报${totals.known_tokens} token。\n最终K多21,595 token（36.9%），另1开发请求用量未知。`, 80, 555, 1110, 70, 28, muted);
}
// 16
{
  const s = slide("本轮结论与下一次验证", 25,
    "本轮保留公开原题、全部失败和逐题证据，恢复了有效报告并完成独立新测试。最终没有观察到受管理知识提高准确率。下一版优先检查数值等价、条件范围及预测与解释一致性，用新的开发版本验证，再使用未参与优化的数据。英文BGE与其他记忆基准仍未测。原十周大纲已按实际成果改写成新版，原文件保持不变。",
    `${root}/docs/ppt-public-iteration-outline.md，${root}/docs/demo-public-iteration.md，${artifact("selection-decision.public.json")}`);
  paragraphs(s, ["报告输出与来源追溯已经实际运行，失败可定位。", "最终V为87.5%，K为75%。未观察到知识卡准确率收益。", "下一版目标：数值等价、条件范围、结构化结论一致性。", "英语BGE、完整记忆基准与真实来源更新效果仍未验证。"], 154, 106, 31);
}

await fs.mkdir(stagingDir, { recursive: true });
await fs.mkdir(renderDir, { recursive: true });
const candidatePath = path.join(stagingDir, "candidate.pptx");
try { await fs.access(candidatePath); throw new Error("Existing build must be preserved. Choose a new workspace."); }
catch (e) { if (e.code !== "ENOENT") throw e; }
await fs.mkdir(path.dirname(finalPath), { recursive: true });
await (await PresentationFile.exportPptx(p)).save(candidatePath);
const receiptPath = path.join(stagingDir, "validation.json");
const receipt = await finalizePresentation({
  workspaceDir: outBase, candidatePath, finalPath, pythonExecutable: PYTHON,
  integrityValidatorPath: path.join(SKILL_DIR, "container_tools/inspect_presentation_package_integrity.py"),
  layoutValidatorPath: path.join(SKILL_DIR, "container_tools/inspect_presentation_layout_geometry.py"),
  layoutArgs: ["--expected-slide-size-emu", "12192000,6858000", "--validate-bullet-geometry", "--validate-heading-fit", ...nativeTables.flatMap(n => ["--require-native-table-slide", String(n)])],
  explicitTotalSlideCount: 16, requiredNativeTableOwnerSlides: nativeTables,
  requiredNativeChartOwnerSlides: nativeCharts, materializeLiteralChartWorkbooks: true,
  fontPolicy: { basis: "design", families: [family] }, verifyArtifactToolImport: true, receiptPath,
});
const delivered = await PresentationFile.importPptx(await FileBlob.load(finalPath));
for (let i = 0; i < delivered.slides.items.length; i++) {
  const s = delivered.slides.items[i];
  const preview = await delivered.export({ slide: s, format: "png", scale: 1 });
  await fs.writeFile(path.join(renderDir, `slide-${String(i + 1).padStart(2, "0")}.png`), new Uint8Array(await preview.arrayBuffer()));
  const layout = await s.export({ format: "layout" });
  await fs.writeFile(path.join(renderDir, `slide-${String(i + 1).padStart(2, "0")}.layout.json`), await layout.text());
}
await fs.writeFile(path.join(path.dirname(finalPath), "content-and-source-receipt.public.json"), JSON.stringify({
  finalPath, slides: 16, planned_seconds: notes.reduce((n, s) => n + s.seconds, 0), notes,
  development: rounds.map((d, i) => ({ round: roundNames[i], by_group: d.by_group })),
  final: { by_group: final.by_group, paired: final.paired.counts }, totals, knowledge,
  freeze_id: freeze.freeze_id, selected_profile: selection.selected_profile,
  powerpoint_opened: false, browser_screenshot_used: false,
  visual_template: "北邮视觉规范改编版", official_template_imported: false,
  source_pdf_image: "TAP4LLM v3 Figure 2 PDF page3; original graphic only",
  validation_receipt: receiptPath, receipt,
}, null, 2), { flag: "wx" });
console.log(JSON.stringify({ finalPath, slides: 16, renderDir, plannedSeconds: notes.reduce((n, s) => n + s.seconds, 0) }));

}
const validateWeek = week => {
 if(week.slides.length!==12||week.slides.slice(0,10).reduce((a,s)=>a+s.seconds,0)!==900||week.slides.slice(10).some(s=>s.seconds!==0))throw new Error(`Invalid 12-page/15-minute schedule in week ${week.week}`);
};
function addWeeklyTable(s, values, owner, slideNumber) {
 const cols=values[0].length; const widths=Array(cols).fill(1136/cols);
 const t=s.tables.add({rows:values.length,columns:cols,left:72,top:160,width:1136,height:Math.min(445,values.length*76),values,columnWidths:widths});
 t.styleOptions={headerRow:true,bandedRows:false};t.borders.assign({style:"solid",fill:"#D5DFE8",width:1});
 t.cells.block({row:0,column:0,rowCount:values.length,columnCount:cols}).assign({textStyle:{typeface:family,fontSize:cols>=4?27:30,color:ink},margins:{left:13,right:13,top:9,bottom:9}});
 for(let r=0;r<values.length;r++)for(let c=0;c<cols;c++){let cell=t.getCell(r,c);cell.fill=r===0?blue:r%2?"#FFFFFF":pale;if(r===0)cell.text.style={typeface:family,fontSize:cols>=4?27:30,bold:true,color:"#FFFFFF"};}
 owner.push(slideNumber);return t;
}
function addWeeklyChart(s, kind) {
 const dev=kind==="development_chart";
 const categories=dev?["C1","C2","C3","C4","C5"]:["V","K（程序预取）","恒反驳基线"];
 const series=dev?[{name:"V，无跨会话知识",values:rounds.map(r=>r.by_group.V.accuracy),fill:blue,valuesFormatCode:"0%"},{name:"K，程序预取",values:rounds.map(r=>r.by_group.K_P.accuracy),fill:teal,valuesFormatCode:"0%"}]:[{name:"官方二元正确率",values:[finalV.accuracy,finalK.accuracy,3/8],fill:blue,valuesFormatCode:"0.0%",points:[{idx:1,fill:teal},{idx:2,fill:"#A6B0BC"}]}];
 const c=s.charts.add("bar",{position:{left:90,top:160,width:1100,height:395},categories,series,hasLegend:dev,legend:{position:"bottom",overlay:false,textStyle:{typeface:family,fontSize:25,fill:ink}},barOptions:{direction:"column",grouping:"clustered",gapWidth:90},xAxis:{textStyle:{typeface:family,fontSize:26,fill:ink},majorGridlines:null},yAxis:{min:0,max:1,majorUnit:0.25,numberFormatCode:"0%",textStyle:{typeface:family,fontSize:24,fill:muted},majorGridlines:{style:"solid",fill:"#DCE4EC",width:1}},dataLabels:{showValue:true,position:"outEnd",textStyle:{typeface:family,fontSize:25,fill:ink,bold:true}},chartFill:"#FFFFFF",plotAreaFill:"#FFFFFF"});applyPresentationChartFont(c,{fontFamily:family});return c;
}
async function saveWeek(week) {
 validateWeek(week);
 const weekly=Presentation.create({slideSize:{width:1280,height:720}});
 const tables=[],charts=[],contents=[];
 const dir=path.join(outBase,`week-${String(week.week).padStart(2,"0")}-v${weeklyRevision}`);
 const name=`第${String(week.week).padStart(2,"0")}周-${week.title.replace(/[\\/:*?"<>|]/g,"")}-北邮版${weeklyRevision===1?"":`-v${weeklyRevision}`}.pptx`;
 const final=path.join(dir,name);
 const staging=path.join(workspaceDir,`weekly-${week.week}`);
 await fs.mkdir(staging,{recursive:true});await fs.mkdir(dir,{recursive:true});
 for(let i=0;i<week.slides.length;i++){
  const spec=week.slides[i],s=weekly.slides.add();s.background.fill="#FFFFFF";brand(s);
  text(s,spec.title,72,35,935,82,spec.title.length>26?39:43,blue,true);
  const isBackup=i>=10;
  text(s,`第${week.week}周  ${isBackup?"答疑备份":"课堂模块"}`,72,653,1010,31,20,muted);
  text(s,String(i+1).padStart(2,"0"),1154,653,52,31,20,blue);
  const kind=spec.kind;
  if(kind==="development_chart"||kind==="final_chart"){
   addWeeklyChart(s,kind);charts.push(i+1);
   const caption=kind==="development_chart"?"固定4题均为反驳。开发满分不能代表泛化。":"每组n=8。K低12.5个百分点，本轮未观察到准确率收益。";
   text(s,caption,78,582,1120,56,29,red,true);
  }else if(spec.table){
   addWeeklyTable(s,[spec.table.headers,...spec.table.rows],tables,i+1);
   if(spec.body?.length) text(s,week.week===4&&i===6?"14个初步支持区间，独立人审待核":spec.body[0],78,608,1120,38,24,muted);
  }else{
   const values=spec.body??[];const step=values.length>4?84:105;
   values.forEach((v,j)=>text(s,v,78,158+j*step,1125,step-12,v.length>56?29:32,ink,j===0&&kind==="takeaway"));
  }
  const note=`建议主讲${spec.seconds}秒。${isBackup?"备份页不计入15分钟主讲时间。":""}\n${spec.notes}\n\n依据：\n${(spec.source_refs??[]).join("\n")}\n${vi}`;
  s.speakerNotes.textFrame.setText(note);contents.push({slide:i+1,title:spec.title,kind,seconds:spec.seconds,source_refs:spec.source_refs});
 }
 const candidate=path.join(staging,"candidate.pptx");
 try{await fs.access(candidate);throw new Error("Existing weekly output protected. Choose new workspace.");}catch(e){if(e.code!=="ENOENT")throw e;}
 await(await PresentationFile.exportPptx(weekly)).save(candidate);
 const receiptPath=path.join(staging,"validation.json");
 await finalizePresentation({workspaceDir:outBase,candidatePath:candidate,finalPath:final,pythonExecutable:PYTHON,integrityValidatorPath:path.join(SKILL_DIR,"container_tools/inspect_presentation_package_integrity.py"),layoutValidatorPath:path.join(SKILL_DIR,"container_tools/inspect_presentation_layout_geometry.py"),layoutArgs:["--expected-slide-size-emu","12192000,6858000","--validate-bullet-geometry","--validate-heading-fit",...tables.flatMap(n=>["--require-native-table-slide",String(n)])],explicitTotalSlideCount:12,requiredNativeTableOwnerSlides:tables,requiredNativeChartOwnerSlides:charts,materializeLiteralChartWorkbooks:true,fontPolicy:{basis:"design",families:[family]},verifyArtifactToolImport:true,receiptPath});
 const loaded=await PresentationFile.importPptx(await FileBlob.load(final)); const preview=path.join(dir,"preview");await fs.mkdir(preview,{recursive:true});
 for(let i=0;i<loaded.slides.items.length;i++){
  let s=loaded.slides.items[i];let png=await loaded.export({slide:s,format:"png",scale:1});await fs.writeFile(path.join(preview,`slide-${String(i+1).padStart(2,"0")}.png`),new Uint8Array(await png.arrayBuffer()));let layout=await s.export({format:"layout"});await fs.writeFile(path.join(preview,`slide-${String(i+1).padStart(2,"0")}.layout.json`),await layout.text());
 }
 const meta={week:week.week,title:week.title,slides:12,main_slides:10,backup_slides:2,planned_seconds:900,final_path:final,relative_path:path.relative(root,final).replace(/\\/g,"/"),sha256:createHash("sha256").update(await fs.readFile(final)).digest("hex"),preview_dir:preview,contents,native_tables:tables,native_charts:charts,validation_receipt:receiptPath,official_template_imported:false,visual_template:"北邮视觉规范改编版",powerpoint_application_checked:false};
 await fs.writeFile(path.join(dir,"manifest.public.json"),JSON.stringify(meta,null,2),{flag:"wx"});console.log(JSON.stringify({week:week.week,final_path:final,slides:12}));return meta;
}
if(mode==="weekly"){
 const source=path.join(root,"docs/classroom-bupt-v1/weekly-content.json");const data=JSON.parse((await fs.readFile(source,"utf8")).replace(/^\uFEFF/,""));
 if(data.schema_version!=="classroom-weekly-v1"||data.weeks.length!==10)throw new Error("Invalid complete weekly content source");
 const chosen=requestedWeek?data.weeks.filter(w=>w.week===Number(requestedWeek)):data.weeks;
 const weeks=[];for(const week of chosen)weeks.push(await saveWeek(week));
 await fs.writeFile(path.join(outBase,requestedWeek?`weekly-manifest-week-${requestedWeek}-v${weeklyRevision}.public.json`:"weekly-manifest.public.json"),JSON.stringify({schema_version:"classroom-weekly-presentations-v1",source:source,source_sha256:createHash("sha256").update(await fs.readFile(source)).digest("hex"),visual_template:"北邮视觉规范改编版",weeks},null,2),{flag:"wx"});
}
