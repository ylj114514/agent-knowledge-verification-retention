import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit
work=Path(__file__).parent
sys.path.insert(0,str(work.parent/'frontend-refresh-20261117/browser-tools'))
from playwright.sync_api import sync_playwright
out=work/'ui-capture-v2';out.mkdir(exist_ok=False)
source=Path('D:/大四上实验课/artifacts/memory_research/mr-v11/20261125-multirule-v2/formation.public.json')
before=hashlib.sha256(source.read_bytes()).hexdigest()
report={'kind':'actual_component_real_result_replay_not_new_model_call','pages':[],'errors':[]}
try:
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True,args=['--no-proxy-server','--disable-background-networking'])
  context=browser.new_context(viewport={'width':1440,'height':1100},service_workers='block')
  def allowed(url):
   p=urlsplit(url);return p.hostname=='127.0.0.1' and p.port==8575
  context.route('**/*',lambda r:r.continue_() if allowed(r.request.url) else r.abort())
  context.route_web_socket('**/*',lambda r:r.connect_to_server() if allowed(r.url) else r.close())
  page=context.new_page();page.on('pageerror',lambda e:report['errors'].append(str(e)))
  page.goto('http://127.0.0.1:8575',wait_until='domcontentloaded')
  page.get_by_role('heading',name='条件与操作分开保存 · MR11 多规则形成',exact=True).wait_for()
  page.get_by_test_id('stMetricValue').filter(has_text='55584').wait_for()
  for group in ('SINGLE','MULTI'):
   picker=page.get_by_role('combobox',name='查看对照组',exact=True)
   picker.click();picker.fill(group);page.get_by_role('option',name=group,exact=True).click()
   slot=page.get_by_role('combobox',name='查看本组草稿',exact=True)
   target='r1-t000091-'+group
   slot.click();slot.fill(target);page.get_by_role('option',name=target,exact=True).click()
   page.get_by_test_id('stStatusWidget').wait_for(state='hidden')
   assert not page.get_by_test_id('stException').count()
   assert not any('结果不可用' in t for t in page.get_by_test_id('stAlert').all_text_contents())
   expected=json.loads(source.read_text(encoding='utf-8'))
   draft=next(r['draft'] for r in expected['records'] if r['slot_id']==target)
   steps='\n'.join(f'{i}. {step}' for i,step in enumerate(draft['method_steps'],1))
   page.get_by_text(steps,exact=True).wait_for()
   page.get_by_role('heading',name='知识沉淀机制研究 · 条件与操作',exact=True).scroll_into_view_if_needed()
   page.wait_for_timeout(700)
   page.screenshot(path=str(out/(group+'-summary.png')))
   page.get_by_text('对象：' + draft['object']['text'],exact=True).scroll_into_view_if_needed()
   page.wait_for_timeout(700)
   page.screenshot(path=str(out/(group+'-draft.png')))
   dimensions=[]
   for width,height in ((1440,1100),(390,844)):
    page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(200)
    actual=page.evaluate('document.documentElement.scrollWidth')
    assert actual<=width
    dimensions.append({'width':width,'document_width':actual})
   page.set_viewport_size({'width':1440,'height':1100})
   report['pages'].append({'group':group,'slot':target,'dimensions':dimensions})
  browser.close()
 assert before==hashlib.sha256(source.read_bytes()).hexdigest()
 assert not report['errors']
 report['passed']=True;report['source_unchanged']=True
except Exception as e:
 report['passed']=False;report['error']=str(e);raise
finally:
 (out/'acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps(report,ensure_ascii=False))
