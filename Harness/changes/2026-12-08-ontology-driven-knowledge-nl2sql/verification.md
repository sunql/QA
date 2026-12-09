# 验证手册：本体驱动的知识增强 NL2SQL

> 对应变更：[summary.md](./summary.md)　设计：[docs/superpowers/specs/2026-12-08-ontology-driven-knowledge-augmented-nl2sql-design.md](../../../../docs/superpowers/specs/2026-12-08-ontology-driven-knowledge-augmented-nl2sql-design.md)
>
> 代码：merge commit `5ed2cf09`（迁移 `0200_doc_entity_relation_candidate`）
> 本手册分三层：**A 自动化回归**（已过）→ **B 组件级真库验证**（抽取/复核/过滤）→ **C 端到端问答验证**（注入是否真进 prompt）。
> **B/C 两层是本批的真正验收点**；A 只证明没打破旧行为。

---

## 0. 前置：让新代码跑起来

合并后**现役容器仍是旧镜像**（含新代码的镜像构建时间 = 合并时间之后），DB 也还在迁移前。直接看页面/接口会得到「功能不存在」的假象。

```bash
# 0.1 重建后端镜像（基础层已缓存 ⇒ 1–2 分钟）
cd /Users/sunql/Prejectcode-th/MyWiki/wiki/aicode/qa-system
./scripts/build_backend_images.sh --skip-base

# 0.2 worker 用的是另一个镜像名，必须手动打 tag（否则 worker 跑旧代码）
docker tag qa-system-backend:latest qa-backend:offline

# 0.3 重建前端（复核页是新页面，前端镜像不重建则 404）
./scripts/build_frontend_image.sh

# 0.4 换镜像（三件套一起：backend + 两个 worker，否则 worker 落后 ⇒ 编排假超时）
docker compose -f docker/docker-compose.yml up -d --no-build --no-deps --force-recreate backend
docker compose -f docker/docker-compose.yml --profile document up -d --no-build --no-deps --force-recreate document-worker
docker compose -f docker/docker-compose.yml --profile agent-orchestration up -d --no-build --no-deps --force-recreate agent-orchestration-worker
```

**验收**：迁移版本已到 0200，且容器内确有新文件。

```bash
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "select version_num from alembic_version"'
docker exec qa-backend ls /app/app/services/document_relation_extraction_service.py
docker exec qa-backend ls /app/alembic/versions/0200_doc_entity_relation_candidate.py
```

期望：`0200_doc_entity_relation_candidate` + 两个 `ls` 都有输出。

---

## A 层：自动化回归（已通过）

```bash
cd backend
export TEST_DATABASE_URL='postgresql+asyncpg://qa_user:<pw>@127.0.0.1:5433/qa_metadata_test_onto'
uv run pytest app/tests/unit/test_knowledge_entity_keys.py \
  app/tests/unit/test_document_relation_extraction_prompt.py \
  app/tests/unit/test_chat_document_context.py \
  app/tests/unit/test_sql_stage_document_context.py \
  app/tests/integration/test_document_relation_extraction.py \
  app/tests/integration/test_entity_keys_from_recall.py \
  app/tests/integration/test_doc_relation_candidate_table.py -q
```

前端：

```bash
cd frontend && npm test -- src/tests/documentRelationReview.test.tsx && npx tsc -b
```

> ⚠️ `test_sql_stage_document_context.py` **必须在 `tests/unit/`**：放 integration 目录会被 autouse 门禁卡在 setup ⇒ 永远不被 `pytest app/tests/unit` 收集 ⇒ CI 从未验证过它（本批踩过）。

---

## B 层：组件级真库验证

### B1 · 自动抽取：跑一篇已发布文档

触发方式二选一：

- **自动**（真实路径）：上传一篇文档 → 走完解析 → 发布 ⇒ worker 在 `publishDue` 时自动抽取。
- **手动补跑**（联调首选，不必重新上传）：
  ```bash
  TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api/v1/auth/login \
    -H 'Content-Type: application/json' \
    -d '{"username":"admin","password":"<口令>"}' | jq -r .accessToken)

  curl -s -X POST "http://127.0.0.1:8000/api/v1/document-relations-review/extract?catalogId=<catalogId>" \
    -H "Authorization: Bearer $TOKEN"
  ```
  返回 `{"auto": N, "pending": M, "skipped": K}`：
  - `auto` = 高置信直接写生效关联（≥0.85）
  - `pending` = 低置信进待复核
  - `skipped` = 被白名单丢弃

