# 北邮版课堂PPT

本目录保存一份16页总汇报与10份周汇报，每周12页，含10页主讲和2页答疑备份。总汇报规划7分30秒，每周主讲规划15分钟。十周是依据实际成果组织的课堂模块，不是虚构的开发日历。

本稿使用北京邮电大学VI官方网站原始标识、标准色和建筑线稿，保持标识比例。官方PPT附件页面返回HTTP 412，无法取得原附件，因此准确名称为“北邮视觉规范改编版”，不宣称导入官方蓝白精英模板，也不代表大学认可本研究。

最终文件清单、绝对路径、逐页页名与桌面副本哈希见delivery-manifest-v2.public.json。source-manifest记录官方素材URL和哈希。每份PPT正文、表格和成绩图可编辑，每页包含完整讲者备注，预览是导出成品的真实渲染结果。

11份PPT共136页，所有实际成绩来自保存的公开实验结果。V为7/8，K为6/8，未观察到知识卡提高准确率。程序模拟、历史回放和公开基准成绩分开标记。没有在原生PowerPoint应用中验证，不把包结构校验冒称原生应用验收。

生成源文件为scripts/build_bupt_classroom_presentations.mjs，使用Presentations技能规定的@oai/artifact-tool JavaScript ES模块与本地打包运行时，组员阅读或编辑已交付PPT不需要安装这个制作工具。重新生成时为 --output-root 和 --workspace 指定全新目录，避免覆盖旧输出。--mode main生成总汇报，--mode weekly读取docs/classroom-bupt-v1/weekly-content.json生成10周PPT。原资料、模型、数据库、提示词和评分器不会因此修改。

第4周最终版本为week-04-v2，改动仅为第7页增加可见的独立人审待核说明。weekly-manifest-v2.public.json是当前十周清单，原weekly-manifest.public.json与week-04-v1保留为历史。桌面PPT文件清单-v2.json指向全部最终文件，旧第4周PPT仍保留。
