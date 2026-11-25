# 2026-11-19复现与展示

启动现有项目app.py，进入“知识库与经验流程”下的MR11组件，选20261119-WITH_EXAMPLE或20261119-NO_EXAMPLE。页面为已保存真实结果的回放，不是现场新实验；打开该组件不调用模型、不发布卡片。完整app可能按原逻辑初始化审计数据库。

当前冻结版本20261119-template-ablation-v1已完成8槽。不要再次prepare/preflight或删除旧目录。只读核查冻结可执行：

```powershell
$env:PYTHONUTF8='1'
$env:PYTHONDONTWRITEBYTECODE='1'
$env:PYTHONPATH='D:\大四上实验课\src'
& 'D:\大四上实验课\.venv\Scripts\python.exe' -c "import sys;sys.path.insert(0,r'D:\大四上实验课\scripts');from run_memory_research_v11_template_ablation import Formation;from pathlib import Path;print(Formation(Path(r'D:\大四上实验课')).verify()['slots'])"
```

预期输出8，仅核对配置与版本，不调用API。

新完整研究需另选VERSION、新协议和新账本；已冻结源码不得直接改参数后覆盖本轮。执行顺序prepare→preflight→run，分别是固定输入、明确标记的离线mock、真实请求；mock不计公开成绩。只有run访问API。跨日续跑保持同一冻结版本，已有槽位读存档不重发；存在intent而无final时停止核查，不猜测成功或重复收费。

原始请求/账本保存在runtime/memory_research/mr-v11/20261119-template-ablation-v1/mr-v8，只在本机。公开结果、各组导出、原文位置、协议、费用与图在artifacts/memory_research/mr-v11/20261119-template-ablation-v1。来源需按固定注册另外获取；分享包不含完整源轨迹、标准答案、本地model.json或密钥。

源码新增scripts/run_memory_research_v11_template_ablation.py，复用原schema/source adapter和共享计量；UI仅增加登记组别。checks-full记录完整pytest/Ruff/DB保护；ui-preview记录真实浏览器截图检查。所有输出明确区分offline fixtures、live model、assistant source review。
