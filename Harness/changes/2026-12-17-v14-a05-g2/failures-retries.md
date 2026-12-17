# A05 · P0-05 失败与重试记录

## 本轮实跑失败样本

**0 条**。两批次（00 模式 7 条 + 四模式 28 条）全部 PASS，无 FAIL、无 BLOCKED 主记录，
无重试（`attempt` 全部 = 1，`error` 字段全空）。失败归因字段（`error` / `outcome`）已
在主记录结构中就位，供后续正式批次使用。

## 开发过程中的缺陷（已修，非运行失败）

| # | 现象 | 根因 | 修复 | 验证 |
|---|---|---|---|---|
| 1 | 播种报 `invalid input for query argument $6: '2026-12-13' ('str' object has no attribute 'toordinal')` | asyncpg DATE 参数要求 `date` 对象，夹具误传 ISO 字符串 | `procurement_db_fixture.seedProcurementFixture` 直接传 `row.promisedAt` | 集成测试绿 |
| 2 | 首跑时 best-effort evidence 落库尝试连 `localhost:5432`（默认 DATABASE_URL 指向开发库） | 运行器进程未钉死库 URL，旁路写入按默认配置寻址 | `_runSmoke` 解析 URL 后立即 `os.environ["DATABASE_URL"] = url`（隔离纪律：旁路写入只落同一专用测试库） | 复跑后 evidence 全部落入 qa_metadata_test_v14a05 |
| 3 | CLI 用例在事件循环内调 `asyncio.run` 崩 | pytest-asyncio auto 模式下 async 测试已有运行中循环 | CLI 用例改同步（运行器内部自带事件循环） | 14 集成用例绿 |

## 环境阻塞（BLOCKED / 未执行，非缺陷）

1. **真实 LLM 问答不可用**：`http://localhost:11434` 探活失败（ollama 未运行）；
   `DEEPSEEK_API_KEY` 为空 ⇒ keyless 路由按既有经验（memory: chat-llm-router-keyless-500）返回 500。
   ⇒ 生成/答案阶段、撤权与冲突语义场景本轮未执行（复跑命令见 verification.md §6）。
2. **业务批准 = 0**（外部待验）：A04 precheck exit 3、score official=false。
   本包不代签；正式 160 条实测等待批准集非空后复跑。
