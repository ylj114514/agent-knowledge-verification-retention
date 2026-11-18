"""Make a report from finished real runs, never from planned or stub scores."""
import json
from pathlib import Path

from enterprise_agent.paper_reproduction_model import file_hash, utc_now, write_new

root = Path('D:/大四上实验课')
base = root / 'artifacts/memory_research/mr-v10'
versions = ('20261118-segments-v2', '20261118-fields')
summaries = [json.loads((base / v / 'summary.public.json').read_text(encoding='utf-8')) for v in versions]
audits = [json.loads((base / v / 'source-audit.public.json').read_text(encoding='utf-8')) for v in versions]
checks = json.loads((base / versions[1] / 'checks-full/result.public.json').read_text(encoding='utf-8'))
assert all(a['primary_archives'] == 128 and a['all_actual_inputs_match_freeze'] and
           a['all_source_fragments_exact'] and all(a['protected_files_unchanged'].values()) for a in audits)
assert checks['pytest_returncode'] == checks['ruff_returncode'] == 0 and checks['root_databases_unchanged']
table = ['| 轮次 / 组别 | 第1次 /32 | 第2次 /32 | 首次正确 /64槽 | 实际请求含重试 | 已知总token | 用量未知请求 | 已知部分峰时估算 /元 |',
         '| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |']
decisions = []
for num, summary in enumerate(summaries, 1):
    arms = list(summary['groups'])
    a, b = (summary['groups'][arm] for arm in arms)
    acceptable = all(b['per_repeat'][str(r)] >= a['per_repeat'][str(r)] for r in (1, 2)) and b['correct'] > a['correct']
    stable = acceptable and summary['task_cluster_95_interval'][0] > 0
    decisions.append({'round': num, 'candidate': arms[1], 'repeat_gate_met': acceptable,
                      'stable_accuracy_gate_met': stable, 'production_default_changed': False,
                      'knowledge_publication': 'not_published',
                      'decision': 'eligible_for_separate_validation' if acceptable else 'retain_research_option_reject_default_replacement'})
    for arm, group in summary['groups'].items():
        assert group['denominator'] == 64 and not group['statuses'].get('not_run')
        cost = group['peak_estimate_cny']
        known = cost.get('known_part_normalized_peak_cny')
        # Billing schema names are checked against persisted public results, not guessed silently.
        if known is None:
            print('COST_SCHEMA', cost)
            raise ValueError('Known-part cost field needs explicit mapping')
        table.append(f"| {num} / {arm} | {group['per_repeat']['1']} | {group['per_repeat']['2']} | {group['correct']} | {group['requests']} | {group['known_tokens']:,} | {group['unknown_usage_requests']} | {known:.6f} |")
