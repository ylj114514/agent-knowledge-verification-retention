import fs from 'node:fs/promises';
import path from 'node:path';
import { pathToFileURL } from 'node:url';
import crypto from 'node:crypto';

const args = process.argv.slice(2);
const opt = (name, fallback) => args.includes(name) ? args[args.indexOf(name) + 1] : fallback;
const root = opt('--root', 'D:/大四上实验课');
const out = opt('--output', path.join(root, 'artifacts/classroom-bupt-v1/reader-v2'));
const modulePath = opt('--marked', 'C:/Users/52697/.cache/codex-runtimes/codex-primary-runtime/dependencies/node/node_modules/marked/lib/marked.esm.js');
const { marked } = await import(pathToFileURL(modulePath).href);
try { await fs.access(out); throw new Error('Output exists; use a new output version'); }
catch (e) { if (e.code !== 'ENOENT') throw e; }
await fs.mkdir(path.join(out, 'pptx'), { recursive: true });
await fs.mkdir(path.join(out, 'markdown'), { recursive: true });
const load = async p => JSON.parse((await fs.readFile(p, 'utf8')).replace(/^\uFEFF/, ''));
const source = await load(path.join(root, 'artifacts/classroom-bupt-v1/presentation/delivery-manifest-v2.public.json'));
const weekly = await load(path.join(root, 'docs/classroom-bupt-v1/weekly-content.json'));
const docs = path.join(root, 'docs/classroom-bupt-v1');
const repo = 'https://github.com/ylj114514/agent-knowledge-verification-retention/blob/main/';
const escape = v => String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
const hash = b => crypto.createHash('sha256').update(b).digest('hex');
const files = [
  ['team-quickstart.md', '快速上手.html'],
  ['project-explained.md', '项目完整讲解.html'],
  ['presenter-handbook.md', '总汇报逐页讲稿与答辩.html'],
  ['weekly-index.md', '十周讲稿索引.html'],
  ...weekly.weeks.map(w => ['weekly/第' + String(w.week).padStart(2, '0') + '周-' + w.title + '-逐页讲稿.md', '第' + String(w.week).padStart(2, '0') + '周讲稿.html'])
];
const targets = new Map(files.map(([s, d]) => [path.resolve(docs, s), d]));
const css = 'body{margin:0;background:#f6f8fc;color:#18334c;font:17px/1.8 "Microsoft YaHei",sans-serif}main{max-width:1000px;margin:32px auto;padding:40px;background:white}h1,h2,h3{color:#003399;line-height:1.4}h1{font-size:32px}h2{margin-top:38px;font-size:25px}a{color:#003399}nav{margin-bottom:24px}table{border-collapse:collapse;width:100%;font-size:16px}td,th{border:1px solid #d6deea;padding:12px;text-align:left}th{background:#edf2fc}pre{background:#f3f5f8;overflow:auto;padding:20px;font:14px/1.6 Consolas,monospace}code{overflow-wrap:anywhere}img{max-width:100%}li{margin:9px 0}@media(max-width:700px){main{padding:20px;margin:0}table{display:block;overflow:auto}}';
const page = (title, body) => '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>' + escape(title) + '</title><style>' + css + '</style><main>' + body + '</main></html>';
const records = [];
for (const [src, dst] of files) {
  const p = path.join(docs, src);
  const md = await fs.readFile(p, 'utf8');
  const html = marked.parse(md).replace(/href="([^"]*)"/g, (match, href) => {
    if (/^(https?:|mailto:|#)/i.test(href)) return match;
    const absolute = path.resolve(path.dirname(p), href.split('#')[0]);
    const dest = targets.get(absolute);
    return 'href="' + escape(dest || repo + path.relative(root, absolute).replace(/\\/g, '/')) + '"';
  });
  const nav = '<nav><a href="开始阅读.html">返回材料入口</a>　<a href="' + repo + 'docs/classroom-bupt-v1/' + src + '">在GitHub阅读原文与流程图</a></nav>';
  await fs.writeFile(path.join(out, dst), page(dst.replace('.html', ''), nav + html));
  const mdOut = path.join(out, 'markdown', src);
  await fs.mkdir(path.dirname(mdOut), { recursive: true });
  await fs.copyFile(p, mdOut);
  records.push({ source: p, html: dst, markdown: 'markdown/' + src, source_sha256: hash(Buffer.from(md)) });
}
const decks = [source.main, ...source.weeks];
for (const d of decks) {
  const bytes = await fs.readFile(d.path);
  if (hash(bytes) !== d.sha256) throw new Error('PPT hash mismatch: ' + d.path);
  const filename = path.basename(d.path);
  await fs.writeFile(path.join(out, 'pptx', filename), bytes);
  d.reader_path = 'pptx/' + filename;
}
const rows = decks.map(d => '<tr><td>' + escape(d.week == null ? '总汇报' : '第' + d.week + '周') + '</td><td>' + escape(d.title) + '</td><td><a href="' + escape(d.reader_path) + '">打开PPT</a></td><td><a href="' + (d.week == null ? '总汇报逐页讲稿与答辩.html' : '第' + String(d.week).padStart(2, '0') + '周讲稿.html') + '">阅读讲稿</a></td></tr>').join('');
const intro = '<h1>知识库核验与知识沉淀：课堂材料</h1><p>先读快速上手，再看项目详解，最后按逐页讲稿排练。此入口和本地PPT无需模型接口。支持资料的GitHub链接需要现有私有仓库访问权限。</p><p><a href="快速上手.html">十分钟快速上手</a>　<a href="项目完整讲解.html">完整项目讲解</a>　<a href="总汇报逐页讲稿与答辩.html">总汇报与答辩手册</a></p><h2>总汇报与十周材料</h2><p>总汇报16页，约7分30秒。每周12页，10页主讲约15分钟，2页备份。十周按课堂组织，不是虚构开发日历。每份PPT均有讲者备注。</p><table><thead><tr><th>模块</th><th>主题</th><th>PPT</th><th>逐页讲稿</th></tr></thead><tbody>' + rows + '</tbody></table><h2>实际结果</h2><p>pb-v2有56次真实Agent运行。冻结后的8个官方TabFact小表任务，V 7/8，K 6/8，尚未证明知识沉淀提升准确率。工程检查通过与任务正确分开报告。未审核草稿不进入正式知识。</p><h2>视觉来源</h2><p>本版采用<a href="https://vi.bupt.edu.cn/">北邮官方视觉规范</a>的标识与颜色。官方PPT附件受访问保护，未导入原模板，准确名称为北邮视觉规范改编版。</p>';
await fs.writeFile(path.join(out, '开始阅读.html'), page('课堂材料入口', intro));
await fs.writeFile(path.join(out, 'reader-manifest.public.json'), JSON.stringify({ schema_version: 'classroom-reader-v1', markdown_documents: records, presentations: decks, offline_boundary: 'Local HTML and PPT work offline; supporting GitHub links require network and private-repository access; no API calls or runtime databases included' }, null, 2));
console.log(JSON.stringify({ html_documents: files.length + 1, pptx: decks.length, output: out }));
