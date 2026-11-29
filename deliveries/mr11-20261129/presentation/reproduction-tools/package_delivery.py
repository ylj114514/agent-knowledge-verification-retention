from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
import hashlib, json, shutil, re, zipfile, xml.etree.ElementTree as ET
import argparse

parser=argparse.ArgumentParser()
parser.add_argument('--pptx',required=True)
parser.add_argument('--render',required=True)
args=parser.parse_args()
base=Path(__file__).parent
project=base/'recent_progress_20261129'
ppt=Path(args.pptx).resolve()
render=Path(args.render).resolve()
assert ppt.is_relative_to(project.resolve()) and render.is_relative_to(project.resolve())
dest=Path(r'C:\Users\52697\Desktop\大四上\近期成果展示_2026-11-29')
if dest.exists() and list(dest.iterdir()): raise SystemExit('Refuse overwrite nonempty delivery')
assert len(list(render.glob('slide-*.png')))==24
pdf=render/'近期成果汇报_20261129.pdf'
word=project/'exports/逐页讲解_近期成果汇报.docx'
assert pdf.is_file() and word.is_file()
sha=lambda p:hashlib.sha256(p.read_bytes()).hexdigest()
ns={'a':'http://schemas.openxmlformats.org/drawingml/2006/main'}
with zipfile.ZipFile(ppt) as z:
    slides=[n for n in z.namelist() if re.fullmatch(r'ppt/slides/slide\d+\.xml',n)]
    notes=[n for n in z.namelist() if re.fullmatch(r'ppt/notesSlides/notesSlide\d+\.xml',n)]
    tables=sum(len(ET.fromstring(z.read(n)).findall('.//a:tbl',ns)) for n in slides)
    assert len(slides)==24 and len(notes)==24 and tables==8 and z.testzip() is None
    images=len([n for n in z.namelist() if n.startswith('ppt/media/')])
w,h,gap,label=400,225,12,26
im=Image.new('RGB',(4*w+5*gap,6*(h+label)+7*gap),'#e8eef5')
d=ImageDraw.Draw(im)
font=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',16)
for i in range(24):
    x=gap+(i%4)*(w+gap); y=gap+(i//4)*(h+label+gap)
    tile=Image.open(render/f'slide-{i+1:02}.png').convert('RGB');tile.thumbnail((w,h));im.paste(tile,(x,y))
    d.text((x,y+h+4),f'{i+1:02} / 24',font=font,fill='#123A66')
overview=project/'analysis/24页总览.png';im.save(overview)
audit={'slides':24,'notes':24,'editable_native_tables':tables,'embedded_images':images,'pptx_sha256':sha(ppt),'pptx':str(ppt),'render_directory':str(render),'powerpoint_rendered_pages':24,'powerpoint_pdf':str(pdf),'package_crc_failure':None,'visual_review':'passed:24-page rendered overview and individual key pages inspected by presentation assistant;root also inspected overview and pages17,19,20','scope':'Candidate formation and bounded revision;not official task accuracy;no automatic publication or complete new Agent task','historical_screenshots':'pages4,5,7 from2026-11-17','today_screenshot':'page21 real component replay2026-11-29;no new model call'}
(project/'validation/pptx-content-audit.json').write_text(json.dumps(audit,ensure_ascii=False,indent=2),encoding='utf-8')
dest.mkdir(parents=True,exist_ok=True)
files={'近期成果汇报_知识库构建与知识沉淀机制.pptx':ppt,'近期成果汇报_知识库构建与知识沉淀机制.pdf':pdf,'逐页讲解_近期成果汇报.docx':word,'逐页讲解_近期成果汇报.md':project/'notes/total.md','24页总览.png':overview,'今日实验结果.png':project/'analysis/今日实验结果.png','项目总体架构.png':render/'slide-03.png','阅读与来源说明.md':base/'delivery-readme.md'}
for name,src in files.items(): shutil.copy2(src,dest/name)
manifest={'directory':str(dest),'source_project':str(project),'created':'2026-11-29','files':[{'name':f.name,'bytes':f.stat().st_size,'sha256':sha(f)} for f in dest.iterdir() if f.is_file()]}
(project/'validation/delivery-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps(manifest,ensure_ascii=False,indent=2))
