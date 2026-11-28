"""Push only the inspected delivery tree on the expected private remote parent.

No action on import. The caller runs main only after explicit root go.
"""
import hashlib
import json
import os
import subprocess
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path('D:/大四上实验课')
WORK = Path(__file__).resolve().parent
DELIVERY = WORK / 'delivery'
OUT = ROOT / 'artifacts/memory_research/mr-v11/20261128-source-revision-v1'
EXPECTED_LOCAL = '6a2647725c824ad0f8803978555e669a4a2b9d31'
EXPECTED_REMOTE = 'e8076c9ccf57da448e5b469731343fe4aefbb5ba'
PREFIX = 'deliveries/mr11-20261128'
GIT = 'D:/Git/cmd/git.exe'
GH = 'C:/Program Files/GitHub CLI/gh.exe'
REPOSITORY = 'ylj114514/agent-knowledge-verification-retention'


def raw(args, env=None):
    result = subprocess.run([GIT, *args], cwd=ROOT, env=env, capture_output=True, timeout=90, check=False)
    if result.returncode:
        raise RuntimeError('Git command failed: ' + args[0] + ' / ' + result.stderr.decode('utf-8', errors='replace'))
    return result.stdout


def git(args, env=None):
    return raw(args, env).decode('utf-8').strip()


def nul_paths(data):
    if data and not data.endswith(b'\0'):
        raise ValueError('Git path listing must be NUL terminated, not line-delimited/quoted')
    paths = [part.decode('utf-8') for part in data.split(b'\0') if part]
    if len(paths) != len(set(paths)):
        raise ValueError('Duplicate Git path')
    return set(paths)


def deadline():
    now = datetime.now(timezone(timedelta(hours=8)))
    if now.date().isoformat() != '2026-11-28' or (now.hour, now.minute) >= (20, 40):
        raise RuntimeError('Today sync cutoff passed; preserve checkpoint for later authorized continuation')


