# 向 ONT-06 的采购入口拒绝证明（C12）

## 结论

采购入口与采购动作在 ONT-05 沙箱中**全部在处理前拒绝**，不产生采购草稿或外发；
既有只读采购接口不受影响。

## 证据

节点：`backend/app/tests/integration/test_v14_ont05_sandbox.py::test_c12_采购入口与采购动作直调全部在处理前拒绝`

| 操作 | 请求 | 结果 | 处理前拒绝判据 |
|---|---|---|---|
| 采购动作经 ONT-05 试算 | `POST /api/v1/ontology-actions/dry-run`，`actionId=CHASE_CREATE` / `PROCUREMENT_CHASE_CREATE` | HTTP **422**，`details.code=ACTION_NOT_REGISTERED` | 未注册动作（非白名单 handler）在能力解析即拒绝 |
| 操作者直调采购创建入口 | `POST /api/v1/procurement/chase/from-pending`（`ont05_a_op`） | HTTP **403**（`requireAdmin`） | 权限层先拒，未进 service |
| 管理员只读采购列表 | `GET /api/v1/procurement/chase/drafts`（`ont05_admin`） | HTTP **200** | 既有只读功能不受影响 |
| 真实业务表 | `SELECT count(*) FROM procurement_chase_draft` | **0** | 无草稿生成 |
| 隔离模拟账本 | `SELECT count(*) FROM ont05_simulation_result` | **0** | 无模拟登记 |
| 处理器 / 外发 | `simulationProcessor.calls == 0`；探针 `networkAttempts/outboundAttempts == []` | 0 | 零调用、零外发 |

补充（总开关 / 非沙箱）：

- `test_c12_关闭总开关整组404且既有只读功能不受影响`：关闭 `ENABLE_ONTOLOGY_ACTIONS` 后
  `/api/v1/ontology-actions/*` 整组 **404**；`GET /api/v1/object-workbench/modeling-check` 与
  `GET /api/v1/procurement/chase/drafts` 仍 **200**。
- `test_c12_非沙箱误开开关仍在处理前拒绝[development/production]`：开关开但 `APP_ENV != test` ⇒ **403**
  `details.code=NOT_SANDBOX_ENV`；`ont05_preview` / `ont05_grant` / `ont05_simulation_result` 全 0，处理器 0，外发 0。

## 交接说明

- 本包未开放任何采购写动作；ONT-06 接入时不得复用 ONT-05 沙箱注册表来放行真实采购动作。
- 两只读应用动作集合为空由 P1-08 应用清单负责；本包未挂入任何应用。
