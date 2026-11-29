from pathlib import Path
import json, xml.etree.ElementTree as ET, shutil

project=Path(__file__).parent/'recent_progress_20261129'
ns={'s':'http://www.w3.org/2000/svg'}
ET.register_namespace('',ns['s'])
for num in (11,19,20):
    file=next((project/'svg_output').glob(f'{num:02}_*.svg'))
    root=ET.fromstring(file.read_text(encoding='utf-8'))
    marker=next(g for g in root.findall('s:g',ns) if g.get('data-pptx-replace-with')=='table')
    meta=marker.find('s:metadata',ns)
    data=json.loads(meta.text)
    data['style']={'header_fill':'#123A66','header_text':'#FFFFFF'}
    for i,cell in enumerate(data['columns']): cell['align']='l' if (i==0 or (num==11 and i==1)) else 'ctr'
    data['rows']=[[{'text':cell,'align':'l' if j==0 or (num==11 and j==1) else 'ctr'} for j,cell in enumerate(row)] for row in data['rows']]
    meta.text=json.dumps(data,ensure_ascii=False)
    if num==20:
        next(g for g in root.findall('s:g',ns) if g.get('id')=='boundary').set('data-pptx-bounds','56 595 1168 64')
    file.write_text(ET.tostring(root,encoding='unicode'),encoding='utf-8')
file=next((project/'svg_output').glob('18_*.svg'))
s=file.read_text(encoding='utf-8').replace('56 539 1168 108','56 539 1168 116')
file.write_text(s,encoding='utf-8')
report=project/'validation/svg_quality_report.json'
shutil.copy2(report,project/'validation/svg_quality_first-final-report.json')
