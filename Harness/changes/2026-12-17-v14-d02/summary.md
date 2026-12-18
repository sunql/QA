# D02 · V1.4 —— 业务对象维护（写）侧权限

## 范围

任务书：`docs/1211/1214/QA_Harness_V1.4_W1-W4/D_本体与权限/D02_业务对象维护权限与目录_Harness_V1.4.md`（FIX-05 · V15）
基线：origin/main `55a8f2db`（V1.3 的 `6505765a` 只覆盖**目录读范围**）

## 确认的缺口（D02.01 / D02.02）

`backend/app/api/v1/business_object.py` 的三个写端点此前**只挂 `getCurrentUser`**（登录即可写）：

| 端点 | 改前 | 改后 |
|---|---|---|
| `POST /business-objects` | 任何登录用户 | **维护权**（admin 且身份可核验） |
| `PUT /business-objects/{code}` | 任何登录用户（甚至无 user 依赖） | 目标对象须在**维护范围**内 |
| `DELETE /business-objects/{code}` | 任何登录用户 | 同上 |

⇒ **同一份数据、读侧有范围、写侧无门槛**（仓库 wiki 已记为已知缺口「目录的写端点未挂 requireAdmin」）。

## 改动（复用既有权限服务，不新造权限表/角色）

- `business_object_scope.py`：新增 `hasMaintenanceGrant(user)`（与既有 admin 判定**同口径**：角色含 admin 且身份可核验 —— dbUserId 命中或本地默认桩；**不依赖对象清单** ⇒ 空目录时「新建第一个对象」也能正确判定）。
- `business_object.py`：新增两个闸门依赖
  - `requireMaintenanceGrant`（新建）
  - `requireObjectMaintenance`（改/删）⇒ 复用既有 `resolveObjectDirectoryScope` 的 **`maintenanceCodes`**（**可读 ≠ 可维护**：analyst 能看见 PO，但不可改它）
  - 拒绝文案 `MSG_BUSINESS_OBJECT_MAINTAIN_DENIED`（**不带** code/名称/域 ⇒ 403 不回传受限元数据，防枚举侧信道，与读侧同口径）
- `messages_zh.py`：新增该文案
- 前端 `BusinessObjectPage.tsx`：新建/编辑/删除入口按**同一授权结果**（`roles.includes("admin")`）展示。⚠️ **隐藏按钮不是闸门** —— 服务端仍 403。

## 维护侧判定矩阵（D02.01 / D02.02）

| 角色 | 目录读（V1.3 已覆盖） | 维护（写，本包） | 工作台写（既有） |
|---|---|---|---|
| admin | 全量 6 | **允许** | 允许 |
| analyst（授权 PO/PO_LINE） | 可见 2 / 可查 2 | **拒绝（可读不可写）** | 拒绝 |
| readonly | 0 | **拒绝** | 拒绝 |

- 拒绝 ⇒ **事务无变化**（无半成品对象、无副作用）
- 403 响应**不含**对象名称/域/类名
- 目标域已禁用 ⇒ DTO 注册表拒绝（≥400），对象不变
- admin 跨域迁移（PO → QUALITY）**允许**（写门槛是 admin，不是「域不变」）

## 实测

| 项 | 结果 |
|---|---|
| 本包新套件（9 例：写门禁 / 事务无变化 / 目标域 / 目录 runnable / 范围服务 maintenance 位 / 禁用域） | **10 passed** |
| 既有回归（business_object_api + V1.3 D02 目录矩阵 + DB 守卫） | **46 passed** |
| 前端 `BusinessObjectPage.test.tsx` | **19 passed**（+1 新增「非 admin 无写入口」） |
| 前端 `tsc -b` | 通过 |

## 剩余阻塞（如实登记）

- **D02.04 真实浏览器验证**（卡片/列表/搜索/分页/统计/工作台直达）**未执行** —— 本包以服务端矩阵 + 前端单测覆盖；真浏览器联验需起真栈（外部待验）。
- 「域内维护者 / 跨域维护者」两类主体在仓库中**不存在可核验身份**（只有 admin/analyst/readonly 三类夹具）⇒ 本包按**实际值**登记为「写=admin」，不为不存在的角色发明规则；业务侧若要放开非 admin 维护，须先有角色与授权口径（另包）。
- 生产环境未部署、未放行（按总控 §5 生产启用须发布负责人授权）。

## 判定

- **能否交接**：✅ 能
- **能否验收**：✅ 能（本包范围：服务端矩阵 + 前端入口判定）
- **是否可启用**：⚠️ 代码可启用（**收紧**写权限、不放宽任何边界）；生产启用须 G1/G2 通过 + 发布授权
