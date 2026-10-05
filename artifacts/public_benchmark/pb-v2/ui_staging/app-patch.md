# 最小 app.py 合入建议

此文件是补丁建议，不是已修改的 app.py。先等正在执行的真实轮次结束，再合入模块和测试；合入必须在最终冻结之前完成，因为冻结清单记录整个 src/enterprise_agent 模块集合。

1. 将 `public_iteration_ui.py` 复制到 `src/enterprise_agent/public_iteration_ui.py`。
2. 将 `test_public_iteration_ui.py` 复制到 `tests/test_public_iteration_ui.py`。
3. 保留现有十个 tab，在 `st.tabs([...])` 的末尾追加 `"公开基准增量优化"`。
4. 在既有 `with tabs[9]:` 之前增加：

```python
    with tabs[10]:
        from enterprise_agent.public_iteration_ui import display_public_iteration
        display_public_iteration(PROJECT_ROOT)
```

旧 `with tabs[9]:` 及其他入口不变。本页不调用模型、不能审核发布、不会写数据库，只读取注册的 pb-v2 公开结果、公开任务和表格。它不读取 evaluator 标签文件，也不读取 config/model.json。

合入后重新运行完整 pytest 和 AGENTS.md 的 Ruff 命令；待合入验证不等于整合后已经通过。
