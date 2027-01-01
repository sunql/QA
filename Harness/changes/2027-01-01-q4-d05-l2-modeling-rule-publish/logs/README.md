# logs 说明

- `requests.jsonl`：本轮 239 次 HTTP 请求/响应的**逐条原始记录**（由 `tools/q4d05_env.py::req`
  在每次调用后追加）。为控制仓库体积，超过 1500–4000 字符的请求/响应体做了截断标记
  （`…（截断）` / `…（已截断；原长 N 字符）`）；完整结构化读数见 `evidence/*.json`。
- `run_*.log`：各工具脚本的运行记录。**说明**：原始 stdout 在首次落盘后因后处理滤除
  SQLAlchemy SQL echo 时被误删；现有文件为**事后按 `evidence/*.json` 归档的摘要**
  （含命令、`EXIT_CODE`、对应 evidence 文件与关键读数），文件头已注明「非原始 stdout」。
  所有 HTTP 级原始事实仍可在 `requests.jsonl` 中逐条核对。
- `run_l2_05_restore_14b.log`：**真实失败现场原始日志**（exit 1：`POST /semantic/releases`
  编译 500 `ValueError: 本体数据异常：header_class_id=None 不存在于 ontology_class`，未做摘要替换）。
- `vitest_ontologyModelingRule.log`：前端 `npx vitest run src/tests/ontologyModelingRule.test.tsx`
  原始输出（13 passed，exit 0）。
- 所有脚本均断言 `DATABASE_URL` 以 `/qa_metadata_test_q4d05` 结尾（拒绝连共享 5433）。
