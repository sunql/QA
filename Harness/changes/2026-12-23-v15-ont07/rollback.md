# V1.5 ONT-07 · 回退步骤与结论

## 1. 本包引入的「可回退面」

| 面 | 是否引入**新写入** | 回退方式 |
|---|---|---|
| 本体生效表（`ontology_class` / `ontology_relation` / `ontology_property`） | **否**（画布只落草稿） | 无需回退 ⇒ 数据面**天然无残留** |
| 草稿表（`knowledge_draft_*`，INT-02 建） | 是（`POST /canvas/drafts` 落草稿） | 关草稿层 ⇒ 写面 409；已有草稿**留在库里**（INT-02 的回退面，不属本包） |
| 路由（7 个端点） | 是（新增只读 + 写前面） | 关草稿层 ⇒ **写面 409**；**只读端点仍在**（列表 / 画布 / 树 / 详情 / 校验） |
| 前端页签（本体页「多视图画布」） | 是 | 删页签或直接**不点**（前端无开关 ⇒ 需回退前端镜像才彻底隐藏） |
| 数据库结构 | **无迁移** | 无需 downgrade |
| 共享服务 `ontology_class_grouping_service` | 否（只改**不可变写法**） | 回退该次提交即可（行为等价） |

⚠️ **零迁移** ⇒ 回退**不需要** `alembic downgrade`（这是本包最省事的一点）。

## 2. 回退步骤（按场景）

### 2.1 场景 A：只想**停用**画布编辑（不动数据，**首选**）

```bash
# 1) 关草稿层（画布写入口 409；只读画布保留）
#    在部署环境变量里：ENABLE_KNOWLEDGE_DRAFT=false
# 2) 重启后端（路由注册在启动期；开关在请求期读，稳妥起见重启）
# 3) 验证（下列四条）
```

验证（后端，真实环境）：

| # | 断言 | 期望 |
|---|---|---|
| 1 | `GET /api/v1/ontology/canvas`（登录用户） | 200（**只读画布仍在**） |
| 2 | `GET /api/v1/ontology/canvas/list` / `cards` / `tree` / `classes/{code}` | 200 |
| 3 | `POST /api/v1/ontology/canvas/validate` | 200（**零写入**的校验不受开关影响） |
| 4 | `POST /api/v1/ontology/canvas/drafts`（admin） | **409** `ONT07_DRAFT_DISABLED` |

⚠️ 开关**默认关** ⇒ 未显式打开的环境**本来就是这个状态** ⇒ 场景 A 对多数
环境**无需任何操作**。

### 2.2 场景 B：回退**代码**（彻底去掉画布）

```bash
# 1) 回退本包提交（按时间倒序）
git revert --no-commit b6d2aac4 df760d74 49aa1345 d2836d30 127b9e29
# 2) 重新构建镜像 + 重启后端 / 前端
# 3) 无迁移 ⇒ 无需 alembic 操作
# 4) 复跑 §3 的清单
```

⚠️ `49aa1345` 里含**共享服务的 frozen 崩溃修复** ⇒ 若整包回退，
`ontology_class_grouping_service` 会回到「同部门第 2 张卡片 500」的旧行为
⇒ **建议只回退画布相关提交、保留该修复**（修复是**不可变写法**替换，
行为等价且修掉了一个真实 500）。

### 2.3 场景 C：回退**已保存的草稿**（草稿层已启用过的环境）

```bash
# 草稿是 INT-02 的对象 ⇒ 回退按 INT-02 的口径走（见
# Harness/changes/2026-12-22-v15-int02/rollback.md）
# 本包**不新增**草稿类型 ⇒ 画布产生的草稿与 INT-02 其它草稿同构
# ⇒ 走 INT-02 的「草稿组作废 / 回退」路径即可
```

⚠️ 画布草稿的 `kind` 只有 `CLASS` / `PROPERTY`（INT-02 既有类型）⇒
**没有本包专属的回退逻辑**。

### 2.4 场景 D：前端回退

前端**无开关** ⇒ 要彻底隐藏「多视图画布」页签需回退前端镜像
（`git revert df760d74`）；只回退后端时前端页签仍在，但「提交草稿」会
稳定收到 409 ⇒ 前端已按 409 `ONT07_DRAFT_DISABLED` 给友好提示
（`forms.ontology.canvas.draftDisabled`）⇒ **不构成故障**。

## 3. 回退后的复跑清单（关键正反例）

```bash
cd backend
python3 /tmp/qa_pytest_lock.py .venv/bin/python -m pytest -q -p no:randomly \
  app/tests/integration/test_v15_ont_07_canvas.py \
  app/tests/integration/test_governance_write_route_auth.py \
  app/tests/unit/test_feature_flags_two_state.py
cd ../frontend && npx vitest run src/tests/ontologyCanvasTab.test.tsx
```

| # | 断言 | 期望 |
|---|---|---|
| 1 | 只读画布 200、四视图 objectKey 一致 | ✅ |
| 2 | 受限业务对象对 reader **不可见**（连绑定边一起消失） | ✅ |
| 3 | 只读身份 `POST /drafts` ⇒ **403** 且零写入 | ✅ |
| 4 | admin `POST /drafts`（草稿层开）⇒ 201，落 INT-02 草稿 | ✅ |
| 5 | admin `POST /drafts`（草稿层关）⇒ **409** `ONT07_DRAFT_DISABLED` | ✅ |
| 6 | 语义关系连线 ⇒ **409** `ONT07_EDIT_NOT_DRAFTABLE` 且零写入 | ✅ |
| 7 | 四类负例（环 / 缺引用 / 重复边 / 过期修订）全部拦下 | ✅ |
| 8 | 合法业务环**不被拦** | ✅ |
| 9 | 保存草稿后生效父类**未变** | ✅ |

## 4. 停止条件（越权 / 泄露 / 业务写入）

出现下列任一情况 ⇒ **立即停用**（`ENABLE_KNOWLEDGE_DRAFT=false`）并回报：

| 现象 | 判据 |
|---|---|
| 只读用户能写本体 | `POST /canvas/drafts` 非 403 |
| 画布编辑**改了生效表** | `ontology_class.parent_class_id` / `ontology_relation` 在保存草稿后变化 |
| 受限对象泄露 | reader 的画布出现 `object:<受限对象>` 节点或 `BINDING` 边 |
| 绕过草稿层 | 画布编辑后 `knowledge_draft_change` 无记录但生效表变化 |

## 5. 回退演练结论

- **场景 A（关草稿层）**：无需数据操作、无需迁移；只读画布保留 ⇒ **首选**。
- **场景 B（回退代码）**：零迁移 ⇒ 无 `downgrade` 步骤；但**建议保留**共享服务的
  frozen 崩溃修复（`49aa1345` 内）。
- **场景 C（草稿回退）**：无本包专属逻辑 ⇒ 走 INT-02 路径。
- **场景 D（前端）**：无开关 ⇒ 需回退前端镜像；只回退后端时前端会稳定提示
  「草稿层未启用」⇒ **不构成故障**。
- ⚠️ **未做**：生产环境的**实际回退演练**（本包**未部署** ⇒ 无生产可演练）
  ⇒ 演练结论为 `unknown`，待发版窗口由发布负责人执行。
