"""Copy a compact, checked local showcase; never overwrite classroom materials."""
import hashlib
import json
from pathlib import Path

ROOT = Path('D:/大四上实验课')
OUT = ROOT / 'artifacts/memory_research/mr-v11/20261202-draft-intake-v1'
DEST = Path('C:/Users/52697/Desktop/大四上/草稿接入验收_2026-12-03')

def main():
    if DEST.exists():
        raise FileExistsError('Preserve existing classroom outputs')
    completion = json.loads((OUT / 'completion-20261203.public.json').read_text(encoding='utf-8'))
    assert completion['ui_capture_passed'] and completion['original_databases_unchanged']
    selected = [
        (ROOT / 'docs/memory-research-mr11/results-20261202.md', Path('本轮完成说明.md')),
        (OUT / 'ui-capture/overall.png', Path('实际页面.png')),
        (OUT / 'ui-capture/explicit-cli-detail.png', Path('CLI与范围说明.png')),
        (OUT / 'charts/draft-intake-engineering.png', Path('经验草稿接入流程与检查结果.png')),
        (OUT / 'completion-20261203.public.json', Path('完成回执.json')),
    ]
    blobs = [(name, path.read_bytes()) for path, name in selected]
    DEST.mkdir(parents=True)
    manifest = []
    for name, data in blobs:
        with (DEST / name).open('xb') as stream:
            stream.write(data)
        digest = hashlib.sha256(data).hexdigest()
        assert hashlib.sha256((DEST / name).read_bytes()).hexdigest() == digest
        manifest.append({'path': name.as_posix(), 'bytes': len(data), 'sha256': digest})
    with (DEST / '文件校验.json').open('x', encoding='utf-8') as stream:
        json.dump(manifest, stream, ensure_ascii=False, indent=2)
    print(json.dumps({'destination': str(DEST), 'files': len(manifest)}, ensure_ascii=False))

if __name__ == '__main__':
    main()
