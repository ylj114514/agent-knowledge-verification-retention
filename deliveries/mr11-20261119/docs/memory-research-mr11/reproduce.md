# MR11 查看、核验与复现

## 查看成品

```powershell
Set-Location -LiteralPath 'D:\大四上实验课'
& '.\.venv\Scripts\python.exe' -m streamlit run app.py
```

进入现有“知识库与经验流程”页面，找到“条件经验形成”。可选择v2/v3，查看两轮原文形成结果、引用与待修订问题。这个组件是保存结果的回放；不会因为切换版本就发起模型请求。

## 已有结果

- 总览：`docs/memory-research-mr11/results-20261118.md`。
- 图：`artifacts/memory_research/mr-v11/20261118-formation-comparison.png`。
- 每轮原始汇总：各`20261118-formation-v2`、`20261118-formation-v3`内的`formation.public.json`。
- 助手核查另存：`formation-reviewed.public.json`；原文校验：`source-audit.public.json`。
- 真实原始请求和独立SQLite账本：`runtime/memory_research/mr-v11/<version>/mr-v8/`，mr-v8是复用的运行时协议名，目录和账本均为新建，不复用旧研究额度。
- 完整离线检查：`artifacts/memory_research/mr-v11/20261118-formation-v3/checks-full/`。

## 只读核对冻结材料

```powershell
$env:PYTHONPATH = 'D:\大四上实验课\src'
@'
import importlib.util
from pathlib import Path
root=Path('D:/大四上实验课')
for name in ('run_memory_research_v11_formation_checked.py', 'run_memory_research_v11_formation_format.py'):
    spec=importlib.util.spec_from_file_location('formation_check',root/'scripts'/name)
    module=importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    result=module.Formation(root).verify()
    print(name, 'frozen files verified',len(result['files']))
'@ | & 'D:\大四上实验课\.venv\Scripts\python.exe' -
```

这条命令不启动模型、不读取评分标签、不发布知识。不要对已有目录重新执行prepare/preflight，它们拒绝覆盖。不要删除旧目录绕过保护。

## 新机器或新轮次

代码快照不含原轨迹、私有配置、账本或密钥。先依据固定官方版本登记来源，配置环境变量，再新增实验版本与明确的任务清单。脚本的run会真实付费，只能在已登记授权、冻结和离线检查完成后使用。自动窗口由执行器在每次请求前检查，超时/失败保留；本轮两套冻结4槽均已结束，不需要重复调用来“补好”结果。

形成草稿不等于G0—G3能力实验。下一阶段的条件选择、跨任务采用与正式发布还没有完成，不能用这里的格式绑定数代替其结果。
