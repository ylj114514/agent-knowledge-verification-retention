# ev-v1 现状检查与增量变更

检查日期：2026-10-06。实际基线 local `07e99c7cea11e23376853c4afb2aea782bfe95a2`，检查开始时Git工作区干净；保存清单见 `artifacts/public_benchmark/ev-v1/baseline.public.json`。没有重建应用。

|能力|实际文件依据|本轮开始状态与边界|
|---|---|---|
|A基础Agent、B RAG、V核验、K受管理知识|agent.py、tools.py、verification_tools.py、knowledge_tools.py；原prompts|已有代码及历史记录，保留；企业报告是测试场景|
|BM25/BGE/RRF与旧索引|retrieval.py及data/indexes、原检索结果|已有，不因本轮研究整体替换；英文公开任务沿用原English BM25工具配置|
|审核、ACL、版本与来源依赖|knowledge_store.py、knowledge_validation.py、原数据库审计|已有；真实审核和程序演示不能混称，新卡不能使用旧批准|
|实际知识查询、提供与采用|knowledge_usage.py、knowledge_usage_v2.py、public_context等模块|已有；本轮新增独立卡片步骤观察，不改写旧used_verified含义|
|公开TabFact pb-v1/pb-v2|data/public_benchmark、artifacts/public_benchmark|已真实运行；pb-v2 V7/8、K6/8是旧固定子集结果，原失败保留，不是机制有效证明|
|课堂材料|artifacts/classroom-bupt-v1及桌面沟槽杨忠良|旧PPT按用户最新指令清点删除；文本讲稿、预览、历史manifest与Git历史保留|
|Reflexion自主文字与跨表迁移对照|本轮新增experience模块|本轮前没有这套实际模型形成→开发验证→新测试协议；原手写卡不称自主形成|
|专家独立语义审核、记忆提高正确率|实际审核/效果产物|不得根据工程测试宣称完成，本轮逐项记录pending与真实证据|

## 保存与删除的实际范围
基线登记511个保护文件哈希，五个主要SQLite数据库另存快照；旧源代码和提示词留在source-baseline.zip及本地Git。旧资料、索引、QA评分、卡片和实验不删除。

用户明确要求删除此前全部PPT：验证实际路径与哈希后删除87个PPT/PPTX及2个含重复PPT的分享ZIP。删除清单和receipt存于新ev-v1目录；Git历史没有改写。旧文本中的历史PPT链接可能已失效，这表示明确删除，不把历史manifest改成未曾交付。

## 本轮拟修改及实际责任
根Agent仅新增受信的低优先级experience_packet输入和实际提供事件；公共核验提示词、事实工具与确定性计算不针对G2强化。app保留旧11页并新增只读研究页。

新增experience_data负责固定官方数据与隔离；experience_methods负责模型输出格式、内容程序检查、条件选择与具体执行观察；experience_experiment负责新预算账本、真实形成请求、阶段对照、审核与冻结；experience_analysis负责真实配对和成本；experience_ui负责产物回放。每个模块有新测试与独立JUnit，旧结果不覆盖。

## 已发现工程缺口（不等于模型能力提升）
离线测试发现：反馈嵌套评分字段未充分阻断、形成预算接口调用不匹配、伪审批字符串加空数据库可冻结。均增量修正，保留早期失败记录，后续反例通过。

实际形成v1发现完整原文/日志超过辅助输入预留；formation-v2仅调整辅助生成上限并保留原始案例。真实v2输出又触发程序误判和schema不一致，形成v3对相同输出重新检查。任何重评分规则变化都单独登记，不计入Agent准确率改进。

最终结果以新逐题实际日志和验收报告为准；本文件不会将计划任务数、程序通过数写成研究成果。
