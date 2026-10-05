import fs from "node:fs/promises";
import path from "node:path";
import { pathToFileURL, fileURLToPath } from "node:url";
import { Presentation, PresentationFile, FileBlob } from "@oai/artifact-tool";

// All figures arrive from the frozen experiment receipt. No default scores.
const SKILL_DIR = "C:/Users/52697/.codex/plugins/cache/openai-primary-runtime/presentations/26.905.11957/skills/presentations";
const PYTHON = "C:/Users/52697/.cache/codex-runtimes/codex-primary-runtime/dependencies/python/python.exe";
// The first-party import check runs in a child process and needs the same bundle.
process.env.RUNTIME_NODE_MODULES ??= "C:/Users/52697/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules";
process.env.RUNTIME_NODE ??= "C:/Users/52697/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/bin/node.exe";
process.env.RUNTIME_PYTHON ??= PYTHON;
const here = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
function arg(name, fallback) {
  const at = args.indexOf(name);
  return at === -1 ? fallback : args[at + 1];
}
const valuesPath = arg("--values");
if (!valuesPath) throw new Error("Provide --values with the final frozen classroom receipt. No placeholder scores are accepted.");
const values = JSON.parse((await fs.readFile(valuesPath, "utf8")).replace(/^\uFEFF/, ""));
for (const key of ["development_rows", "paired_rows", "final_rows", "cost_rows", "failure_lines", "conclusion_lines", "freeze_lines", "review_text", "case_lines"])
  if (!(key in values)) throw new Error(`Missing final classroom receipt: ${key}`);
const workspaceDir = arg("--workspace", here);
const finalPath = arg("--output", path.join(workspaceDir, "output", "知识库核验与知识沉淀研究-pb-v1.pptx"));
const renderDir = path.join(workspaceDir, "rendered");
const stagingDir = path.join(workspaceDir, ".codex-finalizer");
await fs.mkdir(stagingDir, { recursive: true });
await fs.mkdir(renderDir, { recursive: true });
await fs.mkdir(path.dirname(finalPath), { recursive: true });
const { resolvePresentationFont, finalizePresentation } = await import(pathToFileURL(path.join(SKILL_DIR, "container_tools/artifact_tool_utils.mjs")).href);
const family = resolvePresentationFont({ fontFamily: "Microsoft YaHei" });
const p = Presentation.create({ slideSize: { width: 1280, height: 720 } });
const ink = "#17324D", muted = "#546477", teal = "#146A72", light = "#EEF3F5", red = "#99442E";
const nativeTables = [];
function text(slide, content, left, top, width, height, size = 28, color = ink, bold = false) {
  const shape = slide.shapes.add({ geometry: "textbox", position: { left, top, width, height }, fill: "none", line: { fill: "none", width: 0 } });
  shape.text = String(content).replaceAll("；", "。");
  shape.text.style = { typeface: family, fontSize: size, bold, color, autoFit: "none", wrap: true };
  return shape;
}
function slide(title, source, note = "") {
  const s = p.slides.add();
  s.background.fill = "#FFFFFF";
  text(s, title, 72, 45, 1136, 78, 44, ink, true);
  text(s, String(p.slides.items.length).padStart(2, "0"), 1150, 668, 58, 30, 20, muted);
  if (note) text(s, note, 72, 632, 1030, 55, 24, muted);
  s.speakerNotes.textFrame.setText(source);
  return s;
}
function paragraphs(s, lines, top = 160, step = 98, size = 31, width = 1100) {
  lines.forEach((line, i) => text(s, line, 78, top + i * step, width, step - 12, size));
}
function table(s, values, widths, top = 165, height = 390, font = 27) {
  const displayValues = values.map(row => row.map(value => typeof value === "string" ? value.replaceAll("；", "。") : value));
  const t = s.tables.add({ rows: values.length, columns: values[0].length, left: 72, top, width: 1136, height, values: displayValues, columnWidths: widths });
  t.styleOptions = { headerRow: true, bandedRows: false };
  t.borders.assign({ style: "solid", fill: "#D4DFE5", width: 1 });
  t.cells.block({ row: 0, column: 0, rowCount: values.length, columnCount: values[0].length }).assign({
    textStyle: { typeface: family, fontSize: font, color: ink },
    margins: { left: 12, right: 12, top: 9, bottom: 8 },
  });
  for (let r = 0; r < values.length; r++) for (let c = 0; c < values[0].length; c++) {
    const cell = t.getCell(r, c);
    cell.fill = r === 0 ? ink : (r % 2 ? "#FFFFFF" : light);
    if (r === 0) cell.text.style = { typeface: family, fontSize: font, bold: true, color: "#FFFFFF" };
  }
  nativeTables.push(p.slides.items.length);
  return t;
}
const base = "项目：D:/大四上实验课；SPEC-public-benchmark.md；docs/public-benchmark-current-state.md；基线artifacts/research_next/pb-v1/baseline.json。";
const official = "TabFact作者官方仓库：https://github.com/wenhuchen/Table-Fact-Checking/tree/2ab782ba42b5808076ac91fec846473aa5315a79；论文Chen et al., TabFact: A Large-scale Dataset for Table-based Fact Verification, ICLR2020, https://arxiv.org/abs/1909.02164；本地data/public_benchmark/pb-v1/manifest.json。本项目接入数据和原题二分类协议，使用确定性操作辅助表格核验，并未复现Table-BERT或LPA训练。";

