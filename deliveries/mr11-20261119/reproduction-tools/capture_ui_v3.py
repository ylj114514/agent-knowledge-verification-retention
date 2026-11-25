"""Real local-only browser capture of the existing Streamlit research component; not a mockup."""
import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

work=Path(__file__).parent
sys.path.insert(0,str(work.parent/'frontend-refresh-20261117/browser-tools'))
from playwright.sync_api import sync_playwright

out=work/'ui-capture-v3'
out.mkdir(exist_ok=False)
root=Path('D:/大四上实验课/artifacts/memory_research/mr-v11')
sources=[root/'20261119-template-ablation-v1/groups'/v/'formation-reviewed.public.json' for v in ('WITH_EXAMPLE','NO_EXAMPLE')]
before={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
report={'view':'actual component with archived real outputs','is_live_model_run':False,
        'capture_method':'existing local Playwright development test harness',
        'pages':[],'page_errors':[],'blocked_requests':[],'source_hashes':before}

def allowed(url):
    p=urlsplit(url)
    return p.hostname=='127.0.0.1' and p.port==8573

try:
 with sync_playwright() as pw:
  browser=pw.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
      headless=True,args=['--no-proxy-server','--disable-background-networking','--disable-component-update'])
  context=browser.new_context(viewport={'width':1440,'height':1100},service_workers='block')
  def route(r):
   if allowed(r.request.url): r.continue_()
   else:
    report['blocked_requests'].append(r.request.url);r.abort()
  context.route('**/*',route)
  def websocket(r):
   if allowed(r.url):r.connect_to_server()
   else:r.close()
  context.route_web_socket('**/*',websocket)
  page=context.new_page();page.on('pageerror',lambda e:report['page_errors'].append(str(e)))
  page.goto('http://127.0.0.1:8573',wait_until='domcontentloaded')
  page.get_by_role('heading',name='知识沉淀机制研究 · 条件经验形成',exact=True).wait_for()
  picker=page.get_by_role('combobox',name='形成版本',exact=True)
  picker.wait_for()
  for version in ('20261119-WITH_EXAMPLE','20261119-NO_EXAMPLE'):
   picker.click();picker.fill(version);page.get_by_role('option',name=version,exact=True).click()
   group=version.removeprefix('20261119-')
   expected=json.loads((root/'20261119-template-ablation-v1/groups'/group/'formation-reviewed.public.json').read_text(encoding='utf-8'))
   page.get_by_test_id('stMetricValue').filter(has_text=str(expected['known_tokens'])).wait_for()
   page.get_by_role('combobox',name='查看形成槽',exact=True).wait_for()
   exceptions=page.get_by_test_id('stException').all_text_contents()
   alerts=page.get_by_test_id('stAlert').all_text_contents()
   assert not exceptions,exceptions
   assert not any('不可用' in s for s in alerts),alerts
   page.screenshot(path=str(out/(version+'-summary.png')),full_page=True)
   slot=page.get_by_role('combobox',name='查看形成槽',exact=True)
   target_slot='r2-t000018-'+group
   slot.click();slot.fill(target_slot);page.get_by_role('option',name=target_slot,exact=True).click()
   target_row=next(r for r in expected['records'] if r['slot_id']==target_slot)
   steps='\n'.join(f'{i}. {step}' for i,step in enumerate(target_row['draft']['method_steps'],1))
   page.get_by_text(steps,exact=True).wait_for()
   page.get_by_test_id('stStatusWidget').wait_for(state='hidden')
   slot.scroll_into_view_if_needed()
   page.screenshot(path=str(out/(version+'-draft.png')))
   dimensions=[]
   for width,height in [(1440,1100),(390,844)]:
    page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(250)
    actual=page.evaluate('document.documentElement.scrollWidth')
    assert actual<=width,(width,actual)
    dimensions.append({'width':width,'document_width':actual})
   page.set_viewport_size({'width':1440,'height':1100})
   report['pages'].append({'version':version,'exceptions':exceptions,'selected_slot':'r2-t000018-'+version.removeprefix('20261119-'),
                           'dimensions':dimensions})
  browser.close()
 assert before=={str(p):hashlib.sha256(p.read_bytes()).hexdigest() for p in sources}
 report['public_inputs_unchanged']=True;report['passed']=True
except Exception as e:
 report['passed']=False;report['error']=str(e)
 raise
finally:
 (out/'acceptance.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
 print(json.dumps({'passed':report['passed'],'pages':len(report['pages']),'output':str(out)}),flush=True)