**选哪篇文档**：要 `published_version_id` 非空 **且** `ai_context_enabled = true` **且** 有块（否则必被跳过）。

```bash
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "
select c.id, c.document_name, c.ai_context_enabled,
       (select count(*) from document_block b where b.parse_run_id = c.published_index_run_id) as blocks
from document_catalog c
where c.published_version_id is not null and c.ai_context_enabled
order by blocks desc limit 6"'
```

**验收（两条都要看）**：

```bash
# 生效关联（高置信直接写这里）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select document_id, entity_type, entity_key, relation_type from document_entity_relation order by document_id"'

# 待复核（低置信进这里）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select id, document_id, entity_type, entity_key, confidence, reason, status
from document_entity_relation_candidate order by id desc"'
```

**日志**（抽取失败只 warning，不阻塞发布）：

```bash
docker logs qa-document-worker 2>&1 | grep -E "关联抽取|文档关联"
```

关键日志常量：`关联抽取跳过：文档尚未发布` / `该文档已被关闭 AI 上下文` / `发布批次没有可用文档块` / `关联抽取总开关已关闭`。

### B2 · 复核流转

页面：`http://127.0.0.1:5173/admin/document-relations-review`（侧栏「文档关联复核」，`section.foundation`，sort 427）。

或走 API：

```bash
# 列出待复核
curl -s "http://127.0.0.1:8000/api/v1/document-relations-review?status=PENDING" -H "Authorization: Bearer $TOKEN" | jq

# 接受 ⇒ 写生效关联并转正
curl -s -X POST "http://127.0.0.1:8000/api/v1/document-relations-review/<candidateId>/review" \
  -H "Authorization: Bearer $TOKEN" -H 'Content-Type: application/json' \
  -d '{"accept": true}' | jq
```

**验收**：
- 接受后该候选 `status` 变 `ACCEPTED`，且 `document_entity_relation` 多出一行
- 对同一候选**再复核 ⇒ 409**（终态不可逆）
- 不存在的 candidateId ⇒ 404
- 非 admin ⇒ 403

### B3 · 按本体对象过滤文档（G2）

`entityKeys` 构造与匹配口径：
- 形如 `ONTOLOGY_CLASS:SUPPLIER` / `ONTOLOGY_PROPERTY:SUPPLIER.DELIVERY_DAYS` / `ONTOLOGY_METRIC:KPI_PAYMENT_ON_TIME`
- **两侧都大写**，`split(":", 1)` 后**元组必须完全相等**；不含 `:` 的 key 被丢弃
- 匹配发生在 `knowledge/document_search.py`（消费侧对 `entity_type` 与 `entity_key` **都**归一化）

**验收（这是最容易假绿的一段）**：先确认库里关联的 `entity_key` **形态**与召回产出的 `entityKey` **形态**一致：

```bash
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -tAc "
select r.entity_type, r.entity_key, upper(r.entity_type), upper(r.entity_key) from document_entity_relation r"'
```

如果库里的 `entity_key` 是 PascalCase（`Supplier`）而召回产出全大写（`SUPPLIER`），两边都归一化后才能相交 —— **两侧任一侧漏归一化 ⇒ `kept: []` 且测试仍全绿**（本批 C-1 就是这个坑，夹具用全大写 `DIM_SUPPLIER` 恰好绕开）。

### B4 · 抽取总开关

```bash
# 关（读 system_config 表，不是环境变量；改完无需重启）
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
INSERT INTO system_config (key, value, description, updated_time)
VALUES (\x27DOCUMENT_RELATION_EXTRACT_ENABLED\x27, \x27false\x27, \x27本体关联自动抽取总开关\x27, now())
ON CONFLICT (key) DO UPDATE SET value = \x27false\x27, updated_time = now()"'

# 再跑一次 B1 的手动抽取 ⇒ 应返回全 0，且日志出现「关联抽取总开关已关闭」
```

⚠️ 只有**字面量 `"false"`** 才关；`"0"` / `"off"` 会被当作**开启**。

---

## C 层：端到端问答验证（注入是否真进 prompt）

### C1 · 先在「两个开关都关」状态下打基线

```bash
# 确认开关未设（默认关）
grep -c "CHAT_DOC_CONTEXT" docker/.env   # 期望 0
```

问一句命中本体对象的问题（如「供应商逾期率是多少」），确认回答里**没有**文档依据。

