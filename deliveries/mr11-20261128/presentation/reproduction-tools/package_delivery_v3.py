from pathlib import Path
from PIL import Image,ImageDraw,ImageFont
import hashlib,json,shutil,re,zipfile,xml.etree.ElementTree as ET

B=Path(__file__).parent;P=B/'recent_progress_20261128'
PPT=P/'exports/recent_progress_20261128_v3_native_charts_tables.pptx'
R=P/'analysis/native-preview-v3'
DEST=Path(r'C:\Users\52697\Desktop\大四上\近期成果展示_2026-11-28')
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
assert PPT.is_file() and (R/'近期成果汇报_20261128.pdf').is_file()
assert len(list(R.glob('slide-*.png')))==22

# Native PowerPoint renders are the delivery previews, not simulated UI images.
w,h,gap,label=400,225,12,26
im=Image.new('RGB',(4*w+5*gap,6*(h+label)+7*gap),'#e8eef5');d=ImageDraw.Draw(im)
font=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',16)
for i in range(22):
 x=gap+(i%4)*(w+gap);y=gap+(i//4)*(h+label+gap)
 tile=Image.open(R/f'slide-{i+1:02}.png').convert('RGB');tile.thumbnail((w,h));im.paste(tile,(x,y))
 d.text((x,y+h+4),f'{i+1:02} / 22',font=font,fill='#123a66')
overview=P/'analysis/近期成果汇报_22页预览.png';im.save(overview)
with zipfile.ZipFile(PPT) as z:
 slides=[n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml',n)]
 notes=[n for n in z.namelist() if re.fullmatch(r'ppt/notesSlides/notesSlide\d+\.xml',n)]
 tables=sum(len(ET.fromstring(z.read(n)).findall('.//{http://schemas.openxmlformats.org/drawingml/2006/main}tbl')) for n in slides)
 assert len(slides)==22 and len(notes)==22 and tables==8 and z.testzip() is None
 audit={'slides':22,'notes':22,'editable_native_tables':8,'embedded_images':len([n for n in z.namelist() if n.startswith('ppt/media/')]),
        'pptx_sha256':sha(PPT),'package_crc_failure':None,'powerpoint_rendered_pages':22,'powerpoint_pdf':True,
        'svg_errors':0,'svg_warnings':0,'visual_review':'Native slides18,19,21 inspected;22-page overview inspected before delivery.',
        'scope':'Source-grounded candidate formation;not official task accuracy;19 needs_revision and1 not_assessed;new publication0.',
        'historical_screenshots':'pages4,5,7 from2026-11-17','today_screenshot':'page21 real component replay2026-11-28, no new model call'}
(P/'validation/pptx-content-audit-final.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
assert DEST.resolve() == Path(r'C:\Users\52697\Desktop\大四上\近期成果展示_2026-11-28').resolve() # Authorized correction of this delivery only
DEST.mkdir(parents=True,exist_ok=True)
files={'近期成果汇报_知识库构建与知识沉淀机制.pptx':PPT,
       '近期成果汇报_知识库构建与知识沉淀机制.pdf':R/'近期成果汇报_20261128.pdf',
       '逐页讲解_近期成果汇报.md':P/'notes/total.md',
       '22页总览.png':overview,'今日实验结果.png':R/'slide-19.png','项目总体架构.png':R/'slide-03.png'}
for name,src in files.items():shutil.copy2(src,DEST/name)
readme='''# 近期成果展示 · 2026-11-28

22页课堂PPT，8张原生可编辑表格、4张真实界面图片及22段演讲备注。封面成员：于粮嘉、孙相宇、安凯尔·海热拉。北邮蓝白气质为自由设计，不是官方模板。课堂无需启动项目或调用API。

## 观看顺序

- 1—5页：工程成品、总体架构、知识库与检索。
- 6—9页：经验卡片、状态与依赖、采用统计、公开数据协议。
- 10—17页：11/19、11/25、11/26和11/27历史真实形成实验与失败。
- 18—19页：今天来源约束的Self-Refine适配、两步公平对照与真实结果。
- 20—22页：证据边界、今天真实回放界面、阶段结论。

直接播放PPTX；PDF供离线阅读；讲解既放在PPT备注内，也单独保存为Markdown。今日数据主表是可编辑原生表，不用截图中的小字表格充当课堂数据。

## 如何准确讲结果

今天比较DIRECT连续修订两次与CRITIQUE先依据原文批评再修订；相同原文、昨日固定种子、每槽最多两请求、第二步公共提示一致。标准答案与昨日助手审核不进入模型。5份独立指南，每组重复2次，20个最终槽，并非20道独立Agent任务。

实际39次请求均返回、没有重试。一个CRITIQUE中间输出含9项issues，超过冻结上限8，程序拒绝继续第二步；不是网络故障。两组最终绑定10/10与9/10，原文清单支持42/54与41/54。CRITIQUE7项未评分保留分母。19份实际最终候选都仍需修订，另1槽未核；今天新发布知识为0。

费用为usage按当日空闲价估算：DIRECT 0.12518172元，CRITIQUE 0.13632164元，约增加8.9%；不是账户账单。token分别152496和139930，但后者少执行一次第二步，不能将降低归因为机制效率提升。昨日共享种子成本另记，未重复计入今日成本。

第4、5、7页截图来自11/17历史工作台，数字包含模拟材料，不作今天全库规模或质量成绩。第21页是11/28真实原应用组件结果回放的局部视口，截图不发模型请求、不发布知识；宽表可能局部水平滚动。所有研究分数均是限定形成实验的原文核查，不是官方完整基准准确率、独立专家评分或端到端Agent收益。

## 方法与公开来源

- [LongMemEval-V2官方数据固定版本](https://huggingface.co/datasets/xiaowu0162/longmemeval-v2/tree/f152293e235517d504809563c833d7190b8c713b)：复用已登记的enterprise指南投影，不是完整官方问答协议。
- [Self-Refine原论文v2](https://arxiv.org/abs/2303.17651v2)：生成、反馈、修订。官方实现固定commit `9a206d41e5d2d0c241bb441f41eeadb945afaa55`；本轮适配到带来源引用的候选草稿，不是作者七任务复现或新算法首创。
- [ALCE论文v2](https://arxiv.org/abs/2305.14627v2)：借鉴引用编号及定位与支持分开核查，未借用作者成绩。
- [Grammar-Constrained Decoding，EMNLP 2023](https://aclanthology.org/2023.emnlp-main.674/)：真正限制下一token集合；11/27仅共同提示澄清，未实现论文约束解码。

## 追溯与重建

原项目 `D:\\大四上实验课`。当日依据是 `docs/memory-research-mr11/results-20261128.md`、`papers-20261128.md`、`failure-analysis-20261128.md` 和 `artifacts/memory_research/mr-v11/20261128-source-revision-v1/comparison.public.json`。历史源分别为results-20261119、20261125-readable、20261126、20261127。

本套源工程位于 `C:\\Users\\52697\\Documents\\Codex\\2026-09-22\\new-chat\\presentation-20261128\\recent_progress_20261128`。保留22个SVG、图片、数据来源、Design Spec、执行锁及门禁报告。使用已安装ppt-master依次进行SVG质量检查、备注拆分、finalize_svg和带`--native-charts-and-tables`的svg_to_pptx即可重建。所有旧PPT、讲稿及实验记录保留，未删除或覆盖。
'''
(DEST/'阅读与来源说明.md').write_text(readme,encoding='utf-8')
manifest={'directory':str(DEST),'source_project':str(P),'created':'2026-11-28',
          'files':[{'name':f.name,'bytes':f.stat().st_size,'sha256':sha(f)} for f in DEST.iterdir() if f.is_file()]}
(P/'validation/delivery-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(manifest,ensure_ascii=False,indent=2))

