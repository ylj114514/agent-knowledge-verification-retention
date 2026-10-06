# ev-v1 新经验的具体审核材料

这是审核请求，不是审核通过记录。以下英文正文和步骤来自真实模型输出；中文只是开发助手说明。
官方标签没有进入形成模型。程序检查证明格式、来源和隔离通过，不证明方法全面、语义正确或有效。
本轮已经实际执行114次Agent、316次模型请求，报告token为954657；尚未执行最终测试。

## 请求的授权范围

只向本轮独立实验知识库发布，不修改原项目正式知识库。四条均限制于TabFact核验、现有读取权限和当前来源版本。
第一条在开发对照中出现4次由正确变失败（预算不足），不进入G2；如批准，仅用于G1原始反思基线和B_NOVAL去掉开发筛选的消融。
另外三条各在两个独立开发表上得到正确答案，与复用的G0一致，未观察到增益。它们可进入G2，条件选择仍可能过宽；语义采用仍需复核。
批准表示课程项目负责人允许这些有明确风险与范围的实验输入，不表示独立专家审核完成或正确率提高。
也可只批准后三条；届时若开发筛选消融没有实际输入差异，必须报告无有效干预。

## 开发证据

固定12题：第二轮G0=12/12、G1=12/12、G2=8/12、A_NOSELECT=6/12。额外六次只是原开发题的覆盖补查，不是新测试。
完整输出：candidate-validation.public.json、development-selection.public.json、development-v2/records。

## 1. Resolve ambiguous score formats before comparing

知识ID：`knowledge_a603f57d0f374b409480be87dcf821a8`

复合比分不能直接当普通数比较；先读完整表、定位双方与角色、检查是否同场，再确认比分格式。工具拒绝只说明输入不明确，不证明说法错误。

形成任务：`tabfact:r2_training_all:2-10746200-16.html.csv:9`