### C2 · 打开答案阶段开关

```bash
# 在 docker/.env 追加（只追加，不动 SECRET_KEY 等）
printf '\nCHAT_DOC_CONTEXT=1\n' >> docker/.env
docker compose -f docker/docker-compose.yml up -d --no-build --no-deps --force-recreate backend
```

⚠️ 开关读 `os.environ` ⇒ **必须 recreate 容器**，只 `restart` 不生效。

再问同一句：期望回答出现「文档称……，本次数据为……」这类**带来源**的引用，且**数值以查询结果为准**（文档不改数）。

### C3 · 打开 SQL/计划阶段开关（G3，本批的核心增量）

```bash
printf 'CHAT_DOC_CONTEXT_SQL=1\n' >> docker/.env
docker compose -f docker/docker-compose.yml up -d --no-build --no-deps --force-recreate backend
```

此时才会构造 `entityKeys` 并**只检索关联文档**。验收：
- 生成的 SQL 受文档口径影响（与 C2 只影响答案不同）
- 首次生成与**回灌重试**用**同一份**文档依据（`outcome.documentContext` 随 `replace()` 保留）

### C4 · 三条问答路径都要覆盖（I-1 的教训）

| 路径 | 入口 | 断言 |
|---|---|---|
| 非流式单步 | `POST /api/v1/chat` | 文档依据进答案 |
| 流式单步 | `POST /api/v1/chat/stream` | 同上 |
| 多步 | 多步编排 run | `documentContext` 在 `_executeDataStep` 传下去 |

**假绿陷阱**：`user is None` 时 `_documentContextForPlan` 直接返回 `None` ⇒ 文档依据**静默不生效**。若某条路径忘了传 `user`，只有该路径失效，其余路径正常，测试用另一条路径就发现不了 ⇒ **三条路径各测一次**。

### C5 · Token 计量（C2 修复项）

每次 LLM 调用必须记 Token 与成本：

```bash
docker exec qa-postgres sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "
select purpose, count(*), sum(prompt_tokens), sum(completion_tokens), sum(total_cost)
from session_token_usage where purpose like '"'"'document%'"'"' group by 1"'
```

期望出现 `purpose = document_relation_extract` 的行。

---

## D 层：回滚演练
```bash
# 关掉两个注入开关并重建容器 ⇒ 文档依据路径立即停止
sed -i '' '/^CHAT_DOC_CONTEXT/d' docker/.env
docker compose -f docker/docker-compose.yml up -d --no-build --no-deps --force-recreate backend

# 关掉抽取总开关（读表，无需重启）
# 见 B4
```

**不需要**回滚迁移：0200 是纯新增表，downgrade = drop 表。

---

## 已知残余（合入时已记录，不阻断验证）

| 项 | 影响 | 建议 |
|---|---|---|
| `DOCUMENT_RELATION_EXTRACT_ENABLED` 只认字面量 `"false"` | `"0"`/`"off"` 会被当开启 | 复用 `kpi_metric_switches._FALSY` |
| 别名匹配大小写敏感 | 极端形态下漏配 | 归一后比较 |
| 词表 201 行/类型上限 | 超出的对象抽不到 | 按需扩 |
| `createRelation` 内部 rollback 丢 CAS 的极端竞态 | 极低概率重复写 | 幂等已覆盖 |
| `related_entities.code` 归一后变大写 | API 展示值漂移 | 匹配用归一集合、展示用原值 |
| 契约自由文本未折叠换行 | 展示格式 | 另批 |
| `document_pipeline_models.py` 916 行 | 超 800 行软限 | 拆分 |

---

## 本地实测记录（2026-12-09）

环境：本地 docker 栈（arm64），DB `qa_metadata`，迁移 `0199 → 0200`，镜像重建后三个容器同 Image ID。

### 环境准备（踩了两个坑）

1. **buildx 拉基础镜像元数据卡死**（Docker Hub 黑洞）⇒ 走 `Harness/wiki/operations-runbook.md` 的「本地 registry 承接基础镜像」手法（`docker run registry:2` + `sed '1d'` 去 syntax 行 + `--build-arg RUNTIME_BASE=localhost:5001/...`）。
2. **worker 用的镜像名不止一个**：
   - `document-worker` ⇒ `image: qa-backend:offline`（compose 显式钉的离线名）⇒ 需 `docker tag qa-system-backend:latest qa-backend:offline`
   - `agent-orchestration-worker` ⇒ compose **派生名** `qa-system-agent-orchestration-worker` ⇒ 需单独 `docker tag`
   - 只换 backend 不换 worker ⇒ worker 落后 ⇒ 编排 run 永 QUEUED ⇒ 前端报「超时」（runbook §worker 同步铁律）

