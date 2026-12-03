"""Save explicit final checker correction and a compact local showcase."""
import json
import sys
from pathlib import Path
ROOT=Path('D:/大四上实验课');OUT=ROOT/'artifacts/memory_research/mr-v11/20261203-scope-fields-v1'
sys.path.insert(0,str(ROOT/'src'))
from enterprise_agent.paper_reproduction_model import write_new,file_hash,utc_now

def main():
 write_new(OUT/'checker-fix.public.json',{'at':utc_now(),'kind':'offline_checker_correction_not_model_improvement',
  'failed_check':'Compared entire source-bound draft, including added provenance/status fields, to original reference-ID-only draft',
  'observed_error':'AssertionError in self_check.py protected-fields equality',
  'cause':'The two records use intentionally different representation and metadata',
  'correction':'Bind the immutable original through the same registered quote reader, compare object/rules/method_steps content and locators, independently confirm before/after protection hashes and draft status',
  'mutation_guard':'Changing an original object text is detected; no protected-field assertion removed',
  'actual_model_requests_added':0,'frozen_experiment_changed':False,'semantic_scores_changed':False,
  'final_self_check_sha256':file_hash(OUT/'self-check.public.json')})
 dest=Path('C:/Users/52697/Desktop/大四上/研究成果_2026-12-03_范围核查')
 if dest.exists():raise FileExistsError('Preserve existing local showcase')
 dest.mkdir(parents=True)
 pairs=[(ROOT/'docs/memory-research-mr11/results-20261203.md','完整结果.md'),
  (ROOT/'docs/memory-research-mr11/failure-analysis-20261203.md','失败分析.md'),
  (ROOT/'docs/memory-research-mr11/papers-20261203.md','论文借鉴.md'),
  (OUT/'charts/scope-results-v2.png','真实对照结果.png'),
  (OUT/'ui-capture/overall.png','实际运行页面.png'),
  (OUT/'ui-capture/records.png','逐槽运行记录.png')]
 for source,name in pairs:
  with (dest/name).open('xb') as out:out.write(source.read_bytes())
 with (dest/'阅读说明.txt').open('x',encoding='utf-8') as f:
  f.write('先看真实对照结果.png，再读完整结果.md。当前分栏方案没有通过默认替换验收；154次真实请求，失败完整保留。\n这些是5份旧公开来源的开发回归，不是官方基准或完整Agent正确率。页面是实际运行摘要历史回放，不是实时调用。\n完整报告中相对链接以项目原目录为准：D:\\大四上实验课\\docs\\memory-research-mr11\\results-20261203.md\n')
 write_new(OUT/'desktop-delivery.public.json',{'at':utc_now(),'directory':str(dest),'files':[{'path':p.name,'sha256':file_hash(p),'bytes':p.stat().st_size} for p in sorted(dest.iterdir())]})
 print(str(dest))

if __name__=='__main__':main()