// 1
{
  const s = p.slides.add(); s.background.fill = "#F4F7F8";
  text(s, "供Agent使用的知识库核验\n与知识沉淀机制研究", 85, 154, 1110, 230, 60, ink, true);
  text(s, "公开基准接入与版本对照    pb-v1", 90, 435, 1080, 65, 33, teal);
  text(s, "企业资料作为应用场景    TabFact作为公开表格核验场景", 90, 537, 1080, 70, 27, muted);
  s.speakerNotes.textFrame.setText(base + "日期与最终成绩以实验冻结记录为准。");
}
// 2
{
  const s = slide("研究问题与可观察结果", base);
  paragraphs(s, [
    "原始内容能否正确入库，引用能否返回真实原文？",
    "Agent能否找到证据，并按表头、范围和口径核验具体说法？",
    "经审核的方法能否进入新任务，执行时能否观察到对应检查？",
    "来源更新后，相关知识能否复核，无关知识能否继续使用？",
  ], 152, 110, 30);
}
// 3
{
  const s = slide("现有单Agent架构", base + "实现依据src/enterprise_agent/agent.py、retrieval.py、knowledge_store.py、app.py。", "A/B/V/K、旧索引、旧卡片和历史运行记录全部保留");
  table(s, [
    ["部分", "技术", "实际职责"],
    ["任务执行", "Python + LangGraph", "一个模型驱动Agent，预算与终止条件"],
    ["资料知识库", "BM25 / BGE / RRF", "返回真实片段、位置、版本和上下文"],
    ["受管理知识", "SQLite卡片与审计", "审核发布、适用性、权限、依赖和版本"],
    ["演示与验收", "Streamlit", "证据对照、调用记录、逐题结果与历史入口"],
  ], [210, 330, 596], 160, 405, 27);
}
// 4
{
  const s = slide("RAG检索与证据核验", base + "中文BAAI/bge-small-zh-v1.5固定revision；pb-v1英文配置见benchmark_tools.py及实验冻结记录。RRF采用Cormack、Clarke、Büttcher 2009原论文的按名次融合方式，公式sum(1/(k+rank))；原文https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf。此项目采用该算法，不搬用其其他语料上的提升结论。", "检索排名表示相关性，结论仍需读取原文并检查适用范围");
  table(s, [
    ["手段", "检索方式", "本轮处理"],
    ["BM25", "按词项匹配与文档长度排序", "英文表格独立分词，保留表头和完整行"],
    ["BGE", "将查询与片段编码为向量", "旧中文索引保留，未冒充英文基准成绩"],
    ["RRF", "各路1/(60+rank)相加", "不预设优于单独检索"],
    ["可追溯证据", "文档ID、版本、原文位置", "表格ID、CSV哈希、行号和完整表头"],
  ], [200, 390, 546], 160, 405, 27);
}
// 5
{
  const s = slide("知识卡片的审核与更新", base + "knowledge_store.py、knowledge_validation.py；本轮实际审核情况见training/draft.public.json和审核事件。", "" + values.review_text);
  table(s, [
    ["状态", "进入正式检索", "变更依据"],
    ["草稿", "否", "保存来源、适用条件、例外和验证方案"],
    ["已发布", "是，仍检查权限与范围", "可信审核动作及程序校验"],
    ["待复核", "否", "来源更正、冲突或不适用问题"],
    ["已替代 / 已撤销", "否，旧版本可查看", "新版本或撤销理由及审计记录"],
  ], [250, 355, 531], 157, 413, 27);
}
// 6
{
  const s = slide("TabFact来源与数据隔离", official, "标签1支持、0反驳，只供评估器读取；小表子集属于探索性实验");
  table(s, [
    ["官方划分", "固定数量", "用途"],
    ["train", "2个样本", "检查接口与形成候选方法"],
    ["val / 本地dev", "4个样本", "同一批任务选择调用策略"],
    ["test", "2个样本", "冻结后运行，未参与开发优化"],
  ], [310, 280, 546], 155, 296, 30);
  text(s, "固定提交 2ab782ba42b5808076ac91fec846473aa5315a79", 80, 482, 1110, 52, 25, muted);
  text(s, "种子20261005，按哈希抽样，每表一题，原表1至30行；标签只供评估器读取", 80, 544, 1100, 72, 26, ink);
}
// 7
{
  const s = slide("V与K的公平对照", base + "SPEC-public-benchmark.md、public_benchmark_experiment.py及freeze记录。", "每题使用新会话与同一初始知识快照，失败保留在分母");
  table(s, [
    ["固定条件", "两组共用"],
    ["任务与证据", "相同claims、完整原表与同一RAG版本"],
    ["模型与规则", "相同模型参数、公共系统指令与报告结构"],
    ["执行预算", "相同基础工具与最多5次模型调用"],
    ["唯一主要区别", "K可读取已发布受管理知识，V没有跨会话知识"],
  ], [340, 796], 160, 408, 28);
}
// 8
{
  const s = slide("自主检索与程序预取", base + "knowledge_prefetch.py；实际queries、provided_cards及模型上下文保存在每题记录。", "程序预取按可信任务字段查找，内容作为辅助信息进入模型");
  table(s, [
    ["模式", "谁发起查询", "需要记录"],
    ["autonomous", "Agent自主发起知识检索", "是否查询、返回卡片、版本与后续执行"],
    ["program_prefetch", "程序在任务开始时检索", "真实条件、权限检查、实际提供的内容"],
  ], [285, 430, 421], 177, 310, 28);
  text(s, "未查询与查询后没有适用知识分别计数", 82, 520, 1100, 60, 32, teal, true);
  text(s, "旧rn-v1中性任务K未查询属于历史观察，不混入本轮成绩", 82, 584, 1080, 56, 26, muted);
}
// 9
{
  const s = slide("读取知识与采用方法分别记录", base + "knowledge_usage_v3.py及training/contracts.json；旧usage-v1/v2不改写。", "这些行为检查不证明因果提升，语义无法确定时保留人工待核");
  table(s, [
    ["方法要求", "可观察的执行证据"],
    ["读取当前原表", "read_table实际返回完整行和源哈希"],
    ["绑定表头与条件", "table_operation使用原表真实列名和明确筛选条件"],
    ["检查所有匹配行", "源绑定筛选与行ID，必要时确定性计数或比较"],
    ["采用状态", "未提供、未观察到使用、执行符合、误用、仍待人工核验"],
  ], [400, 736], 157, 410, 28);
}
// 10
{
  const s = slide("固定开发任务的配对变化", values.development_source ?? base, values.development_note ?? "开发成绩只用于有限策略选择，不作为最终测试成绩");
  table(s, [["版本 / 策略", "正确 / 全部", "知识提供", "执行观察"], ...values.development_rows], [390, 220, 240, 286], 145, 235, 26);
  table(s, [["配对比较", "错变对", "对变错", "保持对", "保持未通过"], ...values.paired_rows], [390, 186, 186, 186, 188], 414, 180, 25);
}
// 11
{
  const s = slide("冻结与官方test子集", values.final_source ?? base, values.final_note ?? "官方test抽样规模极小，结果不能推广到完整基准");
  table(s, [["冻结版本 / 策略", "正确 / 全部", "未运行 / 失败", "有效预测"], ...values.final_rows], [450, 220, 245, 221], 150, 235, 27);
  paragraphs(s, values.freeze_lines.slice(0, 3), 420, 66, 27);
}
// 12
{
  const s = slide("可复核的课堂案例", official + "训练样本tabfact:r1_training_all:2-16013858-13.html.csv:6；原CSV sha256 94bdea3b26fcc69a15240d8457eae9d8d9cdfab0a561c0214f9f6ba9431ddf94。", "此表展示形成方法的原始依据，具体运行状态按日志展示");
  text(s, "训练原题：on june 26 , in set 4 , it was 24 - 26", 80, 141, 1120, 70, 29, ink, true);
  table(s, [
    ["原始数据行", "date", "set 4"],
    ["第3行", "jun 26", "25 - 19"],
    ["第4行", "jun 26", "25 - 22"],
  ], [350, 390, 396], 230, 189, 29);
  paragraphs(s, values.case_lines.slice(0, 3), 447, 57, 25);
}
// 13
{
  const s = slide("成本、失败与结论边界", values.cost_source ?? base, "来源更新、审批、权限与版本依赖继续用独立工程检查验收");
  table(s, [["成本或状态", "实际记录"], ...values.cost_rows], [380, 756], 145, 250, 28);
  paragraphs(s, [...values.failure_lines.slice(0, 2), ...values.conclusion_lines.slice(0, 1)], 430, 60, 26);
}
// 14
{
  const s = slide("课堂展示与后续验证", base + "docs/public-benchmark-demo.md及本轮最终验收报告。", "工程可运行、方法被读取、答案正确和机制有效分别说明");
  paragraphs(s, [
    "先展示原表、入库片段和引用位置，再展示待核验说法。",
    "打开候选方法、审核依据、适用条件及当前发布状态。",
    "在新任务回放真实知识读取、后续工具执行及逐题配对结果。",
    "保留失败与待核记录。下轮先定位预算终止，使用新版本验证。",
  ], 153, 108, 29);
}