### B 层结果

| 项 | 结果 |
|---|---|
| B1 手动抽取（catalogId=287，153 块） | `{"auto":2,"pending":4,"skipped":0}` ✅ |
| 生效关联写入 | 2 行（`DIM_SUPPLIER` / `DIM_IMATERIAL` ⇒ `document_entity_relation`）✅ |
| 待复核写入 | 4 行 `PENDING` ✅ |
| B2 接受候选 id=1 | `status=ACCEPTED` + 写入 `document_entity_relation` ✅ |
| B2 重复复核 | HTTP **409**（终态不可逆）✅ |
| B2 不存在的 candidateId | HTTP **404** ✅ |
| 非 admin | HTTP **401** ✅ |
| B3 无 entityKeys | 4 篇（语义 topK）✅ |
| B3 `ONTOLOGY_CLASS:DIM_SUPPLIER` | **只剩**中远合同 ✅ |
| B3 `ONTOLOGY_CLASS:DIM_IMATERIAL` | **只剩**中远合同 ✅ |
| B3 `ONTOLOGY_CLASS:DWD_PURCHASE_ORDER_DTL`（低置信候选，未转正） | **空** ⇒ 候选不参与检索 ✅ |
| B4 总开关置 `"false"` | 抽取返回全 0 + 日志「关联抽取总开关已关闭」✅（且未调 LLM） |
| C5 Token 计量 | `purpose=document_relation_extract`，3 次 / 17865 prompt tok / cost_source=measured ✅ |

### C 层结果（prompt 注入探针）

> ⚠️ **不要用完整问答来验这一层**：本地 LLM 慢（单次 >5 分钟），且本地本体数据本身有问题（`DWD_PURCHASE_ORDER_DTL` 不属于选中类 ⇒ SQL 生成报错），失败点与本批无关。
> 正确做法：**直接调与线上完全相同的 prompt 构造函数**（`_buildSystemPrompt(..., documentContext=...)` / `answerPromptSection`），断言文档块出现/不出现。

| 状态 | SQL 阶段 prompt 含文档标题 | 含 `<document_context>` | 答案阶段含「文档依据」小节 |
|---|---|---|---|
| 两个开关都关 | ❌ | ❌ | ❌ |
| 两个开关都开 | ✅ | ✅ | ✅ |

开关开启后实际注入的文档块（截断）：

```
文档依据（**仅供参考的口径/规则来源**；不得用它改写上面的查询结果数值）：
- 《中远供应链采购合同》（DOC-EVAL-001）：条 违约责任 6.1 卖方逾期交货的，每逾期一日，
  按合同总金额的 0.3% 向买方支付逾期交货扣款（违约金），6.2 上款扣款自约定交付日次日起算，
  累计不超过合同总金额的 20%；逾期超过 30 日的，买方有权解除合同并要求赔偿损失。
```

⇒ 真实合同条款进了 prompt，且带来源标题。

### 前端 E2E（`scripts/e2e_smoke/qa_review_page_e2e.mjs`）

Playwright 真浏览器：登录 → 复核页（API 200，表格 4 行、置信度可见）→ 侧边栏「文档关联复核」→ 点击导航成功。

> ⚠️ 菜单项渲染为 `<button data-nav-item="item.documentRelationReview">`，**不是** `<a href>` ⇒ 选择器用 `a[href=...]` 会误报「菜单缺失」。

### 本次验证发现并修掉的缺陷

1. **复核页「对象」列被压成竖排单字符**（`D W D_ SU PP LI ER_`）——`entityKey` / `reason` 两列未设宽度，其余列固定宽合计 890px，剩余空间被 reason 长文本吃掉。
   修复：`entityKey` width 260 + `ellipsis`；`reason` width 320 + `ellipsis`；表格加 `scroll={{ x: 1470 }}` 横向滚动。
2. **runbook / summary 漏了终审修复引入的第三个开关** `DOCUMENT_RELATION_EXTRACT_ENABLED`（读 `system_config` 表，不是环境变量）——runbook 当时仍写着「本批没有全局抽取总开关」。已更正，并标注「改 DB 无需重启 / 改环境变量必须 recreate」。
