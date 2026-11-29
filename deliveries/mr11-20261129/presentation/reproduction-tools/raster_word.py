from pathlib import Path
import json, hashlib
import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
root=Path(__file__).parent/'recent_progress_20261129'
render=root/'analysis/word-preview'
pdf=render/'speaker-notes.pdf'
doc=pdfium.PdfDocument(pdf)
images=[]
for i in range(len(doc)):
    image=doc[i].render(scale=150/72).to_pil()
    path=render/f'page-{i+1:02}.png'
    image.save(path); images.append(path)
cols=3; rows=(len(images)+cols-1)//cols
overview=Image.new('RGB',(cols*400+40,rows*590+40),'#E8EEF5')
draw=ImageDraw.Draw(overview);font=ImageFont.truetype(r'C:\Windows\Fonts\msyh.ttc',16)
for i,path in enumerate(images):
    img=Image.open(path).convert('RGB');img.thumbnail((380,550))
    x=20+(i%cols)*400;y=20+(i//cols)*590
    overview.paste(img,(x,y));draw.text((x,y+555),f'{i+1}',font=font,fill='#123A66')
overview.save(render/'overview.png')
report={'pdf':str(pdf),'render_pages':len(images),'images':[str(x) for x in images],'renderer':'Microsoft Word COM plus bundled pypdfium2 at150dpi','review':'pending explicit visual inspection','pdf_sha256':hashlib.sha256(pdf.read_bytes()).hexdigest()}
(root/'validation/word-render.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
print(json.dumps({'pages':len(images),'overview':str(render/'overview.png')}))
