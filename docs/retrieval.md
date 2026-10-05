# B 的资料索引与检索

这部分只处理已登记资料。输入是 `data/corpus/catalog.json` 与它登记的页文件；训练、开发、测试问题的答案、支持证据标签、计算标签均不参与切分、分词或嵌入。测试年报仍属于正常资料，可以检索。

## 从哪一段原文得出结论

片段保留公司、报告覆盖期、文档 ID、公开日期、来源 URL、来源文件 SHA-256、PDF 页、印刷页和原始行区间。`report_period` 是报告讲的年份；`publication_date` 是资料什么时候公布。`available_on=2025-03-01` 的意思是只能使用截至当天已经公布的资料，不是把报告覆盖期改成 2025。

证据 ID 同时包含文档、页、行区间以及原文和文件版本的哈希。原文改变之后，旧 ID 不能自动指向新文字。索引版本还包含索引产物、切分／嵌入／检索程序和运行依赖的实际哈希或版本；同样配置生成不同内容时，索引版本也不同。打开索引时检查 corpus 和索引文件的实际哈希；程序或依赖改变也要求重建。每次 B 的资料工具执行前继续核对来源，已经缓存过原文也不能绕过检查。原始 PDF 的文件哈希与人工校正后片段的正文哈希分别记录，两者含义不同。

`search_evidence` 只给导航结果和片段 ID。`read_evidence` 实际打开这个 ID 对应的原文，返回可核对的行号、出处和完整原始空白。Agent 必须先实际读取，才能将 ID 写进报告引用。

## 如何切分表格

切分算法叫 `layout-line-window-v1`，完全根据未标注的原文和固定工程参数运行。原始布局文本不压缩空白：年份表头、单位、行列空白和数据行仍能一同观察。词法检索和 BGE 输入会压缩多余空白以减少无意义字符，但读到的证据保留原布局。

页面按原始行形成有重叠的窗口。实际重叠是窗口行数三分之一与配置上限 20 行的较小值，避免短片段向前只移动一行导致大量重复。检测到带数值和多列空白的短表时，会扩展窗口覆盖该表与最多 12 行前文。短表能完整装进 80 行时，不在表中间切开；超过这个长度明确标为 `oversized_table_may_be_split`。窗口参数在 `config/retrieval.json`，实际构建统计在 `artifacts/index_build_manifest.json`。

这里没有声称完成了可靠的 PDF 单元格恢复。页本身的 `text_extracted_unreviewed` 状态继续传递；跨页表、复杂合并单元格、抽取失败和印刷页未确认需要读相邻页或核对 PDF。若片段超过 BGE 的 512 token，嵌入输入会截断，但保存和读取的原文不会因此删掉。构建记录列出实际截断数量，不能把“已建索引”当作“每个数字已经审核”。

## 三种检索怎么算

BM25 使用 jieba 0.42.1 的精确分词、关闭 HMM、转小写、排除纯空白和纯标点。`k1=1.5`、`b=0.75`，词的 IDF 为 `ln(1+(N-df+0.5)/(df+0.5))`。正 IDF 使只有一份资料的过滤范围也能正常检索出现过的词。没有任何词重叠时 BM25 不返回零分结果。

BGE 固定为 `BAAI/bge-small-zh-v1.5`，revision 为 `7999e1d3359715c523056ef9478215996d62a620`。使用真实 safetensors 权重，在 CPU 上取最后一层第一个 token 的向量（CLS），做 L2 归一化；相似度是归一化向量的点积。查询前加模型使用说明中的中文查询指令，资料片段不加指令。这些用法按[固定版本官方模型说明](https://huggingface.co/BAAI/bge-small-zh-v1.5/blob/7999e1d3359715c523056ef9478215996d62a620/README.md)实现。每个模型文件的 SHA-256、512 token 上限、batch size、CPU 线程数均记录。没有模型或向量时会报错，不会替换为随机向量或预设排名。

RRF 取 BM25 与 BGE 的候选排名。排名从 1 开始，每条证据的分数为两路 `1/(rrf_k+rank)` 的和；某路没有出现就没有该路贡献。公式来自[Cormack、Clarke 与 Büttcher 的原论文](https://plg.uwaterloo.ca/~gvcormac/cormacksigir09-rrf.pdf)。候选深度和最终 top-k 是两件事，均写进每次检索结果。RRF 是否更好由本项目实际对照结果决定，不能直接搬用论文在其他数据集上的提升。

公司、报告覆盖期、文档范围和可用日期先形成允许检索的子集，三种方法都在这个子集内排名。BM25 的 N、df 和平均片段长度也按这个子集计算。BGE 会返回最相似的片段，因此有结果不等于一定包含回答；需要读取与核验。

## 重建与参数记录

在项目目录执行：

```powershell
.\.venv\Scripts\python.exe scripts/build_index.py --download-model
```

首次下载固定公开模型；以后模型已在 `models/bge-small-zh-v1.5` 时可以省略下载参数。下载缓存位于项目 `.cache/models`。索引位于 `data/indexes/current`，包含 `chunks.jsonl`、分词结果、真实 `embeddings.npy` 和构建 manifest。模型、索引和原始 PDF 留在本地；代码和重建说明保存到本地 Git。

`--bm25-only` 只用于工具开发或小测试。这种索引的 BGE/RRF 会拒绝运行，不能作为三种检索已完成的交付。

`config/retrieval.json` 的 `model`、`chunking` 和 `bm25` 决定索引版本；修改后需要重建。`retrieval` 里的 top-k、候选深度、RRF 常数和默认模式决定查询行为，不需要重新编码整批资料。正式参数仅由开发集有限候选比较确定，冻结记录后再做测试。不要根据测试成绩修改切分或检索参数。

模块提供 `load_retrieval_config(root, config=None)`、`build_index(root, config=None, include_bge=True)` 和 `EvidenceIndex`。`EvidenceIndex.config` 为完整配置字典，`.index_version` 为当前版本； `.search(...)` 返回条件、实际参数和排名，`.read(...)` 返回原文证据。两者都不读取评测标签。
