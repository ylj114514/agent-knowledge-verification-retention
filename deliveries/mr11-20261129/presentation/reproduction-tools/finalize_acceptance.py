from pathlib import Path
import json,hashlib
p=Path(r'C:\Users\52697\Documents\Codex\2026-09-22\new-chat\presentation-20261129\recent_progress_20261129')
v=p/'validation'
r=json.loads((v/'word-render.json').read_text(encoding='utf-8'))
r['review']='passed:all12 pages reviewed in rendered overview;full pages1,12 checked by presentation assistant and page9 checked by root;no clipping or blank-page anomaly'
r['independent_human_review']=False
(v/'word-render.json').write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding='utf-8')
g=json.loads((v/'word-generation.json').read_text(encoding='utf-8'))
g['render_status']='passed Microsoft Word COM fallback;12 pages rasterized and visually inspected'
(v/'word-generation.json').write_text(json.dumps(g,ensure_ascii=False,indent=2),encoding='utf-8')
a={'source_chart':r'C:\Users\52697\Documents\Codex\2026-09-22\new-chat\memory-round-20261129\charts\comparison-20261129-v2.png','copied_chart':str(p/'analysis/今日实验结果.png'),'sha256':hashlib.sha256((p/'analysis/今日实验结果.png').read_bytes()).hexdigest(),'review':'root and presentation assistant visually inspected','data_scope':'bounded unknown revision;not Agent task accuracy'}
(v/'standalone-chart-provenance.json').write_text(json.dumps(a,ensure_ascii=False,indent=2),encoding='utf-8')