原文：[官方CSV](https://raw.githubusercontent.com/wenhuchen/Table-Fact-Checking/2ab782ba42b5808076ac91fec846473aa5315a79/data/all_csv/2-10746200-16.html.csv)；表头：['home team', 'home team score', 'away team', 'away team score', 'venue', 'crowd', 'date']

独立开发题数：11；错变对：0；对变错或失败：4；有至少两个具体步骤观察的任务：4。

程序选择：`reject_observed_harm`。该选择不替代真实审核。

实际模型原始反思：

The task began by reading the full table, which succeeded and returned all rows with verified provenance. A later comparison operation failed with a concrete tool error: the chosen score column contained values that were not unambiguous plain numbers, so the tool rejected the comparison and advised inspecting the original units or context. The agent then read two individual rows as evidence, both successfully, and produced a final judgment.

For the next independent task, the checks should be: confirm the table loads and its provenance hash matches; identify which rows actually contain the named teams and in which home/away role; verify whether the two named teams ever appear as opponents in the same row; and, if a numeric comparison is needed, first resolve the score format (for example goals, behinds, and a parenthesized total) before attempting any arithmetic or comparison. The failed comparison should be treated as a verified tool error only in the sense that the tool refused an ambiguous input, not as proof that any particular semantic claim is wrong.

This reflection may not apply if the table schema, score formatting, or team naming differs, or if the evaluator's notion of the relevant rows or columns differs from what is visible here. It also does not establish whether the final prediction was correct, since no official correctness feedback was provided.

实际模型方法正文：

When a table contains score-like cells with composite formatting, a direct numeric comparison may be rejected as ambiguous. First load the full table and confirm provenance, then locate the rows and roles for the named entities, check whether the named opponents actually co-occur in a row, and only then attempt any numeric comparison after resolving the cell format. Treat a tool rejection as an input-format issue, not as semantic proof.

具体步骤：

- `read_full_table`：Load the full table and confirm that the returned provenance hash matches the expected source hash; if it does not match, stop and report the mismatch.
  例外：If the table cannot be loaded, report the load error instead of proceeding.
- `bind_columns`：Identify the exact columns for team names and scores, and note whether score cells contain composite formatting such as goals, behinds, and a parenthesized total.
  例外：If a column header is duplicated or ambiguous, use a zero-based column index instead.
- `select_scope`：Find every row containing either named team and record whether each appears as home team or away team.
  例外：If a named team does not appear in any row, record that absence rather than inferring a role.
- `compare`：Check whether the two named teams appear as opponents in the same row; if they do not co-occur, treat the opponent premise as unsupported.
  例外：If team naming variants or abbreviations are present, resolve them before concluding non-co-occurrence.
- `compare`：Before any numeric comparison, resolve the score format by extracting the unambiguous total from the composite cell; if no unambiguous total exists, do not perform arithmetic.
  例外：If the score format differs from the expected composite pattern, inspect the original unit or context instead of guessing.
- `check_report_consistency`：Ensure the final report cites the specific rows used and states that the tool rejection was an input-format issue, not semantic proof.
  例外：If no official correctness feedback is available, do not assert that the final prediction was correct.

适用触发：comparison, multi_condition, general

总体例外：

- This reflection may not apply if the table schema differs from the visible one.
- This reflection may not apply if score formatting is plain numeric rather than composite.
- This reflection may not apply if team naming differs or uses abbreviations.
- This reflection may not apply if the evaluator's notion of relevant rows or columns differs from what is visible.
- A tool rejection of an ambiguous input does not establish that any semantic claim is wrong.
- No official correctness feedback was provided, so the final prediction's correctness is not established.

实际生成与来源日志：`D:\大四上实验课\artifacts\public_benchmark\ev-v1\formation-v3\proposal-0.public.json`

## 2. Verifying column-bound filters and conditional row evidence

知识ID：`knowledge_1120c8ae0b7a4e78a5a37930c724483e`

条件必须绑定到对应表头；区分精确匹配与包含匹配，检查全部匹配行及不同行，再核对报告引用。

形成任务：`tabfact:r1_training_all:1-15187735-6.html.csv:3`

原文：[官方CSV](https://raw.githubusercontent.com/wenhuchen/Table-Fact-Checking/2ab782ba42b5808076ac91fec846473aa5315a79/data/all_csv/1-15187735-6.html.csv)；表头：['series ep', 'episode', 'netflix', 'segment a', 'segment b', 'segment c', 'segment d']

独立开发题数：2；错变对：0；对变错或失败：0；有至少两个具体步骤观察的任务：1。

程序选择：`retain_dev_compatible`。该选择不替代真实审核。

实际模型原始反思：

The task read a table and then ran two separate filters: one on a column for a specific segment label, and one on a different column for a partial text match. Both tool calls returned successful results with no errors, and the final report used the two filtered rows as evidence for a refuted prediction.

For a next independent task on this same table, the checks should be: confirm the table was read with the expected headers and row count; verify that each filter targeted the correct column by header name rather than by position; check that the filter operator matches the intended comparison (exact equality versus substring containment); and confirm that the rows returned by each filter are the only rows satisfying that condition. It is also worth checking whether the two filtered rows are distinct and whether the final conclusion depends on both of them.

This reflection may not apply if the table is re-read from a different source version, if the column headers are renamed or reordered, or if the task uses a different table with similar segment labels. It also may not apply if the evaluation criteria treat partial matches differently from exact matches, or if the statement is interpreted as a general rule rather than a row-level conditional.

实际模型方法正文：

When a table statement is conditional and the evidence comes from filtered rows, first confirm the table was read with the expected headers and row count. Then bind each filter to the intended column by header name, not by position. For each filter, check that the operator matches the intended comparison: exact equality for a full label match, substring containment for a partial text match. Confirm that the returned rows are the only rows satisfying each condition. Finally, check whether the filtered rows are distinct and whether the conclusion depends on both of them.

具体步骤：

- `read_full_table`：Read the full table and confirm the headers and row count match the expected table structure before applying any filters.
- `bind_columns`：For each filter, bind the filter to the intended column by header name rather than by column position.
- `select_scope`：For a full label match, use an exact equality filter on the target column; for a partial text match, use a substring containment filter on the target column.
- `select_scope`：After each filter, confirm that the returned rows are the only rows satisfying that condition.
- `compare`：Compare the filtered rows to check whether they are distinct and whether the final conclusion depends on both of them.
- `check_report_consistency`：Check that the final report uses the filtered rows as evidence and that the stated conclusion is consistent with those rows.

适用触发：multi_condition, comparison, general

总体例外：

- The table is re-read from a different source version.
- The column headers are renamed or reordered.
- The task uses a different table with similar segment labels.
- The evaluation criteria treat partial matches differently from exact matches.
- The statement is interpreted as a general rule rather than a row-level conditional.

实际生成与来源日志：`D:\大四上实验课\artifacts\public_benchmark\ev-v1\formation-v3\proposal-1.public.json`

## 3. Verifying filtered counts against exclusivity claims

知识ID：`knowledge_b719944726ee414db13e5e826fbfa14e`

计数或‘只有/全部’说法先明确范围与列，检查全部匹配行；计数不能替代对其他行和例外的检查。

形成任务：`tabfact:r1_training_all:2-11789730-2.html.csv:0`

原文：[官方CSV](https://raw.githubusercontent.com/wenhuchen/Table-Fact-Checking/2ab782ba42b5808076ac91fec846473aa5315a79/data/all_csv/2-11789730-2.html.csv)；表头：['team', 'season', 'regular season', 'tournament', 'total']

独立开发题数：2；错变对：0；对变错或失败：0；有至少两个具体步骤观察的任务：2。

程序选择：`retain_dev_compatible`。该选择不替代真实审核。

实际模型原始反思：

The task read a table and then ran a count operation on one column, filtering for a particular value. Both tool calls returned successful results with no errors. The final report used the count result plus several row-level evidence items to support its prediction.

For the next independent task, the checks should focus on whether the filtering and counting logic actually matches the claim being tested. Specifically, verify that the column chosen for the filter is the one the statement refers to, that the filter value correctly represents the condition in the statement, and that the count result is interpreted correctly. Also confirm that the row-level evidence cited actually corresponds to the rows selected by the filter, and that the final prediction follows logically from the count and the claim's wording.

This reflection may not apply if the next task uses a different table structure, a different type of operation, or a claim that involves comparisons across multiple columns rather than a single-column filter. It also may not apply if the statement's wording requires interpreting a column differently than its header suggests, or if the table has missing or ambiguous values.

实际模型方法正文：

When a claim asserts that one entity is the only one satisfying a condition, a filtered count can test it. Confirm the filter column matches the claim's attribute, the filter value matches the condition, and the count is read as the number of matching rows. Then check that cited row evidence corresponds to the selected rows and that the prediction follows from the count and the claim's wording.

具体步骤：

- `read_full_table`：Read the full table and confirm the header names and row values needed for the claim.
  例外：If the table is too large to read fully, read only the columns and rows relevant to the claim.
- `bind_columns`：Identify which column corresponds to the attribute named in the claim and confirm its header matches the claim's wording.
  例外：If the claim's attribute is ambiguous or not directly represented by a header, do not proceed with a single-column filter.
- `select_scope`：Determine the filter value that represents the condition in the claim and apply it to the bound column.
  例外：If the condition involves ranges, multiple values, or negation, use an appropriate operator rather than a simple equality filter.
- `aggregate`：Run a count operation on the bound column with the chosen filter and record the selected row identifiers.
  例外：If the operation returns an error or no rows, re-check the column binding and filter value before interpreting the result.
- `compare`：Compare the count result with the claim's exclusivity wording to decide whether the claim is supported or refuted.
  例外：If the claim does not assert exclusivity, do not use the count alone to decide the prediction.
- `check_report_consistency`：Verify that the cited row-level evidence matches the rows selected by the filter and that the final prediction follows from the count and the claim.
  例外：If the cited evidence includes rows not selected by the filter, treat the report as inconsistent.

适用触发：count, universal, comparison

总体例外：

- The table structure differs from a simple row-per-entity layout.
- The claim involves comparisons across multiple columns rather than a single-column filter.
- The claim's wording requires interpreting a column differently than its header suggests.
- The table contains missing or ambiguous values that affect the filter or count.
- The operation type is not a count or does not involve filtering.

实际生成与来源日志：`D:\大四上实验课\artifacts\public_benchmark\ev-v1\formation-v3\proposal-2.public.json`

## 4. Verifying filtered counts and row selection in table claims

知识ID：`knowledge_6ff9b035298b4fec81921f74ef301e5b`

先读表题与完整表，条件只作用于指定列；确定性计数后核对选中行、遗漏或重复及引用。

形成任务：`tabfact:r2_training_all:2-13821868-6.html.csv:0`

原文：[官方CSV](https://raw.githubusercontent.com/wenhuchen/Table-Fact-Checking/2ab782ba42b5808076ac91fec846473aa5315a79/data/all_csv/2-13821868-6.html.csv)；表头：['game', 'date', 'opponent', 'score', 'location', 'record']

独立开发题数：2；错变对：0；对变错或失败：0；有至少两个具体步骤观察的任务：1。

程序选择：`retain_dev_compatible`。该选择不替代真实审核。

实际模型原始反思：

The task read a table and then ran a count operation that filtered one column for a specific value. Both tool calls returned successful results with no errors, and the final response reported a prediction along with supporting row identifiers. The next independent task should verify that the filter column and value were bound to the correct header, that the count operation actually counted rows rather than something else, and that the selected row identifiers correspond to rows whose filtered column truly matches the requested value. It should also confirm that the table caption and scope align with the claim being checked, and that no rows were omitted or duplicated during reading. This reflection may not apply if the table schema differs, if the filter value appears in multiple columns, if the table is truncated or paginated, or if the claim depends on information outside the visible table. No semantic error is asserted here because there was no official correctness feedback and no explicit tool failure.

实际模型方法正文：

When a claim depends on counting rows that match a value in a specific column, first read the full table and confirm the caption and scope match the claim. Bind the filter column to the correct header and ensure the filter value is compared against that column only. Run the count operation and inspect the selected row identifiers. Check that every selected row truly contains the filter value in the bound column and that no matching rows were omitted or duplicated. Finally, confirm the reported prediction and evidence identifiers are consistent with the count result.

具体步骤：

- `read_full_table`：Read the entire table and confirm the caption and row scope align with the claim being checked.
- `bind_columns`：Identify the column header that the filter value should be compared against and confirm the filter is bound to that header.
- `aggregate`：Run the count operation with the filter applied to the bound column and value.
- `compare`：Inspect the selected row identifiers and verify each selected row contains the filter value in the bound column.
- `check_report_consistency`：Confirm the reported prediction and evidence identifiers match the count result and selected rows.

适用触发：count, general

总体例外：

- The table schema differs from the expected columns.
- The filter value appears in multiple columns.
- The table is truncated or paginated and not all rows are visible.
- The claim depends on information outside the visible table.
- The count operation returns an error or unexpected result.

实际生成与来源日志：`D:\大四上实验课\artifacts\public_benchmark\ev-v1\formation-v3\proposal-3.public.json`
