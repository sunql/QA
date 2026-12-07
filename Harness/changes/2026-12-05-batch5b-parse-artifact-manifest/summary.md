# 变更：2026-12-05-batch5b-parse-artifact-manifest

- **日期**：2026-12-05 ~ 2026-12-07
- **作者**：Claude / 6 任务批次（每任务独立审查 + 修复轮；T3/T4/T5 由控制器接手修复）
- **Phase**：交付 2 §5 缺项 —— 解析产物清单 / coverage
- **状态**：**done**（6 任务收口；真栈冒烟 + A5 回归回填）
- **迁移版本**：**0196**（`document_parse_run` 三列 + 三个 CHECK）
- **设计稿**：`docs/superpowers/specs/2026-12-05-batch5b-parse-artifact-manifest-design.md`
- **计划**：`docs/superpowers/plans/2026-12-05-batch5b-parse-artifact-manifest.md`
- **分支**：`feat/batch5b-parse-artifact-manifest`

---

## 1. 需求

V0.1 设计稿 §5：`document_parse_run` 应含 `artifact_key/artifact_hash/coverage`（产物清单，可审计）；
MinIO 派生产物放 `documents/{catalogId}/{versionId}/{parseRunId}/`，按运行保存结构化 JSON；原件与解析产物
分别校验哈希，**成功的产物清单作为该次解析的读取依据**；§4「解析记录同时保留解析器输出和标准化输出」。

## 2. 批次任务台账

| Task | 内容 | 状态 | Commit |
|---|---|---|---|
| 1 | 迁移 0196 + ORM 三列 + 三个 CHECK | done 审查 Approved | `c9bb4c06` |
| 2 | 产物与 coverage 纯函数 + 路由页数信息 | done 复审 Approved（3/3 FIXED） | `f8fee305` `8ac21656` |
| 3 | 落盘接线（persistParseRun + Worker + 同步链） | done（控制器修复：字节哈希回验 + 15 处测试桩自洽） | `fdbe11ae` `09b9e231` |
| 4 | 读取面（run 列表带三列 + 产物端点） | done（控制器修复：原始字节 + 读侧先查长度 + 超限用例） | `9c7af1a5` `ca82c962` `97c6f360` |
| 5 | 生命周期（删文档回收 + CLI 对账 + 审计标记） | done（控制器修复 3 Critical） | `24f24a3c` `b44f2ff6` |
| 6 | 端到端验证 + A5 + 文档收口 | done | 本 commit |

## 3. 关键实现

### 3.1 数据模型（0196）

`document_parse_run` 加三列（**均可空、零回填**）：`artifact_key VARCHAR(512)`、
`artifact_hash VARCHAR(64)`、`coverage JSONB`（ORM 用 `JSONB(none_as_null=True)`）。
三个 CHECK（ORM⇄迁移逐字一致）：`(artifact_key IS NULL) = (artifact_hash IS NULL)`；
`artifact_hash IS NULL OR artifact_hash ~ '^[0-9a-f]{64}$'`；
`coverage IS NULL OR jsonb_typeof(coverage) = 'object'`。
「零回填」用「先种既有行再往返」断言（非 `count==0` 恒真）；另加**迁移文本比对**测试
（`alembic check` 检不出 CHECK 文本漂移，扰动实验证实）。

### 3.2 产物与 coverage（纯函数）

`app/services/document_artifact_service.py`（无 DB/MinIO/httpx 依赖）：
`canonicalJsonBytes`（sort_keys + 紧凑分隔符 ⇒ 确定性）、`serializeArtifact`（超 64MB 抛
`ArtifactTooLargeError`，**不截断**）、`artifactPrefix/artifactObjectKey`、`buildStandardizedPayload`
（快照取**不可变** `original_text`）、`buildCoverage`（逐页四态/图片页/整档降级/无 perPage 下界/
截断透传；未知 `sourceMethod` 计入 failed；`blocksMaxPage` 单列下界）、`buildManifest`、`verifyManifest`、
`resolveArtifactEntry`（允许列表：`..`/未登记名一律拒绝）、`verifyArtifactEntry`。
`RoutedParseResult` 加 `totalPageCount` / `pageLimitTruncated`（带默认值 ⇒ 既有调用方零改动）。

### 3.3 落盘与读取

- 落盘：`persistParseRun` 新增带默认值参数（catalogId/sourceKey/sourceSha256/totalPageCount/
  pageLimitTruncated）⇒ 块行写入 + 产物写对象 + **三列同事务回填**；写失败 ⇒ 三列 NULL + run 仍
  READY + warning（降级不阻断检索）。
- **源哈希回验**：Worker 用**已读字节**的 SHA-256 比对版本行 sha256（零额外 IO）⇒ 不符即中止
  （原件可能被替换），不落 run、不写产物；同步链沿用既有「脱钩即跳过」。
- 读取：`GET .../runs` 带 `artifactKey/artifactHash/artifactStatus(PRESENT|MISSING)/coverage`；
  `GET .../artifacts[/{name}]` 返回**被校验过的原始字节**（哈希即承诺）；读前按 content-length
  拒超大对象（不进内存）；篡改 409 / 未登记名 400 / 跨 catalog 404 / 空产物 404+MISSING。

