# APP-01 低代码应用设计器 · 回退与恢复

## 1. 本包**没有**上线（默认不可用）

| 项 | 状态 |
|---|---|
| 生产部署 | **未部署**（不触碰生产） |
| 生产开关 | `ENABLE_AI_APP_DESIGNER`（**默认关**）⇒ 设计器端点对外 404 |
| 既有开关 | `ENABLE_AI_APPLICATIONS`（P1-08 既有，默认关）⇒ 整组 `/api/v1/ai-applications` 不注册 |
| 数据 | **零迁移、零新增表**；清单内容写在既有 `ai_application_version.manifest` JSONB 内 ⇒ **无 schema 回滚** |
| G1–G5 签署 | **不代签** |

⇒ 回退门槛：**代码未上线 ⇒ 无生产回退动作**；下面是「若已部署」的完整步骤。

## 2. 回退步骤（若已部署）

### 2.1 业务层回退（**一级开关，秒级，无数据副作用**）

1. **关闭向导入口**：`ENABLE_AI_APP_DESIGNER=false`（重启或热加载）；
   ⇒ `GET/POST /api/v1/ai-applications/designer/*` 全部 **404**；
2. **验证原管理页仍在**：
   - `GET /api/v1/ai-applications` ⇒ 200（应用卡片列表照常）；
   - `GET /api/v1/ai-applications/{appKey}` ⇒ 200（**已存草稿仍在**）；
   - `POST /api/v1/ai-applications/{appKey}/versions/{versionNo}/publish` ⇒ 仍可发布（发布走**既有** P1-08 端点，**不依赖**设计器）；
3. **必要时关闭整组**：`ENABLE_AI_APPLICATIONS=false` ⇒ 整组不注册（404）。

> ⛔ **回退不删任何数据**：草稿行（`status='DRAFT'`）与版本历史**原样保留**；
> 业务人员可重新打开设计器继续编辑（`design.step` 过程态也在清单里）。

### 2.2 代码层回退

本包**只新增文件 + 追加式修改**，回退即 `git revert` 本包提交：

| 变更 | 回退影响 |
|---|---|
| 新增 `ai_application_designer*.py`（4 个服务文件） | 删除即可，无外部引用（仅设计器路由使用） |
| `ai_application_manifest.py`：`candidateDigest` 排除 `design`；新增**可选** `rules` 分区 | ⚠️ 见下方「兼容矩阵」 |
| `ai_application_schemas.py`：追加设计器 DTO | 追加式，删除不影响既有 DTO |
| `ai_applications.py`：追加 4 条路由 | 删除即可 |
| `config.py`：新增 `ENABLE_AI_APP_DESIGNER` | 删除即可（注意 `test_开关清单与config一致` 会同步要求两态表登记） |
| 前端：向导组件 + 页面入口 + i18n | 删除即可；页面回退到「只有卡片/详情」 |

### 2.3 兼容矩阵（`candidateDigest` 变更的影响）

| 场景 | 影响 | 结论 |
|---|---|---|
| 既有清单**不含** `design` / `rules` 键 | `candidateDigest` 计算结果**逐字不变** ⇒ 既有评测报告仍匹配 | ✅ 安全 |
| 设计器产出的清单（含 `design`） | 候选摘要排除 `design` ⇒ 步骤推进不改摘要；含资源版本 ⇒ 改配置必改摘要 | ✅ 符合预期 |
| `rules` 为**可选**分区 | 未选规则的清单不含该键 ⇒ 与回退前逐字一致 | ✅ 安全 |

> 证据：`test_v14_p108_manifest.py`、`test_v14_p108_management.py`、
> `test_v14_p108_runtime.py`、`test_v14_p108_procurement_migration.py`、
> `test_v15_int_04_contract.py` 全部**零改动通过**（见 `verification.md §1`）。

### 2.4 数据修复（**通常不需要**）

若设计器期间产出了**不该保留**的草稿：

- 设计器草稿**不参与运行**（`status='DRAFT'` ⇒ 运行面只认 `PUBLISHED` / `GRAY`）；
- 清理方式：走**既有**端点 `POST /api/v1/ai-applications/{appKey}/versions/{versionNo}/retire`
  （退役保留历史，不物理删除）；
- ⛔ **不要**直接 `DELETE` 版本行（`ai_application_version` 有外键引用
  `ai_application_session` / `ai_application_run` 的 `RESTRICT`）。

## 3. 恢复步骤（重新开启）

1. `ENABLE_AI_APP_DESIGNER=true`（并确认 `ENABLE_AI_APPLICATIONS=true`）；
2. `GET /api/v1/ai-applications/designer/catalog` ⇒ 200 且返回获准资源；
3. `GET /api/v1/ai-applications/designer/selections?appKey=&versionNo=` ⇒ 200（**已存草稿的步骤被恢复**）；
4. 重跑关键正反例（`verification.md §3` 的 C01/C02/C03/C05/C09）⇒ 结论一致。

## 4. 越权 / 泄露 / 业务写入的**立即止血**

| 现象 | 立即动作 |
|---|---|
| 设计器出现非只读工具或写类资源 | 关 `ENABLE_AI_APP_DESIGNER` ⇒ 端点 404（该面**不存在**） |
| 清单里出现凭据 / 连接串 | 关 `ENABLE_AI_APP_DESIGNER`；再按 §2.4 退役该草稿版本（**不物理删**） |
| 出现真实业务写入 | 设计器**只写** `ai_application_version`（DRAFT）+ `audit_outbox`；业务表写入路径不在本包 ⇒ 按既有运行面/采购治理流程处置，**不要**在本包范围内扩大改动 |
