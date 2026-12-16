# D03 · ONT-02 —— 回退演练

2026-12-16 ｜ 包号 **D03 · ONT-02** ｜ 基线 SHA `12699c55`

## 1. 回退口径（任务书第 6 节）

> **回退演练**：关闭新详情入口回列表，**保留责任字段和服务端权限**。

拆成三件必须**分别**成立的事：

| # | 回退对象 | 回退后的状态 | 不可被回退掉的东西 |
|---|---|---|---|
| R1 | **新详情入口**（卡片标题 → 类详情抽屉 / 深链 `?classId=`） | 「类」页回到**列表/卡片双视图**（列表为主），抽屉入口关闭 | 责任字段（`responsible_department` / `responsible_user`）**保留** |
| R2 | **本包的前端修复**（错误态 / 陈旧 classId / 刷新 / 深链显示名） | 回到 #219 的行为（已知缺陷随之复现） | 服务端**权限与责任字段语义**不变 |
| R3 | **后端** | **零改动** ⇒ 无需回滚 | 写闸（`requireAdmin` + `assertCanModify`）与读口径（读开放）**原样保留** |

⚠️ **本包后端生产代码改动量 = 0**（`git diff --stat` 只含前端 4 个文件 + 3 个新增文件）
⇒ **回退只需回退前端**，**不存在数据回滚、不需要迁移回退**。

## 2. 已执行的回退演练（实测）

### 2.1 演练动作

```bash
cd .worktrees/v13-d03
# 只回退「详情入口 + 本包修复」涉及的 4 个前端文件（保留新测试与档案）
git stash push -- frontend/src/components/ontology/ClassTab.tsx \
                  frontend/src/components/ontology/ClassDetailDrawer.tsx \
                  frontend/src/i18n/zh-CN.ts frontend/src/i18n/en-US.ts
```

⇒ 此时工作区代码 = **#219 状态**（抽屉 + 深链在，但错误态/陈旧 classId/刷新/深链显示名四项修复不在）。

### 2.2 演练结果

| 检查项 | 命令 | 结果 | 退出码 |
|---|---|---|---|
| 卡片视图 + 责任字段**未被回退破坏**（列表⇄卡片、待维护、去维护、保存失败、深链抽屉等 59 条既有断言） | `cd frontend && npx vitest run src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx src/tests/OntologyPage.test.tsx src/tests/OntologyPageExpired.test.tsx --reporter=basic` | **59 passed**（4 files 全绿） | **0** |
| 服务端权限与责任字段语义**不受影响**（后端零改动） | 见 `verification.md` §2 的后端批次（本包新增 7 条 + 既有写闸门 7 条） | 全绿 | **0** |
| 恢复 | `git stash pop` | 工作区回到修复态（`git status` 已确认 4 个文件为 modified） | 0 |

### 2.3 结论

- **R1 成立**：关闭详情入口后，「类」页仍是**列表 + 卡片**双视图，责任字段（部门/责任人）
  与「待维护」判定**完整保留**（59 条既有断言全绿）。
- **R2 成立**：本包的四项前端修复可**独立**回退，不牵连其它功能。
- **R3 成立**：后端**零改动** ⇒ 服务端权限（写闸 403 / 读开放）与责任字段语义**永不受前端回退影响**
  ⇒ **不存在「前端回退把权限一起回退掉」的风险**。

## 3. 生产回退预案（发布负责人执行，本包**未**执行）

本包**未部署生产**，故以下为**预案**，未演练：

```bash
# 1) 只回退前端镜像（后端镜像保持不变：后端零改动）
cd /home/qa-system/docker/
docker compose up -d --force-recreate frontend   # 使用回退标签的 frontend 镜像
# 2) 验证
curl -s http://127.0.0.1/api/v1/ontology/classes -H "Authorization: Bearer <admin>" | head -c 200
# 3) 回退判据：本体管理「类」页可列出全部活类；卡片视图可分组；责任字段仍显示；
#    非 admin 写本体类仍 403（服务端闸门未动）
```

| 回退判据 | 期望 | 核对方法 |
|---|---|---|
| 类列表可用 | 200 + 活类全量 | `GET /api/v1/ontology/classes` |
| 卡片分组可用 | 200 + `total` 与列表一致 | `GET /api/v1/ontology/classes/grouping?dimension=type` |
| 责任字段保留 | `responsibleDepartment` / `responsibleUser` 仍在响应里 | 同上响应体 |
| 写闸未松 | 非 admin `PUT /api/v1/ontology/classes/{id}` ⇒ **403** | curl + `X-User-Roles: user` |
| 数据未损 | 无迁移回退（后端零改动）⇒ 数据**零风险** | — |

## 4. 回退后**必须复跑**的验证（本包已跑，回退后请按同一命令复跑）

```bash
# 后端（D03 相关 5 个文件）
cd backend
TEST_DATABASE_URL="postgresql+asyncpg://qa_user:<pw>@localhost:5433/qa_metadata_test_v13d03" \
MILVUS_TEST_DB_NAME=qa_v13d03 TEST_NEO4J_URI=bolt://localhost:7688 \
uv run pytest -q -p no:randomly \
  app/tests/integration/test_ont_02_acceptance.py \
  app/tests/integration/test_ontology_class_grouping.py \
  app/tests/integration/test_ontology_class_grouping_acceptance.py \
  app/tests/integration/test_v13_d03_ont02_read_policy.py \
  app/tests/integration/test_ontology_class_property_write_gate.py

# 前端
cd frontend
npx vitest run src/tests/V13D03OntologyClassDetail.test.tsx \
  src/tests/ClassTabAuthorizedView.test.tsx src/tests/OntologyClassCard.test.tsx \
  src/tests/OntologyPage.test.tsx src/tests/OntologyPageExpired.test.tsx
npx tsc -b
npx playwright test e2e/v13-d03-ontology-class-card.spec.ts
```

⚠️ **回退到 #219 状态时**，`V13D03OntologyClassDetail.test.tsx` 会**红 6 条**
（那正是本包修的缺陷）⇒ 回退判定应以 **既有 59 条 + 后端 51 条**为准。
