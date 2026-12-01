"""Append a dated result entry, preserve prior bytes, assemble local showcase."""
import hashlib
import json
import shutil
from pathlib import Path
ROOT=Path('D:/大四上实验课');WORK=Path(__file__).parent
OUT=ROOT/'artifacts/memory_research/mr-v11/20261201-factored-check-v1'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def new(p,s):
 p.parent.mkdir(parents=True,exist_ok=True)
 with p.open('x',encoding='utf-8') as f:f.write(s)
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()

def main():
 c=read(OUT/'comparison.public.json');a=read(OUT/'source-audit.public.json')
 assert c['status']=='completed_assistant_review' and a['all_frozen_files_match']
 g=c['metrics']['groups']
 prefix=f'''# 最新研究成果 · 2026-12-01

新增逐问核查的DRAFT/BLIND配对：回答时是否看旧稿是唯一主要因素，两组共用问题、完整原文与受限PATCH。

|固定观察量|DRAFT看旧稿|BLIND不看旧稿|
|---|---:|---:|
|最终来源绑定输出|8/10|10/10|
|逐问整答得到原文支持（助手核查）|34/70|50/70|
|原明确矛盾完整修复|0/6（1项未评）|1/6|
|新增明确矛盾|1|2|
|全组已知token（含诊断）|467806|396222|
|全组已知部分费用估算/元|≥0.19110216|0.15592152|

5个历史来源、35个原未知项，每组两次重复；实际163首请求+2诊断=165请求，已知892437 token。DRAFT两次首请求网络失败，2次诊断不替代、2份最终修订未运行，费用未知不能计零。共享规划估费0.032582元，全轮已知部分0.37960568元，非账户账单。

另列8个共同完成配对：原明确错误修复0/5对1/5、合理未知保留35/36对36/36。完整配对QA+PATCH的费用估计0.16794756对0.12560196、token375448对305972；属于可观察的子集成本变化，不能将接口差异或缓存变化当作机制提升。

结果支持进一步检验隔离旧稿，但不足证明稳定提高Agent准确率。新错误和旧错误仍在，全部候选未发布。没有运行完整Agent新任务；5份旧来源不是165道独立测试题。

[详细结果](memory-research-mr11/results-20261201.md) · [失败与局限](memory-research-mr11/failure-analysis-20261201.md) · [冻结方案](memory-research-mr11/factored-check-protocol-20261201.md) · [论文适配](memory-research-mr11/papers-20261201.md)

---

'''
 latest=ROOT/'docs/research-latest.md'
 old=latest.read_bytes();old_hash=sha(latest)
 if b'# \xe6\x9c\x80\xe6\x96\xb0\xe7\xa0\x94\xe7\xa9\xb6\xe6\x88\x90\xe6\x9e\x9c \xc2\xb7 2026-12-01' in old[:120]:raise FileExistsError('Latest already updated')
 with (WORK/'research-latest.before.md').open('xb') as f:f.write(old)
 assert sha(latest)==old_hash
 latest.write_bytes(prefix.encode('utf-8')+old)
 assert latest.read_bytes()[len(prefix.encode('utf-8')):]==old
 new(OUT/'latest-preservation.public.json',json.dumps({'old_sha256':old_hash,'new_sha256':sha(latest),'old_bytes_preserved_after_prefix':True},indent=2))
 readme='''# 2026-12-01：逐问核查时是否隐藏旧稿

本包是既有项目的增量研究记录。165次真实模型请求；5份历史公开指南，非165道测试题或官方LongMemEval任务分数。DRAFT与BLIND只改变回答时能否看到旧草稿，其余问题、来源与修订工具相同。

助手逐原文核查：整答支持34/70对50/70；原明确矛盾完整修复0/6对1/6（DRAFT其中1项因网络失败未评）；新增明确矛盾1对2。两次网络失败保留，18/20最终输出不是正确率。全部候选未发布；没有新的完整Agent任务或跨会话采用成绩。

全轮已知892437 token，已知部分估费≥¥0.37960568，2次用量未知；不是账户账单。8个双方完成配对的成本另列，不能隐去失败或把网络差异当效果。结论是有局部修复及较低输入开销的迹象，仍未证明稳定准确率收益。

## 阅读顺序

1. docs/memory-research-mr11/results-20261201.md：实际结果与全部分母。
2. 同目录failure-analysis-20261201.md：改对、未改对、引入错误与接口失败。
3. factored-check-protocol-20261201.md及papers-20261201.md：冻结方案、CoVe适配和RARR受限维护。
4. artifacts/memory_research/mr-v11/20261201-factored-check-v1/：comparison、formation、evaluator、成本、审计、截图与图表。

## 代码与复现边界

这是相对deliveries/mr11-20261129的增量包，不包含完整依赖环境。先取前版代码快照，再覆盖本包src、scripts和tests；Python环境、注册原始资料及本地运行数据库须在授权环境中另行准备。完整原请求仅留本机runtime，不随共享包上传。reproduction-tools保存本次本机辅助脚本，有明确Windows绝对路径和前版辅助依赖；不是一键跨平台安装器。

新增模块workflow_factored_check负责问题规划、单问新上下文与来源绑定；run_memory_research_v11_factored_check使用独立冻结与账本；workflow_factored_ui是原应用中的只读归档回放。保存结果不会自动发布知识或调用模型。

实际检查3108 passed、1 skipped，Ruff通过；35个回答上下文成对检查只差旧稿字段；165请求与账本对账，旧冻结及5个根数据库保持一致。程序检查不证明语义，语义评分为开发助手而非独立专家审核。

原论文方法为启发与局部适配，不声称完整复现作者系统；本轮正式知识卡发布0、完整Agent运行0。旧课堂PPT仍在11/29交付，不把旧PPT改称包含今日成绩。
'''
 new(WORK/'delivery-readme.md',readme)
 desktop=Path('C:/Users/52697/Desktop/大四上/研究成果_2026-12-01')
 desktop.mkdir(exist_ok=False)
 for name in ('results-20261201.md','failure-analysis-20261201.md','papers-20261201.md'):
  shutil.copy2(ROOT/'docs/memory-research-mr11'/name,desktop/name)
 for source in (OUT/'charts').glob('*.png'):shutil.copy2(source,desktop/source.name)
 for name in ('overall.png','BLIND-revision.png','DRAFT-revision.png'):
  source=OUT/'ui-capture-v2'/name
  if source.is_file():shutil.copy2(source,desktop/name)
 new(desktop/'阅读说明.md',readme)
 print(json.dumps({'latest_updated':True,'desktop':str(desktop),'files':len(list(desktop.iterdir()))},ensure_ascii=False))

if __name__=='__main__':main()