### 3.4 生命周期

- 删文档 ⇒ 按 run 前缀回收产物对象（**前缀必须带尾斜杠**，否则 `documents/1/2/1` 连带删
  `documents/1/2/10/…` ⇒ 数据丢失）；失败只 warning + 审计 `_artifactsDeleteFailed`，不阻塞 DB 删除。
- CLI `python -m scripts.parse_artifact_admin rebuild|verify|prune --catalog-id <id>`：
  rebuild 复用落盘层**同源** `buildStandardizedBlocks` + `generatedAt = run.created_time`
  ⇒ 逐字节一致、哈希不漂移，并**回填三列**；verify 哈希不符 ⇒ 非零退出；prune **只删 FAILED**。

## 4. 已知限制

- 产物是**文档私有**的派生数据（按 catalog/version/run 寻址，非内容寻址）⇒ 删文档必须回收；
  `media/`、`sources/` 仍是内容寻址共享资产。
- `coverage` 的 `pageCoverage` 在无 perPage 时以块内最大页码作分母 ⇒ 实为**上界**（`blocksMaxPage`
  单列下界供读者校正）。
- 列表侧 `artifactStatus` 只有两态（PRESENT/MISSING）；`HASH_MISMATCH` 仅由读取端点 409 表达
  （列表侧不读对象存储，避免 MinIO 抖动让整列失真）。
- `document_service.py` 已 829 行（既有债，本批 +27）；`neo4j_client.py` 同类。
- 集成测试的产物对象键确定性（`documents/{catalog}/…`）在**同 MinIO 桶并发 pytest** 下会互相污染
  ⇒ 测试用显式随机 catalog id + 前缀清理。
- `PROMPT_VERSION` 之类持久化口径本批不涉及；CLI rebuild 不重建 `source.*` 的 `verified`（为 null）。

## 5. 影响面

| 层 | 变化 |
|---|---|
| DB | 迁移 0196（三列 + 三 CHECK，零回填） |
| MinIO | 新增 `documents/{catalog}/{version}/{run}/` 前缀（manifest.json + parse.json） |
| 后端 | 新 `document_artifact_service` / `document_artifact_read_service` / `document_artifact_cleanup`；`document_parse_persistence` / `document_parser_routing` / `document_service` 改造；新端点 `document_artifacts.py`；新 CLI |
| 检索 | **零变化**（产物不参与召回路径） |

## 6. 硬验收项

- 迁移：三列可空零回填 + 三 CHECK + ORM⇄迁移对称 + 迁移文本漂移守门
- coverage 口径：逐页四态 / 图片页 / 整档降级 / 无 perPage 下界 / 截断透传
- 产物确定性：同输入两次字节相同；`originalText` 取不可变 `original_text`
- 落盘：三列同事务；写失败降级；源哈希不符 ⇒ 不落 run/产物
- 读取：哈希即承诺；篡改 409；未登记名 400；越权 404；超限不进内存
- 生命周期：复核不重写产物；删文档回收（不误删其它 run）；CLI rebuild/verify/prune
- A5 不退步；ruff 净新增 0

## 7. 测试汇总

| 套件 | 结果 |
|---|---|
| 产物单测 / 路由单测 | 18 + 4 全绿 |
| 落盘 / 读取 / 生命周期集成 | 4 + 16 + 7 全绿 |
| 批内回归（8 文件） | **143 passed + 2 既有基线红** |
| ruff | 新文件 0；既有文件 7 处既有债 |

## 8. 部署验证（真栈冒烟，2026-12-07）

重建后端镜像 + 迁移 0196（测试库与开发库均已升级）+ 上传合同：
- run 三列齐备（`artifact_key=documents/363/114/98/manifest.json`、hash 64 位、coverage 为 object）；
- `GET .../runs` ⇒ `artifactStatus=PRESENT` + coverage（页来源/块类型/样板计数等）；
- `GET .../artifacts/manifest.json` ⇒ 200，**下载字节 sha256 == artifact_hash**（哈希即承诺）；
- `GET .../artifacts/parse.json` ⇒ 200，块级 `originalText` 与块行一致；
- CLI `verify --catalog-id 363` ⇒ 通过（exit 0）；
- 删文档 ⇒ MinIO `documents/363/` 由 2 个对象变 0；DB run/catalog 归零；
- **A5（v2 + `--corpus-only`）**：0.9877 / 1.0 / 0.9839 / 1.0 / 1.0 —— 逐项等于基线。

## 9. 关联

- 设计：`docs/superpowers/specs/2026-12-05-batch5b-parse-artifact-manifest-design.md`
- 计划：`docs/superpowers/plans/2026-12-05-batch5b-parse-artifact-manifest.md`
- 管线 wiki：`Harness/wiki/document-pipeline.md`「解析产物清单 / coverage」节
- 设计稿：`docs/1125/QA-System_文档上传与解析入库详细设计_V0.1.md` §4、§5