total_requests = sum(a['actual_model_requests'] for a in audits)
total_tokens = sum(g['known_tokens'] for s in summaries for g in s['groups'].values())
diagnostics = json.loads((base / versions[1] / 'input-diagnostics.public.json').read_text(encoding='utf-8'))
blocks = []
for number, (version, summary, audit, decision) in enumerate(zip(versions, summaries, audits, decisions), 1):
    interval = summary['task_cluster_95_interval']
    blocks.append(f"""### 第{number}轮：{version}

候选相对对照平均分差为 {100 * summary['mean_accuracy_difference']:.3f} 个百分点，按32题成簇重抽样95%区间为 [{100 * interval[0]:.3f}, {100 * interval[1]:.3f}]。它是既用开发集的探索性结果，重复不是新样本。

预先约定的双重复采用门槛：{'通过' if decision['repeat_gate_met'] else '未通过'}；稳定准确率门槛：{'通过' if decision['stable_accuracy_gate_met'] else '未通过'}。当前生产默认仍未替换；新卡没有发布。

逐次配对（0为错/失败，1为对）：`{json.dumps(summary['paired'], ensure_ascii=False)}`。

双方首次均有返回的诊断子集：`{json.dumps(audit['successful_primary_pairs_diagnostic'], ensure_ascii=False)}`。它只帮助排查接口波动，不能代替全部计划槽的主要分母。

两组状态、拒答、恢复后正确数和已知/未知费用完整保留于 [summary.public.json](../../artifacts/memory_research/mr-v10/{version}/summary.public.json)；输入与原文核对见 [source-audit.public.json](../../artifacts/memory_research/mr-v10/{version}/source-audit.public.json)。
""")
report = f"""# MR10：两轮真实流程记忆研究结果

记录时间：{utc_now()}。两轮均已完成全部128个计划槽；合计256个首次读者槽，实际{total_requests}次模型请求（含传输重试），已知总用量{total_tokens:,} token。独立题数始终是同一32道公开开发题。实际完整Agent任务运行数为0，不能将读者问答次数改称Agent工作成功次数。

## 实际修改与论文依据

根据 [LongMemEval 2410.10813v2](https://arxiv.org/html/2410.10813v2) 的较小记忆单元与检索键/值设计，以及 [LongMemEval-V2 2605.12493v1](https://arxiv.org/html/2605.12493v1) 的原状态、事件与流程材料分层，完成两个受限文本适配。作者固定代码版本、逐项采用和未实现内容见 [papers.md](papers.md)。这是机制适配研究，既有两篇论文的深化，不宣称新增原创算法或完整复现作者成绩。

第一轮把长网页前缀窗口改为完整来源的原文片段检索。第二轮保持全文片段不变，仅使动作不参与BM25检索键，原动作仍随证据返回。原始资料、历史索引、主知识卡及状态机不变。两轮增加的源码与页面可从现有项目运行，且保留旧策略。

## 实际成绩与成本

{chr(10).join(table)}

首次失败、UNKNOWN和没有有效答案均计入上述固定分母。重试正确另列，不能倒填主成绩。使用固定官方确定性评分，未改变标签或因成绩不好换题。费用表为2026-11-18峰时单价下的已知部分估算；有用量未知请求，所以完整费用未知，不是账户账单，也不能据部分值断言总成本下降。缓存热度和网络耗时不自动归因于机制。

{chr(10).join(blocks)}

## 能确认的机制变化

第二轮28/32题来源状态选择改变、31/32题输入包改变。32个唯一输入中累计被装入的历史回复动作状态从43降为0；这不是43个独立事件去重计数。动作文本字节从32,886降至5,758，原文片段字节从527,427增至543,331。总包字节763,906与762,870，近似相同。见 [input-diagnostics](../../artifacts/memory_research/mr-v10/20261118-fields/input-diagnostics.public.json)。

因此，“动作不参与每片段排名”确实影响了证据组成；但内容占位减少、原文一致、来源数变多都不能直接证明回答更准。现有公开数据没有支持状态标签，未报告伪造的证据Recall。此轮未做新经验卡形成/审核实验，也没有测出Agent实际执行方法的采用率。

## 成功、失败与未确定事项

第一轮四题已逐段核查，见 [round1-cases.md](round1-cases.md)：003两个重复错变对，006两个重复对变错，001区分流程理解与模块名称匹配，013确认是无响应而非检索失败。核查16主请求、1重试及60原文片段，不额外调用模型；助手检查与独立人工审核分别标记。第一轮完整版证据较多仍可能丢掉字段关系说明，不能仅以token增加衡量经验质量。

最终选择以每轮预先协议为准，保留不提升和退步。两轮尚不能证明企业财务核验、中文任务、长期经验卡正确采用或网页操作成功率获得改善。新的独立留出与更细的流程片段验证需要另立实验，不能把本批题继续调参后叫未见测试。

## 工程验收与保存

完整隔离测试结果：`{json.dumps(checks['junit_counts'], ensure_ascii=False)}`，Ruff通过，运行前后5个根数据库及旁路文件哈希不变。两轮均有128次明确标记的离线模拟线缆检查，它们不是上述真实成绩。第二轮全部实际输入与冻结文件一致；原文字符片段逐项匹配、受保护文件均未变。冻结源码与输入哈希、独立账本、所有请求、失败和费用未知项均保留。

新增页面在现有“知识库与经验流程”内，显示真实两轮统计和完整32题原文对照；查看不会发起付费调用。见 [reproduce.md](reproduce.md)。第一轮原离线预检曾在Windows临时SQLite清理阶段失败，保存于20261118-segments；之后新建v2，用持久离线账本解决，不删除旧失败，也没有付费结果被覆盖。

收尾程序检查、四题助手语义核查与独立人工审核分开；本轮没有独立人工审核，没有发布新的正式知识卡。
"""
path = root / 'docs/memory-research-mr10/results.md'
assert not path.exists()
path.write_text(report, encoding='utf-8')
write_new(base / 'decisions.public.json', {'at': utc_now(), 'decisions': decisions,
    'source_summaries': {v: file_hash(base / v / 'summary.public.json') for v in versions},
    'new_card_approval': 'not_requested_not_published', 'original_default_preserved': True})
print(path)
