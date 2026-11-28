from pathlib import Path
import sys,shutil,xml.etree.ElementTree as ET,json,importlib.util,re

B=Path(__file__).parent;P=B/'recent_progress_20261128';OLD=P/'sources/previous-svg'
H=B/'drawing_helpers.py'
if not H.exists():
 text=Path(r'C:\Users\52697\Documents\Codex\2026-09-22\new-chat\build_recent_progress_slides.py').read_text(encoding='utf-8').split('def first_five():')[0]
 text=text.replace("P=Path(r'D:\\大四上实验课\\artifacts\\presentation\\recent-progress-20261127\\recent_progress_20261127')",f'P=Path({str(P)!r})').replace('/ 20','/ 22').replace('2026.11.27','2026.11.28')
 H.write_text(text,encoding='utf-8')
s=importlib.util.spec_from_file_location('helpers',H);h=importlib.util.module_from_spec(s);s.loader.exec_module(h)
NS='http://www.w3.org/2000/svg';ET.register_namespace('',NS)

def copy_slide(f):
 i=int(f.name[:2]);j=i if i<=17 else i+2
 t=f.read_text(encoding='utf-8').replace(f'{i:02d} / 20',f'{j:02d} / 22').replace('2026.11.27','2026.11.28')
 if i==1:t=t.replace('2026 年 11 月 27 日','2026 年 11 月 28 日')
 if i==2:t=t.replace('近期真实研究','历史形成研究').replace('3轮 / 48次经验形成请求','11/19—26：48次形成请求').replace('今日结果独立记录','11/27与11/28结果独立记录')
 if i==16:t=t.replace('今天的改动：先修共同结构，再谈机制收益','11/27共同修复：先修结构，再谈收益')
 if i==17:
  t=t.replace('今天的真实结果：结构恢复，语义仍有缺口','11/27回归：结构恢复，语义仍有缺口')
  t=t.replace('昨天0/10 → 今天恢复','11/26零通过 → 11/27恢复')
 if i==19:
  t=t.replace('11/27真实结果页面截屏','11/28真实结果页面截屏')
  t=t.replace('today-result.png','revision-result.png')
 (P/'svg_output'/f'{j:02d}_{f.name[3:]}').write_text(t,encoding='utf-8')

if sys.argv[1]=='first':
 for f in sorted(OLD.glob('*.svg'))[:5]:copy_slide(f)
else:
 for f in sorted(OLD.glob('*.svg'))[5:]:copy_slide(f)
 st=h.base(18,'11/28：先提具体问题，再修订经验草稿',source='Self-Refine 2303.17651v2 单轮适配；固定5份指南；不是作者七任务复现或新算法首创')
 st+=h.group('p18-source',56,151,1168,92,h.rect(56,151,1168,92,h.C['pale'],8)+h.txt('共同起点：同一原文 + 昨日第1次 REF 草稿',80,187,26,h.C['navy'],True)+h.txt('每组10个最终槽；每槽最多2请求；标签与昨日核查意见不提供给模型。',80,225,22))
 for group,y,c1,c2,fill in [('DIRECT',280,'依据原文直接修订','再依据原文修订',h.C['pale']),('CRITIQUE',444,'写出具体问题 + 原文编号','核对原文，参考批评修订','#EAF5F3')]:
  inner=h.txt(group,68,y+38,26,h.C['blue'],True)+h.txt('同一模型与来源',68,y+74,20,h.C['gray'])
  inner+=h.rect(283,y,380,119,fill,8)+h.txt('第一步',305,y+36,20,h.C['gray'])+h.txt(c1,305,y+79,24,h.C['navy'],True)
  inner+=h.line(674,y+60,727,y+60,h.C['blue'],2,True)
  inner+=h.rect(740,y,484,119,fill,8)+h.txt('第二步 · 公共提示一致',762,y+36,20,h.C['gray'])+h.txt(c2,762,y+79,24,h.C['navy'],True)
  st+=h.group('p18-'+group,56,y,1168,119,inner)
 st+=h.note('p18-boundary','只评分预定最终稿，不挑中间最好结果；模型批评是建议，不是审核或发布许可。',y=609,color=h.C['amber'])
 h.save(18,'原文批评与双步修订',st)
 st=h.base(19,'11/28结果：局部改善，没有整体净收益证据',source='20261128-source-revision-v1；39请求均返回、0重试；5个独立来源，固定清单54项/组')
 st+=h.table('p19-results',56,150,1168,['观察项','DIRECT 两次修订','CRITIQUE 批评后修订'],[
  ['最终输出与原文绑定','10/10','9/10'],
  ['原文清单支持','42/54','41/54'],
  ['待核 / 明确矛盾','12 / 0','4 / 2'],
  ['实际请求（完整两阶段）','20','19'],
  ['已知 token（完整两阶段）','152,496','139,930'],
  ['实际价费用估算 / 元','0.125182','0.136322（+8.9%）'],
 ],[440,340,388],rh=52,fs=22)
 st+=h.group('p19-semantic',56,530,1168,77,h.txt('19份最终候选均需修订，另1份未核；CRITIQUE有7项未评分，保留在分母内。',56,548,20,h.C['gray'])+h.txt('失败原因：批评输出9项，超过冻结上限8项；第二步未执行。不是网络故障。',56,574,20,h.C['gray'])+h.txt('同次t62：DIRECT 3/7，CRITIQUE 6/7；仍出现新矛盾，不能外推任务收益。',56,600,20,h.C['gray']))
 st+=h.note('p19-boundary','批评组成本更高且出现新矛盾；少跑一次第二步，不能把token减少认定为效率提升。',y=613,color=h.C['amber'])
 h.save(19,'今日真实修订对照',st)
 print('authored all22slides')
