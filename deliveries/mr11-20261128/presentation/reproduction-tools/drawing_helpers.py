from pathlib import Path
import json, html, sys

P=Path('C:\\Users\\52697\\Documents\\Codex\\2026-09-22\\new-chat\\presentation-20261128\\recent_progress_20261128')
O=P/'svg_output'
C={'navy':'#123A66','blue':'#1677C8','teal':'#007F83','text':'#20364E','gray':'#61758C','pale':'#F3F7FB','line':'#D8E3ED','white':'#FFFFFF','red':'#B44343','amber':'#A16A16'}
E=lambda s:html.escape(str(s),quote=True)

def rect(x,y,w,h,fill,rx=0,stroke=None,sw=1):
 return f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"'+(f' stroke="{stroke}" stroke-width="{sw}"' if stroke else '')+'/>'
def line(x1,y1,x2,y2,color=None,sw=2,arrow=False,dash=False):
 return f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{color or C["line"]}" stroke-width="{sw}"'+(' marker-end="url(#arrow)"' if arrow else '')+(' stroke-dasharray="6,4"' if dash else '')+'/>'
def txt(text,x,y,size=24,color=None,bold=False,anchor='start',leading=None):
 ls=str(text).split('\n');leading=leading or round(size*1.4)
 return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color or C["text"]}" font-weight="{"bold" if bold else "normal"}" text-anchor="{anchor}">'+''.join(f'<tspan x="{x}" y="{y+i*leading}">{E(t)}</tspan>' for i,t in enumerate(ls))+'</text>'
def group(key,x,y,w,h,inner):return f'<g id="{key}" data-pptx-bounds="{x} {y} {w} {h}">{inner}</g>'
def image(name,x,y,w,h):return f'<image href="../images/{name}" x="{x}" y="{y}" width="{w}" height="{h}" preserveAspectRatio="xMidYMid meet"/>'
def label(k,t,x,y,w=300,fill=None,color=None):return group(k,x,y,w,35,rect(x,y,w,35,fill or C['pale'],5)+txt(t,x+12,y+24,20,color or C['blue'],True))
def panel(key,x,y,w,h,title,body,fill=None,color=None):
 return group(key,x,y,w,h,rect(x,y,w,h,fill or C['pale'],12)+txt(title,x+24,y+40,24,color or C['navy'],True)+txt(body,x+24,y+82,22,C['text'],leading=33))
def note(key,text,x=56,y=603,w=1168,color=None):
 return group(key,x,y,w,47,rect(x,y,w,47,C['pale'],6)+rect(x,y,4,47,color or C['blue'])+txt(text,x+18,y+30,20,color or C['text']))
def table(key,x,y,width,headers,rows,widths=None,rh=55,fs=22):
 widths=widths or [width/len(headers)]*len(headers);hh=57;height=hh+rh*len(rows)
 cellstyles={'fill':C['white'],'color':C['text'],'font_size':fs,'padding':{'left':15,'right':15,'top':8,'bottom':8},'valign':'middle','align':'l','borders':{a:{'style':'none'} for a in ['top','bottom','left','right']}}
 cols=[];data=[];parts=[]
 allrows=[headers]+rows
 for ir,row in enumerate(allrows):
  yy=y+(0 if ir==0 else hh+(ir-1)*rh);hr=hh if ir==0 else rh
  fill=C['navy'] if ir==0 else (C['pale'] if ir%2==1 else C['white'])
  xx=x;js=[]
  for j,v in enumerate(row):
   t=str(v);col=C['white'] if ir==0 else C['text'];b=(ir==0 or j==0)
   # Semantic columns hold natural-language values; preserving natural widths keeps ratios legible.
   align='l' if j==0 else 'ctr';ax=xx+15 if align=='l' else xx+widths[j]/2
   parts.append(rect(xx,yy,widths[j],hr,fill))
   parts.append(txt(t,ax,yy+hr/2+fs*.35-(len(t.split('\n'))-1)*fs*.625,fs,col,b,'start' if align=='l' else 'middle',leading=fs*1.25))
   parts.append(line(xx,yy+hr,xx+widths[j],yy+hr,C['line'],1))
   js.append({'text':t,'fill':fill,'color':col,'bold':b,'align':align,'font_size':fs,'borders':{'bottom':{'style':'solid','color':C['line'],'width':1}}})
   xx+=widths[j]
  if ir==0:cols=js
  else:data.append(js)
 payload={'schema':'ppt-master.semantic-table.v2','name':key,'x':x,'y':y,'width':width,'height':height,'columns':cols,'rows':data,'column_widths':widths,'row_heights':[hh]+[rh]*len(rows),'defaults':{'cell':cellstyles}}
 return f'<g id="{key}" data-pptx-bounds="{x} {y} {width} {height}" data-pptx-replace-with="table"><metadata type="application/json">{E(json.dumps(payload,ensure_ascii=False))}</metadata>'+''.join(parts)+'</g>'
def base(i,title,kicker='近期成果 / KNOWLEDGE LAB',source='',dark=False,role='content'):
 bg=C['navy'] if dark else C['white'];fg=C['white'] if dark else C['navy']
 s=f'<svg xmlns="http://www.w3.org/2000/svg" width="1280" height="720" viewBox="0 0 1280 720" font-family="Microsoft YaHei, Arial" font-size="24" data-pptx-page-role="{role}"><defs><marker id="arrow" markerWidth="8" markerHeight="8" refX="7" refY="4" orient="auto"><polygon points="0,0 8,4 0,8" fill="{C["blue"]}"/></marker></defs>'
 s+=f'<rect id="background" data-pptx-role="background" x="0" y="0" width="1280" height="720" fill="{bg}"/>'
 if title:s+=group('header',56,32,1168,94,txt(kicker,56,50,16,C['gray'] if not dark else '#B6CEE5',True)+txt(title,56,107,36,fg,True))
 s+=f'<line id="footer-rule" data-pptx-role="footer" x1="56" y1="674" x2="1224" y2="674" stroke="{C["line"] if not dark else "#345879"}" stroke-width="1"/>'
 s+=group('footer',56,682,1168,24,txt(source or '知识库构建与知识沉淀机制研究 · 2026.11.28',56,701,16,C['gray'] if not dark else '#B6CEE5')+txt(f'{i:02d} / 22',1224,701,16,C['gray'] if not dark else '#B6CEE5',anchor='end'))
 return s
def save(i,title,s):
 out=O/f'{i:02d}_{title}.svg';out.write_text(s+'</svg>',encoding='utf-8');return out

