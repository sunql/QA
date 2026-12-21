# baseline · 关联有效期写入口

- **基线 HEAD**：`2fed8ffd`（最新 main）　｜　**分支**：`feat/v14-relvalid-write`　｜　**迁移 head**：`0225 (head)`
- **上游已合入**：`2026-12-21-v14-ont04-relvalidity`（读侧判定 + 列语义 + 迁移 0225）；`2026-12-21-v14-batch47-handover`（待裁决清单，E6 = 本包）
- **本包复用**：列与迁移（**不新增迁移**）、`knowledge/relation_validity` 唯一口径、既有审核/审计服务
- **本包改动**：`services/knowledge/relation_validity.py`（+ 写侧纯函数）、`services/document_service.py`（写入口 + 审计 + 错误翻译）、`api/v1/documents.py`（传 actor）、`domain/schemas.py`（3 个 DTO）、`services/messages_zh.py`（1 条文案）、2 个新测试文件
- **CI 相关面**：**未触**（`config.py` / `main.py` / `_testapp.py` / 迁移 / seed 脚本 / `.github/**` 均未改）
- **新增 integration 文件**：**1 个**（`test_v14_relvalid_write.py`）⇒ **需重算 CI 基线**