def read_json(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    deadline()
    if git(['rev-parse', 'HEAD']) != EXPECTED_LOCAL:
        raise ValueError('Local HEAD changed; preserve concurrent work')
    if nul_paths(raw(['diff', '--cached', '--name-only', '-z'])):
        raise ValueError('Another task has staged work; do not modify its index')
    before_deleted = nul_paths(raw(['diff', '--name-only', '--diff-filter=D', '-z']))
    if git(['ls-remote', 'origin', 'refs/heads/main']).split()[0] != EXPECTED_REMOTE:
        raise ValueError('Remote changed; no overwrite or forced push')
    if git(['ls-tree', EXPECTED_REMOTE, PREFIX]):
        raise ValueError('This delivery already exists')
    metadata = subprocess.run([GH, 'repo', 'view', REPOSITORY, '--json', 'nameWithOwner,visibility,url'],
                              cwd=ROOT, capture_output=True, timeout=60, check=True)
    visibility = json.loads(metadata.stdout.decode('utf-8'))
    if visibility['nameWithOwner'] != REPOSITORY or visibility['visibility'] != 'PRIVATE':
        raise ValueError('Destination is not the inspected private repository')
    url = git(['remote', 'get-url', 'origin'])
    if url not in {f'https://github.com/{REPOSITORY}.git', f'https://github.com/{REPOSITORY}',
                   f'git@github.com:{REPOSITORY}.git'}:
        raise ValueError('Origin does not match the intended GitHub destination')
    manifest = read_json(DELIVERY / 'manifest.json')
    files = sorted(p for p in DELIVERY.rglob('*') if p.is_file())
    expected_relative = {row['path'] for row in manifest} | {'manifest.json'}
    actual_relative = {p.relative_to(DELIVERY).as_posix() for p in files}
    if actual_relative != expected_relative:
        raise ValueError('Unmanifested file in delivery')
    for row in manifest:
        path = DELIVERY / row['path']
        if path.is_symlink() or not path.resolve().is_relative_to(DELIVERY.resolve()):
            raise ValueError('Delivery path escapes or is linked')
        if hashlib.sha256(path.read_bytes()).hexdigest() != row['sha256']:
            raise ValueError('Delivery bytes changed after review')
    if any(p.stat().st_size > 90 * 1024 * 1024 for p in files):
        raise ValueError('Unexpected large artifact requires separate review')
    checkpoint_paths = read_json(WORK / 'local-checkpoint-files.json')
    if set(checkpoint_paths) & before_deleted:
        raise ValueError('Never stage pre-existing presentation deletions')
    for name in checkpoint_paths:
        path = ROOT / name
        if not path.is_file() or path.read_bytes() != (DELIVERY / name).read_bytes():
            raise ValueError('Local checkpoint differs from reviewed package')
    original_readme = raw(['show', EXPECTED_REMOTE + ':README.md'])
    original_latest = raw(['show', EXPECTED_REMOTE + ':deliveries/LATEST.md'])
    # Local checkpoint stages only this explicit existing-file whitelist, never -A.
    git(['add', '-f', '--', *checkpoint_paths])
    staged = nul_paths(raw(['diff', '--cached', '--name-only', '-z']))
    if not staged <= set(checkpoint_paths):
        raise ValueError('Staged paths exceed this task whitelist')
    if staged:
        git(['commit', '-m', 'research: record source-grounded revision comparison without task-effect claims'])
    local_commit = git(['rev-parse', 'HEAD'])
    if nul_paths(raw(['diff', '--name-only', '--diff-filter=D', '-z'])) != before_deleted:
        raise ValueError('Pre-existing deletions changed unexpectedly')
    index = WORK / 'delivery.git-index'
    if index.exists():
        raise FileExistsError('Alternate index exists; inspect checkpoint rather than overwriting it')
    env = os.environ.copy()
    env['GIT_INDEX_FILE'] = str(index)
    git(['read-tree', EXPECTED_REMOTE], env)
    for path in files:
        blob = git(['hash-object', '-w', str(path)])
        git(['update-index', '--add', '--cacheinfo', '100644', blob,
             PREFIX + '/' + path.relative_to(DELIVERY).as_posix()], env)
    comparison = read_json(OUT / 'comparison.public.json')
    a, b = comparison['groups']['DIRECT'], comparison['groups']['CRITIQUE']
    result_line = (f"DIRECT/CRITIQUE原文清单支持{a['semantic_statuses'].get('supported', 0)}/54、"
                   f"{b['semantic_statuses'].get('supported', 0)}/54；仅是候选经验形成的开发回归，"
                   "不是Agent任务正确率或显著提升。失败、未核、费用完整保留，新知识未发布。")
    readme_prefix = ('# 最新交付 · 2026-11-28\n\n[统一成果入口](deliveries/LATEST.md) · '
                    '[本轮结果](deliveries/mr11-20261128/README.md) · '
                    '[PPT与讲解](deliveries/mr11-20261128/presentation/README.md)\n\n'
                    + result_line + '\n\n---\n\n').encode('utf-8')
    latest_prefix = ('# 2026-11-28 · 来源约束的候选经验修订\n\n'
                     '[完整结果](mr11-20261128/README.md) · [课堂展示](mr11-20261128/presentation/README.md)\n\n'
                     + result_line + '\n\n---\n\n').encode('utf-8')
    for name, prefix, old in (('README.md', readme_prefix, original_readme),
                              ('deliveries/LATEST.md', latest_prefix, original_latest)):
        path = WORK / ('remote-' + Path(name).name)
        with path.open('xb') as stream:
            stream.write(prefix + old)
        assert path.read_bytes()[len(prefix):] == old
        blob = git(['hash-object', '-w', str(path)])
        git(['update-index', '--add', '--cacheinfo', '100644', blob, name], env)
    tree = git(['write-tree'], env)
    changed = nul_paths(raw(['diff-tree', '--no-commit-id', '--name-only', '-r', '-z', EXPECTED_REMOTE, tree]))
    expected = {PREFIX + '/' + name for name in actual_relative} | {'README.md', 'deliveries/LATEST.md'}
    if changed != expected:
        raise ValueError('Actual remote change paths differ from exact complete whitelist')
    checkpoint = {'at': datetime.now(timezone.utc).isoformat(), 'local_commit': local_commit,
                  'remote_parent': EXPECTED_REMOTE, 'tree': tree, 'changed_paths': sorted(changed),
                  'old_readme_sha256': hashlib.sha256(original_readme).hexdigest(),
                  'old_latest_sha256': hashlib.sha256(original_latest).hexdigest(),
                  'preserved_worktree_deletions': sorted(before_deleted), 'push_performed': False}
    with (WORK / 'sync-prepush-checkpoint.json').open('x', encoding='utf-8') as stream:
        json.dump(checkpoint, stream, ensure_ascii=False, indent=2)
    deadline()
    if git(['ls-remote', 'origin', 'refs/heads/main']).split()[0] != EXPECTED_REMOTE:
        raise ValueError('Remote advanced before push; retain local checkpoint')
    commit = git(['commit-tree', tree, '-p', EXPECTED_REMOTE, '-m',
                  'research: publish MR11 source revision results and recent progress presentation'])
    git(['push', 'origin', commit + ':refs/heads/main'])
    if git(['ls-remote', 'origin', 'refs/heads/main']).split()[0] != commit:
        raise RuntimeError('Remote verification did not match pushed commit')
    receipt = {**checkpoint, 'remote_commit': commit, 'delivery_path': PREFIX, 'files': len(files),
               'push_performed': True, 'force_push': False, 'visibility': 'private (verified; unchanged)',
               'remote_readme_preserved_after_prefix': True, 'remote_latest_preserved_after_prefix': True,
               'production_root_replaced': False, 'local_history_pushed': False,
               'raw_sources_runtime_databases_secrets_uploaded': False,
               'path_validation': 'NUL-delimited UTF-8 exact path set; remote-parent alternate index',
               'url': 'https://github.com/' + REPOSITORY + '/tree/' + commit + '/' + PREFIX}
    with (OUT / 'github-sync.public.json').open('x', encoding='utf-8') as stream:
        json.dump(receipt, stream, ensure_ascii=False, indent=2)
    print(json.dumps(receipt, ensure_ascii=False))


if __name__ == '__main__':
    main()