const candidatePath = path.join(stagingDir, "candidate.pptx");
try { await fs.access(candidatePath); throw new Error("Private draft already exists; choose a new --workspace. Existing drafts are preserved."); }
catch (error) { if (error.code !== "ENOENT") throw error; }
await (await PresentationFile.exportPptx(p)).save(candidatePath);
const draftOnly = args.includes("--draft-only");
const tableOwners = [...new Set(nativeTables)];
const result = draftOnly ? { status: "private_layout_draft", not_for_delivery: true } : await finalizePresentation({
  workspaceDir, candidatePath, finalPath, pythonExecutable: PYTHON,
  integrityValidatorPath: path.join(SKILL_DIR, "container_tools/inspect_presentation_package_integrity.py"),
  layoutValidatorPath: path.join(SKILL_DIR, "container_tools/inspect_presentation_layout_geometry.py"),
  layoutArgs: ["--expected-slide-size-emu", "12192000,6858000", "--validate-bullet-geometry", "--validate-heading-fit", ...tableOwners.flatMap(n => ["--require-native-table-slide", String(n)])],
  explicitTotalSlideCount: 14, requiredNativeTableOwnerSlides: tableOwners,
  requiredNativeChartOwnerSlides: [],
  fontPolicy: { basis: "design", families: [family] }, verifyArtifactToolImport: true,
  receiptPath: path.join(stagingDir, `${path.basename(finalPath)}.validation.json`),
});
const final = draftOnly ? p : await PresentationFile.importPptx(await FileBlob.load(finalPath));
for (let i = 0; i < final.slides.items.length; i++) {
  const s = final.slides.items[i];
  const img = await final.export({ slide: s, format: "png", scale: 1 });
  await fs.writeFile(path.join(renderDir, `slide-${String(i+1).padStart(2,"0")}.png`), new Uint8Array(await img.arrayBuffer()));
  const layout = await s.export({ format: "layout" });
  await fs.writeFile(path.join(renderDir, `slide-${String(i+1).padStart(2,"0")}.layout.json`), await layout.text());
}
await fs.writeFile(path.join(workspaceDir, draftOnly ? "private-layout-receipt.json" : "presentation-receipt.json"), JSON.stringify({finalPath: draftOnly ? null : finalPath, valuesPath, renderDir, slides: 14, finalized: !draftOnly, result}, null, 2));
console.log(JSON.stringify({finalPath: draftOnly ? null : finalPath, renderDir, slides: 14, draftOnly}));
