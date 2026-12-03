"""Build factual completion records only after the actual demo and full checks."""
import hashlib
import json
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path('D:/大四上实验课')
WORK = Path(__file__).parent
OUT = ROOT / 'artifacts/memory_research/mr-v11/20261202-draft-intake-v1'
CHECKS = OUT / 'checks-full-resume-20261203'
def read(path):
    return json.loads(path.read_text(encoding='utf-8-sig'))
def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()
def new(path, value):
    with path.open('x', encoding='utf-8') as stream:
        json.dump(value, stream, ensure_ascii=False, indent=2)

def main():
    demo = read(OUT / 'intake.public.json')
    verify = read(OUT / 'verification.public.json')
    checks = read(CHECKS / 'result.public.json')
    ui = read(OUT / 'ui-capture/acceptance.json')
    assert demo['status'] == 'completed' and verify['checks_passed']
    assert verify['original_databases_unchanged']
    assert checks['pytest_returncode'] == checks['ruff_returncode'] == 0
    assert checks['root_databases_unchanged'] and ui['passed']
    assert demo['model_requests'] == demo['published_cards'] == 0
    rows = verify['records']
    generated = [r for r in rows if r['archived_candidate_available']]
    absent = [r for r in rows if not r['archived_candidate_available']]
    counts = {name: sum(bool(r[name]) for r in generated) for name in (
        'idempotent', 'restart_same_draft', 'formal_search_excluded',
        'missing_validation_blocked', 'workflow_source_adapter_blocked')}
    counts.update(source_permission_narrowing=sum(r['source_permission_narrowing']['denied'] for r in generated),
                  generated=len(generated), absent=len(absent), fixed_slots=len(rows))
    baseline = read(OUT / 'baseline.public.json')
    preservation = []
    for entry in baseline['files']:
        p = ROOT / entry['path']
        preservation.append({'path': entry['path'], 'before_sha256': entry['sha256'],
                             'after_sha256': sha(p), 'unchanged': sha(p) == entry['sha256']})
    # Only the existing integration UI was intentionally extended; latest is updated below.
    assert all(r['unchanged'] or r['path'] == 'src/enterprise_agent/integration_ui.py' for r in preservation)
    record = {'schema_version': 'workflow-intake-completion-v1',
              'completed_at_utc': datetime.now(timezone.utc).isoformat(),
              'execution_date_beijing': '2026-12-03', 'original_plan_date': '2026-12-02',
              'kind': 'engineering_replay_of_archived_model_outputs',
              'model_requests': 0, 'agent_runs': 0, 'tokens': 0, 'model_cost_cny': 0,
              'published_cards': 0, 'official_task_accuracy': None,
              'counts': counts, 'import_status': dict(Counter(r['import_status'] for r in demo['records'])),
              'full_checks': checks['junit_counts'], 'ruff_returncode': 0,
              'original_databases_unchanged': True, 'ui_capture_passed': True,
              'program_checks': 'completed',
              'assistant_review': 'source and permission logic, demo receipts and UI reviewed',
              'independent_human_review': 'not_performed',
              'semantic_and_transfer_effect': 'not_evaluated',
              'preservation_before_latest_update': preservation}
    new(OUT / 'completion-20261203.public.json', record)
    new(OUT / 'checks-full/interruption.public.json', {
        'recorded_at_utc': datetime.now(timezone.utc).isoformat(),
        'status': 'interrupted_without_final_result', 'counts_as_passed': False,
        'observed': 'pytest log ended near 20 percent; process was absent and result.public.json was not produced',
        'cause': 'execution channel interrupted; no test assertion failure established',
        'replacement_checks': 'checks-full-resume-20261203', 'old_files_preserved': True})
    report = f'''# 工作流经验草稿接入验收（12月2日计划，12月3日补齐）

昨天的候选导入代码与页面已编写，但没有完成全量检查、真实归档演示、截图和交付。今天按用户要求恢复，所有实际执行时间保存在回执中，不补写成昨日完成。

本轮工程改进是把已有来源绑定的经验候选接入原KnowledgeStore。没有新模型调用、没有修改旧实验成绩，也没有将经验发布为正式知识。

## 实际过程和结果

输入固定为12月1日原始formation.public.json全部20槽，SHA256为160ed6dde5a2ac83c2dfc5486650d90dc51854cb913497051dfbc8be92f7c14b。不读评分标签筛选，不补造接口失败的两份内容。正式知识库只读备份到独立SQLite快照；真实导入在该快照执行。

|检查|实际结果|分母含义|
|---|---:|---|
|历史记录处理|{len(rows)}/20|原计划全部槽位|
|有稿并保存为draft|{len(generated)}/20|18份真实历史候选，另2份原先未生成|
|无稿拒绝并保留原因|{len(absent)}/2|原先两次失败，不是新增方法错误|
|重复导入仍返回同一卡片|{counts['idempotent']}/18|实际有稿候选|
|新Python进程读取同一草稿|{counts['restart_same_draft']}/18|实际有稿候选|
|收窄来源权限后拒绝读取|{counts['source_permission_narrowing']}/18|实际有稿候选|
|正式知识检索排除草稿|{counts['formal_search_excluded']}/18|实际有稿候选|
|缺少验证时发布校验拒绝|{counts['missing_validation_blocked']}/18|仅运行验证器，不调用审核操作|
|workflow来源不受正式发布适配器支持|{counts['workflow_source_adapter_blocked']}/18|单独检查来源适配器，保留阻断|

草稿保存完整原稿、来源版本/文件哈希/字符位置、形成请求ID、适用范围与待核状态。唯一导入键和SQLite事务保证卡片、版本、来源依赖、事件与导入映射一起保存，重复调用不重复建卡。读取入口重新核对来源和当前权限；该保证针对新read_import入口，不能泛称全部旧读取接口均新增了这一检查。

## 检查与展示

全量pytest结果：`{json.dumps(checks['junit_counts'], ensure_ascii=False)}`；Ruff通过。测试在隔离输入目录运行并禁用外部网络、清除密钥环境变量；原正式数据库运行前后哈希一致。

第一次完整检查在约20%时中断，未生成终态报告，不计通过；旧日志保留在checks-full。有效全量结果来自checks-full-resume-20261203。工程并发、来源变更、事务回滚和权限反例属于受控软件测试，不是公开基准能力成绩。

实际归档导入回执见intake.public.json，逐条验证见verification.public.json；原应用新增只读回执区，展示全部槽位、导入/重启读取/检索排除/发布阻断。页面打开不写正式数据库、不发模型请求。真实截图见ui-capture，工程流程图见charts。

## 论文借鉴和未完成部分

本轮复核ExpeL v3及作者代码e41ec9a24823e7b560c561ab191441b56d9bcefc，借鉴经验形成、保存和后续使用分开的设计。它不是本轮新发现的论文，也不是完整复现ExpeL算法；出处和采用边界见papers-20261202.md。

当前正式发布验证器还不支持workflow轨迹来源；没有具体新卡片发布授权，全部保持draft。语义正确性、跨任务适用性、Agent是否采用以及准确率/成本是否改善均没有由本轮证明。来源更新事件与正式workflow发布尚未接通。保存成功不等于知识已通过审核或已被有效使用。

## 使用与复现

启动原应用：`.\\.venv\\Scripts\\python.exe -m streamlit run app.py`，进入已有研究集成页面查看“候选草稿接入”。

工程演示命令：`.\\.venv\\Scripts\\python.exe scripts\\demo_workflow_draft_intake.py --root . --run-engineering-demo`。本机已运行；再次执行会拒绝覆盖已有输出，这属于预期保护。新一轮须先制定独立版本，不删除旧输出绕过限制。

接口：`import_workflow_draft(root, slot_id, actor_id=..., readable_ids=..., db_path=...)`和`read_import(...)`。导入为受信任开发接口，默认沿用原KnowledgeStore；本轮演示显式指定快照。它不提供模型审批能力，也不是公开网络登录系统。

程序检查与开发助手核查已执行，独立人工审核未发生。0次新Agent运行、0次模型请求、0 token、0元新增模型费；旧165次请求的费用仍归12月1日账本。工作耗时和软件检查不等同于模型费用。
'''
    path = ROOT / 'docs/memory-research-mr11/results-20261202.md'
    with path.open('x', encoding='utf-8') as stream:
        stream.write(report)
    latest = ROOT / 'docs/research-latest.md'
    old = latest.read_bytes()
    prefix = ('# 最新交付 · 2026-12-03（补齐12月2日计划）\n\n'
              '真实历史候选18份已在独立快照保存为未发布草稿；2份无稿记录按原失败拒绝。'
              '18份均通过幂等、新进程读取、权限收窄拒绝和正式检索排除检查。'
              '本轮0模型请求，未证明新增准确率或跨任务效果。\n\n'
              '[完整工程验收](memory-research-mr11/results-20261202.md) · '
              '[固定计划](memory-research-mr11/draft-intake-protocol-20261202.md)\n\n---\n\n').encode('utf-8')
    with (WORK / 'research-latest.before-resume.md').open('xb') as stream:
        stream.write(old)
    latest.write_bytes(prefix + old)
    assert latest.read_bytes()[len(prefix):] == old
    readme = '# 工作流候选草稿接入交付\n\n12月2日计划，12月3日实际完成验收与同步。\n\n'
    readme += '[详细结果](docs/memory-research-mr11/results-20261202.md) · [计划](docs/memory-research-mr11/draft-intake-protocol-20261202.md)\n\n'
    readme += '18份历史候选写入独立快照，保留2份历史无稿失败。正式发布0，新增模型请求0；这是工程接入，不是新准确率成绩。\n'
    with (WORK / 'delivery-readme.md').open('x', encoding='utf-8') as stream:
        stream.write(readme)
    print(json.dumps({'counts': counts, 'full_checks': checks['junit_counts'], 'report': str(path)}, ensure_ascii=False))

if __name__ == '__main__':
    main()
