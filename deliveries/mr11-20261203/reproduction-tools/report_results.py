"""Build a factual report and export figure from completed reviewed records."""
import json
import hashlib
import sys
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib import font_manager

ROOT=Path('D:/大四上实验课'); WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261203-scope-fields-v1'
sys.path[:0]=[str(ROOT/'src'),str(ROOT/'scripts')]
from enterprise_agent.paper_reproduction_model import write_new,file_hash,utc_now
import run_memory_research_v11_scope_check as study

def read(path):return json.loads(path.read_text(encoding='utf-8-sig'))
def frac(x):return f"{x['n']}/{x['d']}"
def write_text(path,text):
 with path.open('x',encoding='utf-8') as f:f.write(text)
def main():
 study.Formation(ROOT).verify()
 c=read(OUT/'comparison.public.json');p=read(OUT/'paired-analysis.public.json')
 form=read(OUT/'formation.public.json');cost=read(OUT/'formation.public.cost.json')
 checks=read(OUT/'checks-full/result.public.json');g=c['metrics']['groups']
 rows=[
  ('整份QA得到原文支持',*[frac(g[x]['qa_supported']) for x in ('FREE','FIELDS')]),
  ('QA语义未评分',*[str(g[x]['qa_status_counts'].get('not_assessed',0)) for x in ('FREE','FIELDS')]),
  ('完成并通过来源定位的最终稿',*[f"{g[x]['final_primary_completed']}/10" for x in ('FREE','FIELDS')]),
  ('原明确矛盾完整修复',*[frac(g[x]['repair']) for x in ('FREE','FIELDS')]),
  ('原合理未知保留',*[frac(g[x]['valid_gaps']) for x in ('FREE','FIELDS')]),
  ('新增明确矛盾',*[str(g[x]['new_contradictions']) for x in ('FREE','FIELDS')]),
  ('实际请求（含诊断）',*[str(g[x]['actual_requests']) for x in ('FREE','FIELDS')]),
  ('已知token',*[f"{g[x]['tokens']:,}" for x in ('FREE','FIELDS')]),
  ('已知部分估费/元',*[f"≥{g[x]['cost_cny']:.6f}" if g[x]['unknown_usage_requests'] else f"{g[x]['cost_cny']:.6f}" for x in ('FREE','FIELDS')]),
 ]
 table='|观察量|FREE 自由答复|FIELDS 分栏答复|\n|---|---:|---:|\n'+'\n'.join('|'+ '|'.join(row)+'|' for row in rows)+'\n'
 pairs=p['pair_counts'];ci=p['exploratory_source_cluster_bootstrap'];err=p['validation_error_counts']
 pair_labels={'both_supported':'两组都得到支持','free_not_supported_fields_supported':'FREE未支持→FIELDS支持','free_supported_fields_not_supported':'FREE支持→FIELDS未支持','neither_supported':'两组均未得到完整支持','unassessed_in_at_least_one_arm':'至少一组未评分'}
 pair_table='|配对结果|数量|\n|---|---:|\n'+'\n'.join(f'|{label}|{pairs.get(key,0)}|' for key,label in pair_labels.items())
 shared=p['cost']['FREE']['common_transport_completed_qa']['requests']
 comrows=[]
 for arm in ('FREE','FIELDS'):
  z=p['cost'][arm]['common_transport_completed_qa']
  comrows.append(f"|{arm}|{z['requests']}|{z['known_tokens']:,}|{z['known_part_estimated_cost_cny']:.6f}|{z['known_elapsed_seconds']:.2f}|")
 common='|组别|两组均接口完成的QA|已知token|估费/元|请求累计耗时/秒|\n|---|---:|---:|---:|---:|\n'+'\n'.join(comrows)
 source_table='|公开来源ID|FREE支持数|FIELDS支持数|每组分母（含2重复）|\n|---|---:|---:|---:|\n'+'\n'.join(f"|{s['source_id']}|{s['FREE']}|{s['FIELDS']}|{s['pairs']}|" for s in p['per_source'])
 text=f'''# 2026-12-03：已知/未知分栏没有通过当前流程的整体替换验收

本轮实际执行完成，固定140个QA首请求和20个最终修订槽都保留了终态。实际发生{form['actual_model_requests']}次请求：140次QA、11次满足前提的PATCH、3次诊断；9个PATCH因QA失败或拒绝没有执行。已知{form['known_tokens']:,} token，3次请求用量未知；按当日空闲单价估算已知部分≥{cost['cost']['known_part_normalized_peak_cny']:.8f}元，非账户账单。不是160次全部成功，也不是154道独立任务。

## 本轮改动与回答的问题

旧实际日志出现“某个细节没写→整个规则未知”的范围扩大。本轮在原有来源核查与受限修订之间增加可选FIELDS表示：known保存各条已知说法及引用，not_specified保存未给出的具体方面及限制。FREE保留自由答复。两组都隐藏旧稿完成QA、读取相同完整原文、使用相同35个历史中性问题、同模型配置及最终PATCH；不更改RAG、不提供评分标签，也不增加新的Agent。

这属于候选经验形成环节的表示与验证实验。不是K/V完整Agent任务实验；尚未测量新任务中经验的正确采用、重复错误减少或正式记忆的使用收益。

## 真实对照

{table}
来源支持按整份回答所有实质说法核对，不只看主句。每组固定70份QA；结构拒绝和接口失败保留为未评，不从分母排除。最终原明确矛盾分母6、合理未知分母46，均包含同一来源的两次重复；不把撤回未知项当完整修复，不把缺失PATCH视为没有新错误。

70个问答配对：

{pair_table}

在两组都可评分的57个配对中，FREE支持40份、FIELDS支持46份，存在8个向好与2个向差观察；这是剔除接口与格式失败后得到的条件子集，不能替代固定分母结果，也不能证明默认流程整体改善。完整双臂最终稿配对只有{c['common_completed_pairs']}组；这个子集不能代替固定20槽主结果。按来源保持两次重复一起重采样，FIELDS−FREE差值为{ci['difference_fields_minus_free_pp']:.2f}个百分点，描述性区间[{ci['percentile_95_interval_pp'][0]:.2f}, {ci['percentile_95_interval_pp'][1]:.2f}]；仅5个历史来源，不据此宣称显著或稳定优势。

{source_table}

## 成本与失败

{common}

以上{shared}个QA配对两组接口均完成、用量已知，仍保留格式拒绝输出，因此是相同问题的调用成本观察。缓存命中情况不同，不能把全部估费差异归因于机制；更不能用FIELDS少执行PATCH的总费用作为等工作量效率提升。形成规划复用了12月1日记录，今日没有新PLAN请求；历史形成成本仍在旧账本，不是全流程免费。

结构或引用拒绝原因：{json.dumps(err,ensure_ascii=False)}。本轮发生3次URLError首请求失败，3次诊断完成但不替代首请求、不计为机制修复。所有错误、原始请求、失败用量未知均保留。

## 从原文到最终稿的实际发现

1. 分栏能使“已知内容”和“未说明细节”分别可见，但不能保证模型的分类为真。例如同一条规则可以在known正确摘录，又在not_specified中被否定，需继续逐原文核对。
2. 严格引用总数上限与多条分栏输出产生了实际冲突。t000018两次FIELDS的q2/q3均拒绝，其中q2为四条说法分别引用正文和标题，共8个不同引用，超过冻结的6个上限。代码按约定拒绝，后续PATCH被阻断。这是方案与接口之间的问题，不是模型服务故障。
3. 原文的Additional、Among、such as、限定对象和例外仍可能被理解过宽或过窄。逐条理由、原文位置与真实输出SHA在本地evaluator/semantic-review.public.json；字段名不能代替证据支持检查。
4. 一个答案在QA里说得较准确，不代表最后保留下来的未知说明也准确。t000018的Number与hashtag两种用途在QA中区分，最终稿仍可能笼统称关系未知；最终修订必须单独验收。

## 采用决定

**本版FIELDS保留为研究对照，不替换默认FREE流程，不发布任何新知识卡。** 本轮没有证据证明整体正确率和效率同时改善。旧功能、历史索引、数据库和所有失败结果保留。

下一版候选改动应先解决分栏与引用契约的冲突：保留每条说法可追溯的同时，对可合并上下文的引用进行明确设计，并用新版本做共同工程验证。不能删除引用检查，也不能在本批输出上放宽规则后追认原失败为通过。语义范围仍要独立验证，不能用工程修复冒充知识沉淀增益。

## 资料与论文

来源为作者公开LongMemEval-V2轨迹中的5份指南，版本f152293e235517d504809563c833d7190b8c713b，35个问题来自已冻结的历史模型规划产物。这些是旧开发来源回归，不是未见测试，也不是官方LongMemEval问答评分。完整轨迹SHA与各文件SHA见eligibility/freeze；本轮没有将评分标签输入模型。

[官方公开数据](https://huggingface.co/datasets/xiaowu0162/longmemeval-v2) · [FActScore论文v2](https://arxiv.org/abs/2305.14251v2) · [作者代码固定版本](https://github.com/shmsw25/FActScore/tree/f28272deffcf33efc1f1117d5479c10bb75221a9)

本项目只借鉴FActScore逐具体说法检查的思路，没有复现其人物传记/Wikipedia基准，也没有把附录C的人类gold标签反馈用于模型。known/not_specified是本项目适配，不能借用作者成绩。[完整论文对应说明](papers-20261203.md)

## 工程验收与复现入口

完整隔离pytest：{checks['junit_counts']['passed']}通过、{checks['junit_counts']['skipped']}跳过，Ruff通过。5个根数据库哈希不变；160次注入传输预检只是工程检查，和154次真实调用分开保存。候选发布0、完整Agent运行0。

- 冻结方案：[scope-check-protocol-20261203.md](scope-check-protocol-20261203.md)
- 实现：src/enterprise_agent/workflow_scope_check.py；执行器scripts/run_memory_research_v11_scope_check.py。
- 原始请求与独立账本：runtime/memory_research/mr-v11/20261203-scope-fields-v1/mr-v8/（仅本地）。
- 逐题评估：artifacts/memory_research/mr-v11/20261203-scope-fields-v1/evaluator/semantic-review.public.json（评估端专用，禁止入索引/模型）。
- 配对/费用：comparison.public.json、paired-analysis.public.json、formation.public.cost.json。
- 真实页面截图：ui-capture/；结果图：charts/scope-results.png。页面原始运行摘要仍标语义待核，完成后的语义结论在本报告与逐条评估记录，不能把运行摘要当评分页。

已有目录的prepare/freeze/预检及产物不允许覆盖重跑。新实验先登记新版本和账本，保留本轮冻结与失败；同题后续只算回归。当前结果可通过读取上述JSON与哈希复核，不能删除旧输出绕过保护。

程序检查、开发助手语义核验分别记录；未发生独立人工审核。无法可靠判定的内容保留ambiguous或not_assessed。本轮只证明实现和固定样本的实际表现，不证明最终工程知识库全面可靠。
'''
 docs=ROOT/'docs/memory-research-mr11';write_text(docs/'results-20261203.md',text)
 failure='''# 2026-12-03 失败分析与保留决定

本记录依据本轮真实首请求、字段验证和逐原文检查；不把生成文字的自评当证据。

|失败环节|实际观察|已支持的解释|不能据此推出|
|---|---|---|---|
|接口|3次URLError，诊断另记|首请求失败使其依赖PATCH不运行|机制内容判断变好或变差|
|表示/引用契约|10份QA被拒绝，完整原因见paired-analysis|已知/未知分栏增加了必须同时满足的结构和引用约束，t18额外标题引用超过6个全局上限|引用多就不可信，或放宽上限就语义正确|
|范围判断|Additional、Among、混合条件、such as仍产生歧义或矛盾|正确摘录一句和正确理解条件并非同一件事|所有失败都由RAG截断造成|
|最终修订|分栏内容可被PATCH误归纳，且8个FIELDS最终槽无稿|完整QA和最终稿需分别检查|没有稿就没有错误，因此方法更安全或更准确|
|成本|总请求/稿数不等，失败用量未知|全组总费用不能直接比较等量工作的效率|少调用即机制降本|

固定分母、不剔除失败。保留本轮候选方法及全部失败，但不提升为默认流程、不审批知识卡；下一版用独立版本解决引用契约，并保留语义范围回归。工程修复收益与知识采用收益分别比较。

详细数字、原始定位、逐项判定、配对和成本见[完整结果](results-20261203.md)及对应JSON。助手核查不是独立人审。
'''
 write_text(docs/'failure-analysis-20261203.md',failure)
 latest=ROOT/'docs/research-latest.md';old=latest.read_bytes()
 prefix=('# 最新研究成果 · 2026-12-03 晚间\n\n已完成154次真实调用的FREE/FIELDS对照；分栏方案出现引用约束拒绝，未通过默认替换验收。\n\n'+table+'\n5个旧开发来源，两次重复；非官方测试或完整Agent正确率。保留失败，不发布新卡。\n\n[完整结果](memory-research-mr11/results-20261203.md) · [失败分析](memory-research-mr11/failure-analysis-20261203.md) · [论文适配](memory-research-mr11/papers-20261203.md)\n\n---\n\n').encode('utf-8')
 if old.startswith(prefix):raise RuntimeError('Report already added; preserve prior output')
 latest.write_bytes(prefix+old);assert latest.read_bytes()[len(prefix):]==old
 # Standalone scientific result figure, derived only from the completed records.
 font=font_manager.FontProperties(fname='C:/Windows/Fonts/msyh.ttc')
 plt.rcParams['font.family']=font.get_name();plt.rcParams['axes.unicode_minus']=False
 fig=plt.figure(figsize=(16,9),facecolor='#F4F7FC')
 fig.text(.045,.93,'已知 / 未知分栏：实际收益与失败',fontsize=26,color='#163B6D',weight='bold')
 fig.text(.045,.885,'5份历史公开来源 · 35个固定问题 · 每组两次重复 · 154次真实请求',fontsize=13,color='#5C6E83')
 ax=fig.add_axes([.045,.225,.58,.60]);ax.axis('off')
 tbl=ax.table(cellText=[list(r) for r in rows],colLabels=['固定观察量','FREE 自由答复','FIELDS 分栏答复'],
  cellLoc='center',colWidths=[.52,.24,.24],bbox=[0,0,1,1])
 tbl.auto_set_font_size(False);tbl.set_fontsize(12)
 for (ri,co),cell in tbl.get_celld().items():
  cell.set_edgecolor('#FFFFFF');cell.set_linewidth(2)
  cell.set_facecolor('#173F73' if ri==0 else '#E7EDF6' if ri%2==1 else '#FFFFFF')
  cell.get_text().set_color('white' if ri==0 else '#263B52')
  if ri==0:cell.get_text().set_weight('bold')
 ax2=fig.add_axes([.68,.49,.27,.30]);ax2.set_facecolor('#F4F7FC')
 values=[g[x]['qa_supported']['n']/70*100 for x in ('FREE','FIELDS')]
 bars=ax2.bar(['FREE','FIELDS'],values,width=.48,color=['#176BB0','#EC9145']);ax2.set_ylim(0,100)
 ax2.set_ylabel('整份QA来源支持 / 固定70份 (%)',fontsize=10);ax2.spines[['top','right']].set_visible(False)
 for bar,val,arm in zip(bars,values,('FREE','FIELDS')):ax2.text(bar.get_x()+bar.get_width()/2,val+3,f"{val:.1f}%\n{g[arm]['qa_supported']['n']}/70",ha='center',fontsize=12)
 fig.text(.68,.405,'本版不替换默认方案',fontsize=18,color='#A6531D',weight='bold')
 fig.text(.68,.35,'格式约束拒绝 ≠ 语义错误\n接口失败 ≠ 机制退步\n少产出导致少花费 ≠ 效率提升',fontsize=13,linespacing=1.8,color='#334D68')
 fig.text(.045,.13,'实际结论：分栏使检查对象更清楚，但当前实现未解决范围误读，并降低了最终稿覆盖。',fontsize=15,color='#173F73',weight='bold')
 fig.text(.045,.078,f"已知部分估费 ≥ {cost['cost']['known_part_normalized_peak_cny']:.6f} 元；3次失败费用未知。开发助手逐原文核验，非独立人审。",fontsize=11,color='#68788B')
 fig.text(.045,.04,'来源：本项目冻结日志与逐条审核 · 不是官方基准成绩，也不证明完整Agent准确率或正式记忆收益。',fontsize=11,color='#68788B')
 charts=OUT/'charts';charts.mkdir(exist_ok=True)
 for ext in ('png','svg'):
  path=charts/('scope-results.'+ext)
  if path.exists():raise FileExistsError(path)
  fig.savefig(path,dpi=180,facecolor=fig.get_facecolor())
 plt.close(fig)
 write_new(OUT/'report-manifest.public.json',{'at':utc_now(),'figure_input_sha256':file_hash(OUT/'comparison.public.json'),
  'prior_latest_sha256':hashlib.sha256(old).hexdigest(),'old_latest_preserved':True,
  'files':{str(path.relative_to(ROOT)):file_hash(path) for path in [docs/'results-20261203.md',docs/'failure-analysis-20261203.md',latest,charts/'scope-results.png',charts/'scope-results.svg']}})
 print(json.dumps({'rows':rows,'report':str(docs/'results-20261203.md')},ensure_ascii=False))

if __name__=='__main__':main()
