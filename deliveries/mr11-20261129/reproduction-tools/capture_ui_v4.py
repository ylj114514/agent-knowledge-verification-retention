import hashlib
import json
import sys
from pathlib import Path
from urllib.parse import urlsplit

work = Path(__file__).parent
sys.path.insert(0, str(work.parent / 'frontend-refresh-20261117/browser-tools'))
from playwright.sync_api import sync_playwright

out = work / 'ui-capture-v4'
out.mkdir(exist_ok=False)
source = Path('D:/大四上实验课/artifacts/memory_research/mr-v11/20261129-bounded-unknown-v1/formation-reviewed.public.json')
before = hashlib.sha256(source.read_bytes()).hexdigest()
report = {'kind': 'actual_integrated_component_real_result_replay', 'model_calls': 0, 'pages': [], 'errors': []}
try:
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
                                    headless=True, args=['--no-proxy-server', '--disable-background-networking'])
        context = browser.new_context(viewport={'width': 1440, 'height': 1100}, service_workers='block')
        def allowed(url):
            parsed = urlsplit(url)
            return parsed.hostname == '127.0.0.1' and parsed.port == 8589
        context.route('**/*', lambda r: r.continue_() if allowed(r.request.url) else r.abort())
        context.route_web_socket('**/*', lambda r: r.connect_to_server() if allowed(r.url) else r.close())
        page = context.new_page()
        page.on('pageerror', lambda error: report['errors'].append(str(error)))
        page.goto('http://127.0.0.1:8589', wait_until='domcontentloaded')
        heading = page.get_by_role('heading', name='知识沉淀机制研究 · 受限修订', exact=True)
        heading.wait_for()
        page.get_by_test_id('stMetricValue').filter(has_text='682139').wait_for()
        page.get_by_test_id('stStatusWidget').wait_for(state='hidden')
        page.screenshot(path=str(out / 'overall.png'))
        for group in ('FULL', 'PATCH'):
            picker = page.get_by_role('combobox', name='修订范围', exact=True)
            if picker.input_value() != group:
                picker.click()
                picker.fill(group)
                page.get_by_role('option', name=group, exact=True).click()
                page.wait_for_timeout(1200)
                page.get_by_test_id('stStatusWidget').wait_for(state='hidden')
            target = 'r1-t000091-CRITIQUE-s2-r1-' + group
            slot = page.get_by_role('combobox', name='真实修订记录', exact=True)
            slot.click()
            slot.fill(target)
            slot.press('ArrowDown')
            slot.press('Enter')
            page.get_by_test_id('stStatusWidget').wait_for(state='hidden')
            page.wait_for_timeout(300)
            assert slot.input_value() == target
            assert not page.get_by_test_id('stException').count()
            heading.scroll_into_view_if_needed()
            page.screenshot(path=str(out / (group + '-summary.png')))
            page.get_by_text('修改前未知说明与共同核查建议', exact=True).scroll_into_view_if_needed()
            page.screenshot(path=str(out / (group + '-before.png')))
            focus = page.get_by_text('所有草稿保持 pending、未发布；对应操作是拟提炼内容，不是已经执行的任务。', exact=True)
            focus.scroll_into_view_if_needed()
            page.screenshot(path=str(out / (group + '-draft.png')))
            report['pages'].append({'group': group, 'slot_id': target, 'result_kind': 'historical_live_replay'})
        page.set_viewport_size({'width': 390, 'height': 844})
        heading.scroll_into_view_if_needed()
        page.wait_for_timeout(200)
        actual = page.evaluate('document.documentElement.scrollWidth')
        assert actual <= 390
        page.screenshot(path=str(out / 'mobile.png'))
        report['mobile_document_width'] = actual
        browser.close()
    assert before == hashlib.sha256(source.read_bytes()).hexdigest()
    assert not report['errors']
    report.update(passed=True, source_unchanged=True, source_sha256=before)
except Exception as error:
    report.update(passed=False, error=str(error))
    raise
finally:
    (out / 'acceptance.json').write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(report, ensure_ascii=False))
