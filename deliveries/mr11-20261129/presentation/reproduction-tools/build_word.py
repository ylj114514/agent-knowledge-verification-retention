from pathlib import Path
import re, json, hashlib, datetime
from docx import Document
from docx.shared import Pt, Cm, RGBColor
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.enum.text import WD_ALIGN_PARAGRAPH

base = Path(__file__).parent
project = base / 'recent_progress_20261129'
src = project / 'notes/total.md'
dst = project / 'exports/逐页讲解_近期成果汇报.docx'
if dst.exists():
    raise SystemExit('Refuse overwrite existing Word output')
text = src.read_text(encoding='utf-8-sig')
parts = re.split(r'^# (\d{2})_(.+)\s*$', text, flags=re.M)
slides = [(int(parts[i]), parts[i+1].strip(), re.sub(r'^---\s*$', '', parts[i+2], flags=re.M).strip()) for i in range(1, len(parts), 3)]
assert len(slides) == 24 and [s[0] for s in slides] == list(range(1, 25))
doc = Document()
sec = doc.sections[0]
sec.page_height = Cm(29.7)
sec.page_width = Cm(21)
sec.top_margin, sec.bottom_margin = Cm(2.1), Cm(2)
sec.left_margin = sec.right_margin = Cm(2.2)
sec.footer_distance = Cm(1)
for name, size in [('Normal', 11), ('Title', 23), ('Subtitle', 11), ('Heading 1', 15)]:
    st = doc.styles[name]
    st.font.name, st.font.size, st.font.color.rgb = 'Microsoft YaHei', Pt(size), RGBColor(0,0,0)
    rf = st.element.get_or_add_rPr().get_or_add_rFonts()
    for k, v in [('eastAsia','微软雅黑'), ('ascii','Calibri'), ('hAnsi','Calibri')]: rf.set(qn('w:'+k), v)
    for border in st.element.findall('.//' + qn('w:pBdr')): border.getparent().remove(border)
    st.paragraph_format.widow_control = True
normal = doc.styles['Normal'].paragraph_format
normal.line_spacing, normal.space_after = 1.35, Pt(7)
heading = doc.styles['Heading 1'].paragraph_format
heading.space_before, heading.space_after, heading.keep_with_next = Pt(15), Pt(8), True
doc.add_paragraph('知识库构建与知识沉淀机制研究', 'Title')
doc.add_paragraph('近期成果汇报逐页讲解', 'Subtitle')
doc.add_paragraph('于粮嘉  孙相宇  安凯尔·海热拉  ｜  2026年11月29日', 'Subtitle')
doc.add_paragraph('本稿按24页PPT顺序讲解，介绍现有知识库成品、受管理的知识沉淀机制，以及截至11月29日的真实形成与修订实验。请把程序检查、助手语义核查、实际任务效果分别说明；课堂不需要现场调用模型。')
source_body = []
for n, title, body in slides:
    title = re.sub(r'[_：:，,、。！？!?；;—－\-]', ' ', title)
    doc.add_paragraph(f'第{n}页  {title}', 'Heading 1')
    source_body.append(body)
    sentences = re.findall(r'.*?[。！？](?:[”’])?|.+$', body, re.S)
    buf = ''
    for sentence in sentences:
        buf += sentence
        if len(buf) >= 180:
            doc.add_paragraph(buf.strip()); buf = ''
    if buf.strip(): doc.add_paragraph(buf.strip())
footer = sec.footer.paragraphs[0]
footer.alignment = WD_ALIGN_PARAGRAPH.CENTER
footer.add_run('第 ')
field = OxmlElement('w:fldSimple'); field.set(qn('w:instr'), 'PAGE'); footer._p.append(field)
footer.add_run(' 页')
for run in footer.runs: run.font.size = Pt(9); run.font.color.rgb = RGBColor(90,90,90)
doc.core_properties.title = '知识库构建与知识沉淀机制研究 近期成果汇报逐页讲解'
doc.core_properties.subject = '24页PPT课堂讲解稿'
doc.core_properties.author = '于粮嘉、孙相宇、安凯尔·海热拉'
dst.parent.mkdir(exist_ok=True)
doc.save(dst)
actual, collect = [], False
for p in Document(dst).paragraphs:
    if p.style.name == 'Heading 1': collect = True; continue
    if collect: actual.append(p.text)
norm = lambda s: re.sub(r'\s+', '', s)
assert norm(''.join(actual)) == norm(''.join(source_body))
sha = lambda p: hashlib.sha256(p.read_bytes()).hexdigest()
report = {'created':datetime.datetime.now(datetime.timezone.utc).isoformat(), 'source':str(src), 'source_sha256':sha(src), 'docx':str(dst), 'docx_sha256':sha(dst), 'slide_sections':24, 'body_text_matches_source_ignoring_whitespace':True, 'render_status':'pending'}
(project / 'validation/word-generation.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(dst)
